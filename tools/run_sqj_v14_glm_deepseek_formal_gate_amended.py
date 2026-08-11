#!/usr/bin/env python3
"""Run unchanged v8 formal inference after the audited smoke-gate correction."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.live_runtime import HttpsJsonTransport
from tools import run_sqj_v14_glm_deepseek_formal as parent_formal
from tools.audit_sqj_v14_smoke_gate_amendment import (
    COMMITMENT as GATE_COMMITMENT,
)
from tools.audit_sqj_v14_smoke_gate_amendment import audit as audit_gate_amendment
from tools.protocol_freeze_audit import sha256_file
from tools.review_sqj_v14_glm_deepseek_smoke_gate import GO_DECISION
from tools.sqj_v14_glm_deepseek_common import PROVIDERS, read_json


CONFIRMATION = "I_APPROVE_SQJ_V1_4_SMOKE_GATE_AMENDED_FORMAL"


class SmokeGateAmendedFormalError(RuntimeError):
    pass


def audit_formal_gate_review(run_root: Path, provider_id: str) -> dict[str, Any]:
    path = (
        run_root
        / "authenticated_smoke"
        / provider_id
        / "formal_gate_review.json"
    )
    if not path.is_file():
        raise SmokeGateAmendedFormalError(
            f"Formal smoke-gate review is missing for {provider_id}"
        )
    report = read_json(path)
    source_path = Path(str(report.get("source_smoke_report") or ""))
    blocking = report.get("blocking_compatibility_checks") or {}
    metadata = report.get("metadata_checks") or {}
    behavior = report.get("behavioral_observation") or {}
    valid = (
        report.get("candidate_decision") == GO_DECISION
        and report.get("provider_id") == provider_id
        and report.get("confirmatory_evidence") is False
        and bool(blocking)
        and all(value is True for value in blocking.values())
        and bool(metadata)
        and all(value is True for value in metadata.values())
        and behavior.get("retained_without_retry_or_cleanup") is True
        and behavior.get("blocking_for_provider_compatibility") is False
        and behavior.get("scored_in_formal_if_repeated") is True
        and source_path.is_file()
        and sha256_file(source_path) == report.get("source_smoke_report_sha256")
    )
    if not valid:
        raise SmokeGateAmendedFormalError(
            f"Formal smoke-gate review failed validation for {provider_id}"
        )
    report["report"] = str(path.resolve())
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
    sleep_fn: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    if provider_id not in PROVIDERS:
        raise SmokeGateAmendedFormalError(f"Unapproved provider: {provider_id}")
    actual_run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/glm_deepseek_replication"
    )
    gate_review: dict[str, Any] | None = None
    if not offline_test_mode:
        amendment = audit_gate_amendment(root)
        if not amendment["passed"]:
            raise SmokeGateAmendedFormalError("Smoke-gate amendment audit failed")
        gate_review = audit_formal_gate_review(actual_run_root, provider_id)

    original_audit = parent_formal._audit_smoke
    if gate_review is not None:
        parent_formal._audit_smoke = (
            lambda _run_root, checked_provider: gate_review
            if checked_provider == provider_id
            else original_audit(_run_root, checked_provider)
        )
    try:
        kwargs: dict[str, Any] = {
            "root": root,
            "provider_id": provider_id,
            "max_pairs": max_pairs,
            "transport": transport,
            "environ": environ,
            "run_root_override": run_root_override,
            "offline_test_mode": offline_test_mode,
        }
        if sleep_fn is not None:
            kwargs["sleep_fn"] = sleep_fn
        report = parent_formal.execute_next_prefix(**kwargs)
    finally:
        parent_formal._audit_smoke = original_audit

    report.update(
        {
            "smoke_gate_amendment_id": (
                audit_gate_amendment(root)["amendment_id"]
                if not offline_test_mode
                else "offline-test-smoke-gate-amendment"
            ),
            "smoke_gate_review": (
                gate_review.get("report") if gate_review is not None else None
            ),
            "smoke_behavioral_protocol_errors_retained": (
                gate_review["behavioral_observation"]["protocol_error_count"]
                if gate_review is not None
                else 0
            ),
            "formal_schedule_prompt_scoring_changed": False,
            "formal_inference_runtime_is_parent_v8": True,
            "preflight_wrapper_sha256": sha256_file(Path(__file__)),
            "smoke_gate_commitment_sha256": (
                sha256_file(root / GATE_COMMITMENT)
                if not offline_test_mode
                else None
            ),
        }
    )
    output = Path(str(report["report"]))
    output.write_text(
        json.dumps(
            {key: value for key, value in report.items() if key != "report"},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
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
        "smoke_gate_amendment_id",
        "smoke_behavioral_protocol_errors_retained",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible_keys}, sort_keys=True))
    return 0 if report["candidate_decision"] != "STOP AND REVIEW AMENDED FORMAL SUBSET" else 3


if __name__ == "__main__":
    raise SystemExit(main())
