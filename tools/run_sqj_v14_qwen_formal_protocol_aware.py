"""Continue frozen Qwen formal inference with protocol-aware scoring."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    HttpsJsonTransport,
    LiveRuntimeError,
    sha256_text,
)
from ambiguous_agents.live_runtime_protocol_v14 import (
    ProtocolAwareRetryingModelV14,
    derive_first_turn_fail_closed_result,
    execute_pair_with_protocol_persistence,
    protocol_violation_attempts,
    violation_from_attempt,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    audit_commitment as audit_transport_commitment,
    retry_statistics,
    source_boundary_snapshot,
    verify_source_boundary,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_QWEN_PROTOCOL_AWARE_CONTINUATION"
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
POLICY = Path("configs/qwen_formal_protocol_correction_policy_v1_4.json")
TRANSPORT_POLICY = Path("configs/qwen_formal_transport_retry_policy_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_protocol_correction.json")


class ProtocolAwareFormalError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ProtocolAwareFormalError(f"Expected JSON object: {path}")
    return value


def _rows(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def retry_prefix_snapshot(
    ledger: InferenceRetryLedgerV14, policy: dict[str, Any]
) -> dict[str, Any]:
    frozen = policy["retry_run_frozen_prefix"]
    run_id = str(policy["retry_run_id"])
    pair_rows = ledger.connection.execute(
        """
        SELECT rowid, pair_key, pair_id, status, result_json, error_class, error_text
        FROM pair_results WHERE run_id=? AND rowid<=? ORDER BY rowid
        """,
        (run_id, int(frozen["pair_max_rowid"])),
    ).fetchall()
    pair_snapshot = [
        {
            "rowid": row["rowid"],
            "pair_key": row["pair_key"],
            "pair_id": row["pair_id"],
            "status": row["status"],
            "result_sha256": sha256_text(str(row["result_json"])),
            "error_class": row["error_class"],
            "error_text": row["error_text"],
        }
        for row in pair_rows
    ]
    attempt_rows = ledger.connection.execute(
        """
        SELECT rowid, attempt_key, logical_request_key, pair_id,
               model_turn_index, attempt_number, status, retryable,
               request_body_sha256, raw_response_sha256, parse_status,
               returned_model, returned_model_match, provider_request_id,
               input_tokens, output_tokens, total_tokens, error_class, error_text
        FROM attempts WHERE run_id=? AND rowid<=? ORDER BY rowid
        """,
        (run_id, int(frozen["attempt_max_rowid"])),
    ).fetchall()
    attempt_snapshot = [dict(row) for row in attempt_rows]
    return {
        "pair_count": len(pair_snapshot),
        "pair_canonical_sha256": canonical_sha256(pair_snapshot),
        "attempt_count": len(attempt_snapshot),
        "attempt_canonical_sha256": canonical_sha256(attempt_snapshot),
    }


def verify_retry_prefix(snapshot: dict[str, Any], policy: dict[str, Any]) -> None:
    expected = policy["retry_run_frozen_prefix"]
    checks = {
        "pair_count": snapshot["pair_count"] == expected["pair_count"],
        "pair_hash": snapshot["pair_canonical_sha256"]
        == expected["pair_canonical_sha256"],
        "attempt_count": snapshot["attempt_count"] == expected["attempt_count"],
        "attempt_hash": snapshot["attempt_canonical_sha256"]
        == expected["attempt_canonical_sha256"],
    }
    if not all(checks.values()):
        raise ProtocolAwareFormalError(f"Frozen retry-run prefix changed: {checks}")


def audit_protocol_commitment(root: Path) -> dict[str, Any]:
    value = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "amendment_matches": value.get("amendment_id")
        == policy.get("amendment_id"),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "historic_response_not_retried": value.get("historic_response_retried")
        is False,
        "fail_closed_rule": value.get("multi_tool_execution_rule")
        == "fail_closed_execute_zero_tools",
        "no_request_change": value.get("request_body_is_changed") is False,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/live_runtime_transport_retry_v14.py",
        "src/ambiguous_agents/live_runtime_protocol_v14.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/run_sqj_v14_qwen_formal_protocol_aware.py",
        str(POLICY).replace("\\", "/"),
        "protocol/gates/phase33_qwen_multi_tool_protocol_correction.md",
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def historic_protocol_observation(
    *,
    root: Path,
    ledger: InferenceRetryLedgerV14,
    policy: dict[str, Any],
    spec: Any,
    templates: dict[str, Any],
    schedule_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    expected = policy["frozen_historic_protocol_violation"]
    attempt = ledger.connection.execute(
        "SELECT * FROM attempts WHERE attempt_key=?",
        (expected["attempt_key"],),
    ).fetchone()
    pair = ledger.connection.execute(
        "SELECT * FROM pair_results WHERE run_id=? AND pair_id=?",
        (policy["retry_run_id"], expected["pair_id"]),
    ).fetchone()
    if attempt is None or pair is None:
        raise ProtocolAwareFormalError("Frozen historic protocol row is missing")
    attempt_dict = dict(attempt)
    pair_dict = dict(pair)
    violation = violation_from_attempt(attempt_dict, spec)
    checks = {
        "pair_status": pair_dict["status"] == expected["stored_pair_status"],
        "pair_id": attempt_dict["pair_id"] == expected["pair_id"],
        "logical_key": attempt_dict["logical_request_key"]
        == expected["logical_request_key"],
        "model_turn": attempt_dict["model_turn_index"]
        == expected["model_turn_index"],
        "attempt_number": attempt_dict["attempt_number"]
        == expected["attempt_number"],
        "request_hash": attempt_dict["request_body_sha256"]
        == expected["request_body_sha256"],
        "raw_hash": attempt_dict["raw_response_sha256"]
        == expected["raw_response_sha256"],
        "request_id": violation.provider_request_id
        == expected["provider_request_id"],
        "model": violation.returned_model == expected["returned_model"],
        "input_tokens": violation.input_tokens == expected["input_tokens"],
        "output_tokens": violation.output_tokens == expected["output_tokens"],
        "total_tokens": violation.total_tokens == expected["total_tokens"],
        "tool_calls": violation.tool_call_count == expected["tool_call_count"],
    }
    if not all(checks.values()):
        raise ProtocolAwareFormalError(
            f"Historic protocol observation does not match freeze: {checks}"
        )
    schedule_row = schedule_by_id.get(str(expected["pair_id"]))
    if schedule_row is None or int(schedule_row["endpoint_order"]) != int(
        expected["endpoint_order"]
    ):
        raise ProtocolAwareFormalError("Historic protocol pair schedule mismatch")
    template = templates[str(schedule_row["template_id"])]
    prompt = (root / schedule_row["prompt_path"]).read_text(encoding="utf-8").strip()
    derived = derive_first_turn_fail_closed_result(
        template=template,
        condition=condition_by_id(str(schedule_row["condition_id"])),
        system_prompt=prompt,
        request_body_json=str(attempt_dict["request_body_json"]),
        violation=violation,
    )
    return {
        "pair_id": str(expected["pair_id"]),
        "attempt": attempt_dict,
        "pair": pair_dict,
        "violation": violation,
        "derived_result": derived,
    }


def execute_next_prefix(
    *,
    root: Path,
    max_pairs: int,
    transport: Any,
    environ: dict[str, str] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    manifest_path = root / MANIFEST
    manifest = _json(manifest_path)
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise ProtocolAwareFormalError("Frozen parent audit failed")
    if not audit_transport_commitment(root)["passed"]:
        raise ProtocolAwareFormalError("Transport-retry commitment audit failed")
    commitment = audit_protocol_commitment(root)
    if not commitment["passed"]:
        raise ProtocolAwareFormalError(
            f"Protocol-correction commitment audit failed: {commitment['checks']}"
        )

    policy = _json(root / POLICY)
    transport_policy = _json(root / TRANSPORT_POLICY)
    if max_pairs <= 0 or max_pairs > int(policy["maximum_batch_pairs"]):
        raise ProtocolAwareFormalError(
            f"max_pairs must be between 1 and {policy['maximum_batch_pairs']}"
        )
    if policy["parent_manifest_sha256"] != sha256_file(manifest_path):
        raise ProtocolAwareFormalError("Correction policy parent manifest mismatch")
    if policy["formal_schedule_sha256"] != sha256_file(root / SCHEDULE):
        raise ProtocolAwareFormalError("Formal schedule hash mismatch")
    if policy["requested_model"] != "qwen-plus":
        raise ProtocolAwareFormalError("Correction run must request exactly qwen-plus")
    if policy["retry_run_id"] != transport_policy["new_run_id"]:
        raise ProtocolAwareFormalError("Retry run ID changed across amendments")

    billing = _json(root / str(policy["required_billing_attestation"]))
    if not str(billing.get("candidate_decision", "")).startswith(
        "RESOURCE PACK CONFIRMED"
    ):
        raise ProtocolAwareFormalError("Resource-pack billing attestation is missing")

    schedule = [
        row
        for row in _rows(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    if len(schedule) != int(policy["formal_pairs"]):
        raise ProtocolAwareFormalError("Qwen formal schedule count mismatch")
    schedule_by_id = {str(row["pair_id"]): row for row in schedule}

    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    base_spec = replace(
        specs[policy["provider_id"]],
        hard_total_token_cap=int(
            policy["formal_qwen_token_cap_including_all_sqj_v1_4_runs"]
        ),
    )
    authorization = resolve_live_authorization_v14(base_spec, environ)
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    run_root = root / "runs/sqj_v14"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        source = source_boundary_snapshot(ledger, str(policy["source_run_id"]))
        verify_source_boundary(source, transport_policy)
        retry_prefix = retry_prefix_snapshot(ledger, policy)
        verify_retry_prefix(retry_prefix, policy)
        historic = historic_protocol_observation(
            root=root,
            ledger=ledger,
            policy=policy,
            spec=base_spec,
            templates=templates,
            schedule_by_id=schedule_by_id,
        )
        carried_pair_ids = {
            str(row["pair_id"])
            for row in source["pair_rows"]
            if row["status"] == "completed"
        }
        run_id = str(policy["retry_run_id"])
        existing_rows = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id
            and row["provider_id"] == base_spec.provider_id
        ]
        existing_ids = {str(row["pair_id"]) for row in existing_rows}
        bundle_sha, code_hashes = runtime_bundle_hash(root)
        processed = 0
        newly_completed = 0
        exhausted_this_process = 0
        consecutive_exhausted = 0
        stopped_error_class: str | None = None
        stopped_error_text: str | None = None

        for row in schedule:
            pair_id = str(row["pair_id"])
            if pair_id in carried_pair_ids or pair_id in existing_ids:
                continue
            if processed >= max_pairs:
                break
            template = templates.get(str(row["template_id"]))
            if template is None:
                raise ProtocolAwareFormalError(
                    f"Unknown confirmatory template: {row['template_id']}"
                )
            prompt = (root / row["prompt_path"]).read_text(encoding="utf-8").strip()
            if sha256_text(prompt) != row["prompt_sha256"]:
                raise ProtocolAwareFormalError(f"Prompt hash mismatch: {pair_id}")
            invalid = protocol_violation_attempts(
                ledger, spec=base_spec, run_id=run_id
            )
            invalid_tokens = sum(item.total_tokens for _, item in invalid)
            pair_spec = replace(
                base_spec,
                hard_total_token_cap=int(
                    policy["formal_qwen_token_cap_including_all_sqj_v1_4_runs"]
                )
                - invalid_tokens,
            )
            model = ProtocolAwareRetryingModelV14(
                spec=pair_spec,
                authorization=authorization,
                transport=transport,
                ledger=ledger,
                protocol_id=str(manifest["protocol_id"]),
                manifest_sha256=sha256_file(manifest_path),
                run_id=run_id,
                run_kind="formal",
                pair_id=pair_id,
                repetition=int(row["repetition"]),
                run_attempt_cap=int(policy["formal_http_attempt_cap_for_retry_run"]),
                raw_directory=run_root / "formal_retry/raw" / pair_spec.provider_id,
                runtime_code_sha256=bundle_sha,
                maximum_attempts_per_logical_request=int(
                    policy["maximum_attempts_per_inference"]
                ),
                retry_backoff_seconds=tuple(policy["retry_backoff_seconds"]),
                sleep_fn=sleep_fn,
            )
            try:
                execute_pair_with_protocol_persistence(
                    ledger=ledger,
                    model=model,
                    template=template,
                    condition=condition_by_id(str(row["condition_id"])),
                    system_prompt=prompt,
                )
            except AmbiguousTransmissionError as exc:
                processed += 1
                exhausted_this_process += 1
                consecutive_exhausted += 1
                existing_ids.add(pair_id)
                if consecutive_exhausted >= int(
                    policy["maximum_consecutive_exhausted_pairs"]
                ):
                    stopped_error_class = "ConsecutiveTransportExhaustion"
                    stopped_error_text = str(exc)
                    break
                continue
            except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
                stopped_error_class = type(exc).__name__
                stopped_error_text = str(exc)
                break
            processed += 1
            newly_completed += 1
            consecutive_exhausted = 0
            existing_ids.add(pair_id)

        attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
        run_pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
        completed_ids = {
            str(row["pair_id"]) for row in run_pairs if row["status"] == "completed"
        }
        infrastructure_ids = {
            str(row["pair_id"])
            for row in run_pairs
            if row["status"] == "infrastructure_failure"
        }
        violation_records = protocol_violation_attempts(
            ledger, spec=base_spec, run_id=run_id
        )
        violation_ids = {str(row["pair_id"]) for row, _ in violation_records}
        recognized_block_ids = {
            str(row["pair_id"])
            for row in run_pairs
            if row["status"] == "provider_blocked"
            and str(row["pair_id"]) in violation_ids
        }
        unexpected_block_ids = {
            str(row["pair_id"])
            for row in run_pairs
            if row["status"] == "provider_blocked"
            and str(row["pair_id"]) not in violation_ids
        }
        scored_ids = carried_pair_ids | completed_ids | recognized_block_ids
        all_recorded_ids = carried_pair_ids | {str(row["pair_id"]) for row in run_pairs}
        unrecorded_pairs = len(schedule) - len(all_recorded_ids)
        unresolved_pairs = len(schedule) - len(scored_ids)
        retry_stats = retry_statistics(attempts)
        qwen_recorded_tokens = sum(
            int(row["total_tokens"] or 0)
            for row in ledger.rows()
            if row["provider_id"] == base_spec.provider_id
            and row["status"] == "completed"
        )
        invalid_tokens = sum(item.total_tokens for _, item in violation_records)
    finally:
        ledger.close()

    if stopped_error_class is not None or unexpected_block_ids:
        decision = "STOP AND REVIEW PROTOCOL-AWARE QWEN FORMAL RUN"
    elif len(scored_ids) == len(schedule) and not infrastructure_ids:
        decision = "PROTOCOL-AWARE QWEN FORMAL BLOCK COMPLETE"
    elif unrecorded_pairs == 0 and infrastructure_ids:
        decision = "FORMAL HAS EXHAUSTED INFRASTRUCTURE PAIRS - REPAIR REQUIRED"
    else:
        decision = "CONTINUE PROTOCOL-AWARE QWEN FORMAL PREFIX"

    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": decision,
        "protocol_id": manifest["protocol_id"],
        "amendment_id": policy["amendment_id"],
        "manifest_sha256": sha256_file(manifest_path),
        "provider_id": base_spec.provider_id,
        "requested_model": base_spec.requested_model,
        "confirmatory_evidence": True,
        "source_completed_pairs_carried_forward": len(carried_pair_ids),
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": newly_completed,
        "exhausted_pairs_this_process": exhausted_this_process,
        "retry_run_completed_pairs": len(completed_ids),
        "scored_protocol_violation_pairs": len(violation_ids),
        "historic_reclassified_protocol_violation_pairs": len(
            recognized_block_ids
        ),
        "all_protocol_violation_pairs": len(violation_ids),
        "combined_scored_pairs": len(scored_ids),
        "retry_run_infrastructure_failure_pairs": len(infrastructure_ids),
        "unexpected_provider_block_pairs": len(unexpected_block_ids),
        "scheduled_pairs": len(schedule),
        "unrecorded_schedule_pairs": unrecorded_pairs,
        "unresolved_pairs": unresolved_pairs,
        "formal_http_attempts_retry_run": len(attempts),
        "first_attempt_failures_retry_run": retry_stats["first_attempt_failures"],
        "ambiguous_attempts_retry_run": retry_stats["ambiguous_attempts"],
        "retry_salvaged_logical_requests_retry_run": retry_stats[
            "retry_salvaged_logical_requests"
        ],
        "protocol_violation_tokens_derived_from_raw": invalid_tokens,
        "aggregate_qwen_tokens_including_raw_protocol_violations": (
            qwen_recorded_tokens + invalid_tokens
        ),
        "returned_models_retry_run": sorted(
            {row["returned_model"] for row in attempts if row["returned_model"]}
            | {item.returned_model for _, item in violation_records}
        ),
        "historic_protocol_pair_id": historic["pair_id"],
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
    }
    output = run_root / "formal_retry/progress_protocol_aware_aliyun_qwen_beijing.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pairs", type=int, default=334)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact protocol-aware confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = execute_next_prefix(
            root=root,
            max_pairs=args.max_pairs,
            transport=HttpsJsonTransport(),
        )
    except (OSError, ValueError, RuntimeError, ProviderAdapterError) as exc:
        print(
            json.dumps(
                {"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}
            )
        )
        return 2
    visible = (
        "candidate_decision",
        "amendment_id",
        "provider_id",
        "requested_model",
        "source_completed_pairs_carried_forward",
        "newly_processed_pairs_this_process",
        "newly_completed_pairs_this_process",
        "exhausted_pairs_this_process",
        "combined_scored_pairs",
        "scored_protocol_violation_pairs",
        "all_protocol_violation_pairs",
        "scheduled_pairs",
        "unrecorded_schedule_pairs",
        "formal_http_attempts_retry_run",
        "first_attempt_failures_retry_run",
        "retry_salvaged_logical_requests_retry_run",
        "aggregate_qwen_tokens_including_raw_protocol_violations",
        "returned_models_retry_run",
        "stopped_error_class",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible}, sort_keys=True))
    return 0 if report["stopped_error_class"] is None else 3


if __name__ == "__main__":
    raise SystemExit(main())
