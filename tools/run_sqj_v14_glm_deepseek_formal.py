#!/usr/bin/env python3
"""Run one frozen, resumable GLM or DeepSeek v1.4 replication subset."""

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
    complete_protocol_violation_attempts,
)
from ambiguous_agents.live_runtime_glm_amendment_v14 import (
    AmendedCompleteResponseRetryingModelV14,
)
from ambiguous_agents.live_runtime_protocol_v14 import (
    execute_pair_with_protocol_persistence,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import (
    MANIFEST,
    PROVIDERS,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    read_json,
    retry_statistics,
    runtime_bundle_hash,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_FORMAL"


class AmendedFormalError(RuntimeError):
    pass


def _audit_smoke(run_root: Path, provider_id: str) -> dict[str, Any]:
    path = run_root / "authenticated_smoke" / provider_id / "smoke_report.json"
    if not path.is_file():
        raise AmendedFormalError(f"Smoke report is missing for {provider_id}")
    report = read_json(path)
    checks = report.get("checks") or {}
    required = {
        "frozen_parent_and_amendment_commitment_passed",
        "identity_metadata_gate",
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
        report.get("candidate_decision")
        == "GO TO FROZEN GLM/DEEPSEEK FORMAL SUBSET"
        and report.get("confirmatory_evidence") is False
        and report.get("provider_id") == provider_id
        and required <= set(checks)
        and all(checks[name] is True for name in required)
        and report.get("api_key_persisted") is False
    )
    if not valid:
        raise AmendedFormalError(f"Smoke report failed validation for {provider_id}")
    return report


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
    if provider_id not in PROVIDERS:
        raise AmendedFormalError(f"Unapproved amended provider: {provider_id}")
    policy, schedule_all, specs = load_frozen_design(root)
    if not offline_test_mode:
        from tools.audit_sqj_v14_glm_deepseek_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise AmendedFormalError(
                f"GLM/DeepSeek commitment failed: {commitment['checks']}"
            )
    elif isinstance(transport, HttpsJsonTransport):
        raise AmendedFormalError("Offline mode cannot use live transport")
    formal_policy = policy["formal"]
    if max_pairs <= 0 or max_pairs > int(formal_policy["maximum_batch_pairs"]):
        raise AmendedFormalError(
            f"max_pairs must be between 1 and {formal_policy['maximum_batch_pairs']}"
        )
    schedule = provider_schedule(schedule_all, provider_id)
    spec = specs[provider_id]
    provider_policy = policy["providers"][provider_id]
    authorization = resolve_live_authorization_v14(spec, environ)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/glm_deepseek_replication"
    )
    if not offline_test_mode:
        _audit_smoke(run_root, provider_id)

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
        before_pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id and row["provider_id"] == provider_id
        ]
        existing_ids = {str(row["pair_id"]) for row in before_pairs}
        attempts_before = len(
            [row for row in ledger.rows() if row["run_id"] == run_id]
        )
        bundle_sha, code_hashes = runtime_bundle_hash(
            root, entry_points=("tools/run_sqj_v14_glm_deepseek_formal.py",)
        )
        for row in schedule:
            pair_id = str(row["pair_id"])
            if pair_id in existing_ids:
                continue
            if processed >= max_pairs:
                break
            template = templates.get(str(row["template_id"]))
            if template is None:
                raise AmendedFormalError(f"Unknown template: {row['template_id']}")
            prompt = (root / str(row["prompt_path"])).read_text(
                encoding="utf-8"
            ).strip()
            if sha256_text(prompt) != row["prompt_sha256"]:
                raise AmendedFormalError(f"Prompt hash mismatch: {pair_id}")
            try:
                prior_violations = complete_protocol_violation_attempts(
                    ledger, spec=spec, run_id=run_id
                )
            except ProviderAdapterError as exc:
                stopped_error_class = type(exc).__name__
                stopped_error_text = str(exc)
                break
            derived_invalid_tokens = sum(item.total_tokens for _, item in prior_violations)
            pair_spec = replace(
                spec,
                hard_total_token_cap=int(provider_policy["hard_total_token_cap"])
                - derived_invalid_tokens,
            )
            model = AmendedCompleteResponseRetryingModelV14(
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
                run_attempt_cap=int(provider_policy["maximum_formal_http_attempts"]),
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
            ledger, spec=spec, run_id=run_id
        )
        new_attempts = len(attempts) - attempts_before
    finally:
        ledger.close()

    scheduled_ids = {str(row["pair_id"]) for row in schedule}
    observed_ids = {str(row["pair_id"]) for row in pairs}
    statuses = Counter(str(row["status"]) for row in pairs)
    retry = retry_statistics(attempts)
    input_tokens = sum(int(row["input_tokens"] or 0) for row in attempts) + sum(
        item.input_tokens for _, item in violations
    )
    output_tokens = sum(int(row["output_tokens"] or 0) for row in attempts) + sum(
        item.output_tokens for _, item in violations
    )
    estimate = cost_estimate(
        provider_id, provider_policy, input_tokens, output_tokens
    )
    missing = scheduled_ids - observed_ids
    unexpected = observed_ids - scheduled_ids
    if stopped_error_class or statuses["provider_blocked"] or unexpected:
        decision = "STOP AND REVIEW AMENDED FORMAL SUBSET"
    elif not missing:
        decision = "AMENDED FORMAL SUBSET COMPLETE"
    else:
        decision = "CONTINUE FROZEN AMENDED FORMAL SUBSET"
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["execution_id"],
        "provider_id": provider_id,
        "serving_source": provider_policy["serving_source"],
        "evidence_role": provider_policy["evidence_role"],
        "requested_model": spec.requested_model,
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
        "provider_block_pairs": statuses["provider_blocked"],
        "missing_pairs": len(missing),
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": completed_new,
        "newly_exhausted_pairs_this_process": exhausted_new,
        "new_http_attempts_this_process": new_attempts,
        "stored_http_attempts": len(attempts),
        "attempt_status_counts": dict(
            sorted(Counter(str(row["status"]) for row in attempts).items())
        ),
        **retry,
        "complete_protocol_violation_attempts": len(violations),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens_including_protocol_violations": input_tokens + output_tokens,
        "list_price_estimate": estimate,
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
    parser.add_argument("--provider", required=True, choices=list(PROVIDERS))
    parser.add_argument("--max-pairs", type=int, default=36)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact amended formal confirmation is required"}))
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
                    "candidate_decision": "STOP AND REVIEW AMENDED FORMAL SUBSET",
                    "inference_attempts_may_have_occurred": True,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible_keys = (
        "candidate_decision",
        "provider_id",
        "serving_source",
        "evidence_role",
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
        "list_price_estimate",
        "stopped_error_class",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible_keys}, sort_keys=True))
    return 0 if report["candidate_decision"] != "STOP AND REVIEW AMENDED FORMAL SUBSET" else 3


if __name__ == "__main__":
    raise SystemExit(main())
