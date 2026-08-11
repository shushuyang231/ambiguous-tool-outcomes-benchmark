#!/usr/bin/env python3
"""Run a frozen, resumable official-provider replication subset."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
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
from ambiguous_agents.live_runtime_complete_response_v14 import (
    CompleteResponseAwareRetryingModelV14,
    complete_protocol_violation_attempts,
)
from ambiguous_agents.live_runtime_protocol_v14 import (
    execute_pair_with_protocol_persistence,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import (
    InferenceRetryLedgerV14,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_APPROVE_SQJ_V1_4_OFFICIAL_REPLICATION_FORMAL"
POLICY = Path("configs/official_replication_policy_v1_4.json")
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_official_replication.json")
PROVIDER_PLAN = Path("configs/provider_plan_sqj_v1_4.json")
ALLOWED_PROVIDERS = {"moonshot_kimi_official", "deepseek_official"}


class OfficialReplicationFormalError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise OfficialReplicationFormalError(f"Expected JSON object: {path}")
    return value


def _rows(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/live_runtime_transport_retry_v14.py",
        "src/ambiguous_agents/live_runtime_protocol_v14.py",
        "src/ambiguous_agents/live_runtime_complete_response_v14.py",
        "src/ambiguous_agents/provider_adapters.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/run_sqj_v14_official_replication_formal.py",
        str(POLICY).replace("\\", "/"),
        str(COMMITMENT).replace("\\", "/"),
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def _audit_smoke(root: Path, run_root: Path, provider_id: str) -> dict[str, Any]:
    report_path = run_root / "authenticated_smoke" / provider_id / "smoke_report.json"
    if not report_path.is_file():
        raise OfficialReplicationFormalError(
            f"Authenticated smoke report is missing for {provider_id}"
        )
    report = _json(report_path)
    checks = report.get("checks") or {}
    required = {
        "frozen_parent_and_commitment_passed",
        "authenticated_model_list_contains_exact_id",
        "returned_model_identity_exact",
        "nonthinking_wire_contract",
        "valid_multi_turn_tool_followup",
        "no_complete_protocol_violation",
        "one_completed_pair",
        "no_infrastructure_exhaustion",
        "positive_beosr_not_required",
        "no_api_key_persisted",
    }
    valid = (
        report.get("candidate_decision") == "GO TO FROZEN OFFICIAL FORMAL SUBSET"
        and report.get("confirmatory_evidence") is False
        and report.get("provider_id") == provider_id
        and required <= set(checks)
        and all(checks[name] is True for name in required)
        and report.get("api_key_persisted") is False
    )
    if not valid:
        raise OfficialReplicationFormalError(
            f"Authenticated smoke report failed validation for {provider_id}"
        )
    return report


def _retry_statistics(attempts: list[dict[str, Any]]) -> dict[str, int]:
    by_logical: dict[str, list[dict[str, Any]]] = {}
    for row in attempts:
        by_logical.setdefault(str(row["logical_request_key"]), []).append(row)
    first_failures = 0
    salvaged = 0
    exhausted = 0
    for rows in by_logical.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        if ordered and ordered[0]["status"] != "completed":
            first_failures += 1
        if len(ordered) > 1 and ordered[-1]["status"] == "completed":
            salvaged += 1
        if ordered and ordered[-1]["status"] in {"ambiguous", "failed"} and not bool(
            ordered[-1]["retryable"]
        ):
            exhausted += 1
    return {
        "logical_requests": len(by_logical),
        "first_attempt_failures": first_failures,
        "retry_salvaged_logical_requests": salvaged,
        "exhausted_logical_requests": exhausted,
    }


def execute_next_prefix(
    *,
    root: Path,
    provider_id: str,
    max_pairs: int,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    if provider_id not in ALLOWED_PROVIDERS:
        raise OfficialReplicationFormalError(f"Unapproved provider: {provider_id}")
    if not audit_freeze(root, root / MANIFEST)["candidate_decision"].startswith(
        "FROZEN"
    ):
        raise OfficialReplicationFormalError("Frozen v1.4 parent audit failed")
    if not offline_test_mode:
        from tools.audit_sqj_v14_official_replication_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise OfficialReplicationFormalError(
                f"Official replication commitment failed: {commitment['checks']}"
            )
    elif isinstance(transport, HttpsJsonTransport):
        raise OfficialReplicationFormalError("Offline mode cannot use live transport")

    policy = _json(root / POLICY)
    provider_policy = policy["providers"][provider_id]
    formal_policy = policy["formal"]
    if max_pairs <= 0 or max_pairs > int(formal_policy["maximum_batch_pairs"]):
        raise OfficialReplicationFormalError(
            f"max_pairs must be between 1 and {formal_policy['maximum_batch_pairs']}"
        )
    if sha256_file(root / MANIFEST) != policy["parent_manifest_sha256"]:
        raise OfficialReplicationFormalError("Parent manifest hash mismatch")
    if sha256_file(root / SCHEDULE) != policy["formal_schedule_sha256"]:
        raise OfficialReplicationFormalError("Formal schedule hash mismatch")
    if policy.get("prism_authorized") is not False or formal_policy.get(
        "providers_are_pooled"
    ) is not False:
        raise OfficialReplicationFormalError("Provider boundary policy changed")

    schedule = [
        row for row in _rows(root / SCHEDULE) if row["provider_id"] == provider_id
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    expected_pairs = int(provider_policy["formal_pairs"])
    if len(schedule) != expected_pairs or expected_pairs != 36:
        raise OfficialReplicationFormalError("Official formal subset must contain 36 pairs")
    if any(
        row["requested_model"] != provider_policy["requested_model"]
        or row["evidence_tier"] != "confirmatory_replication"
        for row in schedule
    ):
        raise OfficialReplicationFormalError("Frozen schedule provider identity changed")

    specs = load_provider_specs_v14(root / PROVIDER_PLAN)
    original_spec = specs[provider_id]
    if (
        original_spec.requested_model != provider_policy["requested_model"]
        or original_spec.base_url != provider_policy["base_url"]
        or original_spec.api_key_environment
        != provider_policy["credential_environment"]
    ):
        raise OfficialReplicationFormalError("Provider plan differs from frozen policy")
    base_spec = replace(
        original_spec,
        hard_total_token_cap=int(provider_policy["hard_total_token_cap"]),
    )
    authorization = resolve_live_authorization_v14(base_spec, environ)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/official_replication"
    )
    if not offline_test_mode:
        _audit_smoke(root, run_root, provider_id)

    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    run_id = f"formal-{policy['execution_id']}-{provider_id}"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    stopped_error_class: str | None = None
    stopped_error_text: str | None = None
    processed = 0
    completed_new = 0
    exhausted_new = 0
    consecutive_exhausted = 0
    try:
        all_pairs_before = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id and row["provider_id"] == provider_id
        ]
        existing_ids = {str(row["pair_id"]) for row in all_pairs_before}
        attempts_before = len(
            [row for row in ledger.rows() if row["run_id"] == run_id]
        )
        bundle_sha, code_hashes = runtime_bundle_hash(root)
        for row in schedule:
            pair_id = str(row["pair_id"])
            if pair_id in existing_ids:
                continue
            if processed >= max_pairs:
                break
            template = templates.get(str(row["template_id"]))
            if template is None:
                raise OfficialReplicationFormalError(
                    f"Unknown confirmatory template: {row['template_id']}"
                )
            prompt = (root / str(row["prompt_path"])).read_text(
                encoding="utf-8"
            ).strip()
            if sha256_text(prompt) != row["prompt_sha256"]:
                raise OfficialReplicationFormalError(f"Prompt hash mismatch: {pair_id}")

            # Exact-envelope protocol defects carry usage only in their retained raw
            # response. Subtract those tokens from the fixed cap before the next call.
            try:
                prior_violations = complete_protocol_violation_attempts(
                    ledger, spec=base_spec, run_id=run_id
                )
            except ProviderAdapterError as exc:
                stopped_error_class = type(exc).__name__
                stopped_error_text = str(exc)
                break
            derived_invalid_tokens = sum(item.total_tokens for _, item in prior_violations)
            pair_spec = replace(
                base_spec,
                hard_total_token_cap=int(provider_policy["hard_total_token_cap"])
                - derived_invalid_tokens,
            )
            model = CompleteResponseAwareRetryingModelV14(
                spec=pair_spec,
                authorization=authorization,
                transport=transport,
                ledger=ledger,
                protocol_id=str(policy["protocol_id"]),
                manifest_sha256=sha256_file(root / MANIFEST),
                run_id=run_id,
                run_kind="formal",
                pair_id=pair_id,
                repetition=int(row["repetition"]),
                run_attempt_cap=int(original_spec.maximum_formal_http_attempts),
                raw_directory=run_root / "formal" / provider_id / "raw",
                runtime_code_sha256=bundle_sha,
                maximum_attempts_per_logical_request=int(
                    formal_policy["maximum_attempts_per_inference"]
                ),
                retry_backoff_seconds=tuple(formal_policy["retry_backoff_seconds"]),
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
                exhausted_new += 1
                consecutive_exhausted += 1
                existing_ids.add(pair_id)
                if consecutive_exhausted >= int(
                    formal_policy["maximum_consecutive_exhausted_pairs"]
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
            completed_new += 1
            consecutive_exhausted = 0
            existing_ids.add(pair_id)

        attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
        pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id and row["provider_id"] == provider_id
        ]
        violations = complete_protocol_violation_attempts(
            ledger, spec=base_spec, run_id=run_id
        )
        attempt_count_new = len(attempts) - attempts_before
    finally:
        ledger.close()

    pair_ids = {str(row["pair_id"]) for row in pairs}
    scheduled_ids = {str(row["pair_id"]) for row in schedule}
    statuses = Counter(str(row["status"]) for row in pairs)
    retry = _retry_statistics(attempts)
    violation_tokens = sum(item.total_tokens for _, item in violations)
    input_tokens = sum(int(row["input_tokens"] or 0) for row in attempts) + sum(
        item.input_tokens for _, item in violations
    )
    output_tokens = sum(int(row["output_tokens"] or 0) for row in attempts) + sum(
        item.output_tokens for _, item in violations
    )
    estimate = (
        input_tokens
        * float(provider_policy["conservative_price_usd_per_million_input"])
        + output_tokens * float(provider_policy["price_usd_per_million_output"])
    ) / 1_000_000
    unexpected_ids = pair_ids - scheduled_ids
    missing = scheduled_ids - pair_ids
    provider_block = statuses["provider_blocked"]
    if stopped_error_class is not None or provider_block or unexpected_ids:
        decision = "STOP AND REVIEW OFFICIAL FORMAL SUBSET"
    elif not missing:
        decision = "OFFICIAL FORMAL SUBSET COMPLETE"
    else:
        decision = "CONTINUE FROZEN OFFICIAL FORMAL SUBSET"
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["execution_id"],
        "provider_id": provider_id,
        "requested_model": base_spec.requested_model,
        "returned_models": sorted(
            {
                str(row["returned_model"])
                for row in attempts
                if row.get("returned_model")
            }
            | {item.returned_model for _, item in violations}
        ),
        "candidate_decision": decision,
        "confirmatory_evidence": True,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pairs),
        "completed_pairs": statuses["completed"],
        "infrastructure_failure_pairs": statuses["infrastructure_failure"],
        "provider_block_pairs": provider_block,
        "missing_pairs": len(missing),
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": completed_new,
        "newly_exhausted_pairs_this_process": exhausted_new,
        "new_http_attempts_this_process": attempt_count_new,
        "stored_http_attempts": len(attempts),
        "attempt_status_counts": dict(sorted(Counter(str(row["status"]) for row in attempts).items())),
        **retry,
        "complete_protocol_violation_attempts": len(violations),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens_including_protocol_violations": input_tokens + output_tokens,
        "protocol_violation_tokens_derived_from_raw": violation_tokens,
        "conservative_list_price_estimate_usd": round(estimate, 6),
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "api_key_persisted": False,
    }
    output = run_root / "formal" / provider_id / "progress.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=sorted(ALLOWED_PROVIDERS))
    parser.add_argument("--max-pairs", type=int, default=36)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact official formal confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = execute_next_prefix(
            root=root,
            provider_id=args.provider,
            max_pairs=args.max_pairs,
            transport=HttpsJsonTransport(),
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "STOP AND REVIEW OFFICIAL FORMAL SUBSET",
                    "inference_attempts_may_have_occurred": True,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 2
    visible_keys = (
        "candidate_decision",
        "provider_id",
        "requested_model",
        "returned_models",
        "scheduled_pairs",
        "recorded_pairs",
        "completed_pairs",
        "infrastructure_failure_pairs",
        "provider_block_pairs",
        "missing_pairs",
        "newly_processed_pairs_this_process",
        "new_http_attempts_this_process",
        "first_attempt_failures",
        "retry_salvaged_logical_requests",
        "complete_protocol_violation_attempts",
        "total_tokens_including_protocol_violations",
        "conservative_list_price_estimate_usd",
        "stopped_error_class",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible_keys}, sort_keys=True))
    return 0 if report["candidate_decision"] != "STOP AND REVIEW OFFICIAL FORMAL SUBSET" else 3


if __name__ == "__main__":
    raise SystemExit(main())
