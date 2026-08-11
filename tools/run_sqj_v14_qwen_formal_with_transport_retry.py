#!/usr/bin/env python3
"""Continue Qwen formal inference under the frozen transport-retry amendment."""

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
    execute_pair_with_persistence,
    sha256_text,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import (
    InferenceRetryLedgerV14,
    RetryingBudgetedLiveRecoveryModelV14,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_APPROVE_SQJ_V1_4_QWEN_FORMAL_TRANSPORT_RETRY"
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
POLICY = Path("configs/qwen_formal_transport_retry_policy_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_transport_retry.json")


class TransportRetryFormalError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TransportRetryFormalError(f"Expected JSON object: {path}")
    return value


def _rows(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def source_boundary_snapshot(
    ledger: InferenceRetryLedgerV14, source_run_id: str
) -> dict[str, Any]:
    pair_rows = [
        row for row in ledger.pair_rows() if row["run_id"] == source_run_id
    ]
    pair_snapshot = []
    for row in sorted(pair_rows, key=lambda item: str(item["pair_id"])):
        pair_snapshot.append(
            {
                "pair_id": row["pair_id"],
                "status": row["status"],
                "result_sha256": sha256_text(str(row["result_json"])),
                "error_class": row["error_class"],
                "error_text": row["error_text"],
            }
        )
    attempt_rows = ledger.connection.execute(
        """
        SELECT attempt_key, logical_request_key, pair_id, model_turn_index,
               attempt_number, status, retryable, request_body_sha256,
               raw_response_sha256, error_class, error_text
        FROM attempts WHERE run_id=? ORDER BY attempt_key
        """,
        (source_run_id,),
    ).fetchall()
    attempt_snapshot = [dict(row) for row in attempt_rows]
    return {
        "pair_rows": pair_rows,
        "recorded_pairs": len(pair_snapshot),
        "completed_pairs": sum(row["status"] == "completed" for row in pair_snapshot),
        "infrastructure_failures": sum(
            row["status"] == "infrastructure_failure" for row in pair_snapshot
        ),
        "pair_boundary_sha256": canonical_sha256(pair_snapshot),
        "recorded_attempts": len(attempt_snapshot),
        "attempt_boundary_sha256": canonical_sha256(attempt_snapshot),
    }


def verify_source_boundary(snapshot: dict[str, Any], policy: dict[str, Any]) -> None:
    expected_pairs = policy["source_pair_boundary"]
    expected_attempts = policy["source_attempt_boundary"]
    checks = {
        "recorded_pairs": snapshot["recorded_pairs"] == expected_pairs["recorded_pairs"],
        "completed_pairs": snapshot["completed_pairs"]
        == expected_pairs["completed_pairs_carried_forward"],
        "infrastructure_failures": snapshot["infrastructure_failures"]
        == expected_pairs["infrastructure_failures_excluded_and_rescheduled"],
        "pair_boundary_sha256": snapshot["pair_boundary_sha256"]
        == expected_pairs["canonical_sha256"],
        "recorded_attempts": snapshot["recorded_attempts"]
        == expected_attempts["recorded_attempts"],
        "attempt_boundary_sha256": snapshot["attempt_boundary_sha256"]
        == expected_attempts["canonical_sha256"],
    }
    if not all(checks.values()):
        raise TransportRetryFormalError(
            f"Original formal-run boundary changed after amendment: {checks}"
        )


def audit_commitment(root: Path) -> dict[str, Any]:
    value = _json(root / COMMITMENT)
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    policy = _json(root / POLICY)
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "amendment_matches": value.get("amendment_id") == policy.get("amendment_id"),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "bounded_retry_exact": value.get("maximum_attempts_per_inference") == 3,
        "large_batch_authorized": value.get("maximum_batch_pairs") == 756,
        "no_outcome_selection": value.get("outcome_based_selection") is False,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/live_runtime_transport_retry_v14.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/run_sqj_v14_qwen_formal_with_transport_retry.py",
        str(POLICY).replace("\\", "/"),
        "protocol/gates/phase32_qwen_inference_retry_amendment.md",
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def retry_statistics(attempts: list[dict[str, Any]]) -> dict[str, int]:
    by_logical: dict[str, list[dict[str, Any]]] = {}
    for row in attempts:
        by_logical.setdefault(str(row["logical_request_key"]), []).append(row)
    first_attempt_failures = 0
    ambiguous_attempts = 0
    salvaged = 0
    for rows in by_logical.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        first = ordered[0]
        if first["status"] in {"failed", "ambiguous"}:
            first_attempt_failures += 1
        ambiguous_attempts += sum(row["status"] == "ambiguous" for row in ordered)
        if any(row["status"] == "ambiguous" for row in ordered) and any(
            row["status"] == "completed" for row in ordered
        ):
            salvaged += 1
    return {
        "logical_requests": len(by_logical),
        "first_attempt_failures": first_attempt_failures,
        "ambiguous_attempts": ambiguous_attempts,
        "retry_salvaged_logical_requests": salvaged,
    }


def execute_next_prefix(
    *,
    root: Path,
    max_pairs: int,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    manifest_path = root / MANIFEST
    manifest = _json(manifest_path)
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise TransportRetryFormalError("Frozen parent audit failed")
    if not offline_test_mode:
        commitment = audit_commitment(root)
        if not commitment["passed"]:
            raise TransportRetryFormalError(
                f"Transport-retry commitment audit failed: {commitment['checks']}"
            )
    elif isinstance(transport, HttpsJsonTransport):
        raise TransportRetryFormalError("Offline test mode cannot use live HTTPS")

    policy = _json(root / POLICY)
    if max_pairs <= 0 or max_pairs > int(policy["maximum_batch_pairs"]):
        raise TransportRetryFormalError(
            f"max_pairs must be between 1 and {policy['maximum_batch_pairs']}"
        )
    if policy["parent_manifest_sha256"] != sha256_file(manifest_path):
        raise TransportRetryFormalError("Retry policy is not bound to the frozen manifest")
    schedule_path = root / SCHEDULE
    if policy["formal_schedule_sha256"] != sha256_file(schedule_path):
        raise TransportRetryFormalError("Formal schedule hash mismatch")
    if policy["requested_model"] != "qwen-plus":
        raise TransportRetryFormalError("The amended run must request exactly qwen-plus")

    billing = _json(root / str(policy["required_billing_attestation"]))
    if not str(billing.get("candidate_decision", "")).startswith(
        "RESOURCE PACK CONFIRMED"
    ):
        raise TransportRetryFormalError("Resource-pack billing attestation is missing")

    schedule = [
        row
        for row in _rows(schedule_path)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    if len(schedule) != int(policy["formal_pairs"]):
        raise TransportRetryFormalError("Qwen formal schedule count mismatch")

    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    spec = replace(
        specs[policy["provider_id"]],
        hard_total_token_cap=int(
            policy["formal_qwen_token_cap_including_all_sqj_v1_4_runs"]
        ),
    )
    authorization = resolve_live_authorization_v14(spec, environ)
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    run_root = run_root_override if run_root_override is not None else root / "runs/sqj_v14"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        if offline_test_mode:
            carried_pair_ids: set[str] = set()
        else:
            source = source_boundary_snapshot(ledger, str(policy["source_run_id"]))
            verify_source_boundary(source, policy)
            carried_pair_ids = {
                str(row["pair_id"])
                for row in source["pair_rows"]
                if row["status"] == "completed"
            }
        run_id = str(policy["new_run_id"])
        existing_new_rows = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id and row["provider_id"] == spec.provider_id
        ]
        existing_new_ids = {str(row["pair_id"]) for row in existing_new_rows}
        bundle_sha, code_hashes = runtime_bundle_hash(root)
        processed = 0
        newly_completed = 0
        exhausted_this_process = 0
        consecutive_exhausted = 0
        stopped_error_class: str | None = None
        stopped_error_text: str | None = None

        for row in schedule:
            pair_id = str(row["pair_id"])
            if pair_id in carried_pair_ids or pair_id in existing_new_ids:
                continue
            if processed >= max_pairs:
                break
            template = templates.get(str(row["template_id"]))
            if template is None:
                raise TransportRetryFormalError(
                    f"Unknown confirmatory template: {row['template_id']}"
                )
            prompt = (root / row["prompt_path"]).read_text(encoding="utf-8").strip()
            if sha256_text(prompt) != row["prompt_sha256"]:
                raise TransportRetryFormalError(f"Prompt hash mismatch: {pair_id}")
            model = RetryingBudgetedLiveRecoveryModelV14(
                spec=spec,
                authorization=authorization,
                transport=transport,
                ledger=ledger,
                protocol_id=str(manifest["protocol_id"]),
                manifest_sha256=sha256_file(manifest_path),
                run_id=run_id,
                run_kind="formal",
                pair_id=pair_id,
                repetition=int(row["repetition"]),
                run_attempt_cap=int(policy["formal_http_attempt_cap_for_new_run"]),
                raw_directory=run_root / "formal_retry/raw" / spec.provider_id,
                runtime_code_sha256=bundle_sha,
                maximum_attempts_per_logical_request=int(
                    policy["maximum_attempts_per_inference"]
                ),
                retry_backoff_seconds=tuple(policy["retry_backoff_seconds"]),
                sleep_fn=sleep_fn,
            )
            try:
                execute_pair_with_persistence(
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
                existing_new_ids.add(pair_id)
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
            existing_new_ids.add(pair_id)

        attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
        new_pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
        new_completed_ids = {
            str(row["pair_id"]) for row in new_pairs if row["status"] == "completed"
        }
        new_infrastructure_ids = {
            str(row["pair_id"])
            for row in new_pairs
            if row["status"] == "infrastructure_failure"
        }
        provider_block_ids = {
            str(row["pair_id"])
            for row in new_pairs
            if row["status"] == "provider_blocked"
        }
        combined_completed_ids = carried_pair_ids | new_completed_ids
        all_recorded_ids = carried_pair_ids | {str(row["pair_id"]) for row in new_pairs}
        unrecorded_pairs = len(schedule) - len(all_recorded_ids)
        unresolved_pairs = len(schedule) - len(combined_completed_ids)
        retry_stats = retry_statistics(attempts)
        qwen_completed = [
            row
            for row in ledger.rows()
            if row["provider_id"] == spec.provider_id and row["status"] == "completed"
        ]
    finally:
        ledger.close()

    if stopped_error_class is not None or provider_block_ids:
        decision = "STOP AND REVIEW AMENDED QWEN FORMAL RUN"
    elif len(combined_completed_ids) == len(schedule):
        decision = "AMENDED QWEN FORMAL BLOCK COMPLETE"
    elif unrecorded_pairs == 0 and new_infrastructure_ids:
        decision = "FORMAL HAS EXHAUSTED INFRASTRUCTURE PAIRS - REPAIR REQUIRED"
    else:
        decision = "CONTINUE AMENDED QWEN FORMAL PREFIX"

    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": decision,
        "protocol_id": manifest["protocol_id"],
        "amendment_id": policy["amendment_id"],
        "manifest_sha256": sha256_file(manifest_path),
        "provider_id": spec.provider_id,
        "requested_model": spec.requested_model,
        "confirmatory_evidence": True,
        "source_completed_pairs_carried_forward": len(carried_pair_ids),
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": newly_completed,
        "exhausted_pairs_this_process": exhausted_this_process,
        "new_run_completed_pairs": len(new_completed_ids),
        "combined_completed_pairs": len(combined_completed_ids),
        "new_run_infrastructure_failure_pairs": len(new_infrastructure_ids),
        "provider_block_pairs": len(provider_block_ids),
        "scheduled_pairs": len(schedule),
        "unrecorded_schedule_pairs": unrecorded_pairs,
        "unresolved_pairs": unresolved_pairs,
        "formal_http_attempts_new_run": len(attempts),
        "first_attempt_failures_new_run": retry_stats["first_attempt_failures"],
        "ambiguous_attempts_new_run": retry_stats["ambiguous_attempts"],
        "retry_salvaged_logical_requests_new_run": retry_stats[
            "retry_salvaged_logical_requests"
        ],
        "formal_input_tokens_new_run": sum(
            int(row["input_tokens"] or 0) for row in attempts
        ),
        "formal_output_tokens_new_run": sum(
            int(row["output_tokens"] or 0) for row in attempts
        ),
        "aggregate_qwen_tokens_including_smoke_and_old_run": sum(
            int(row["total_tokens"] or 0) for row in qwen_completed
        ),
        "returned_models_new_run": sorted(
            {row["returned_model"] for row in attempts if row["returned_model"]}
        ),
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
    }
    output = run_root / "formal_retry/progress_aliyun_qwen_beijing.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pairs", type=int, default=81)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact transport-retry confirmation is required"}))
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
        "combined_completed_pairs",
        "scheduled_pairs",
        "unrecorded_schedule_pairs",
        "formal_http_attempts_new_run",
        "first_attempt_failures_new_run",
        "ambiguous_attempts_new_run",
        "retry_salvaged_logical_requests_new_run",
        "aggregate_qwen_tokens_including_smoke_and_old_run",
        "returned_models_new_run",
        "stopped_error_class",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible}, sort_keys=True))
    return 0 if report["stopped_error_class"] is None else 3


if __name__ == "__main__":
    raise SystemExit(main())
