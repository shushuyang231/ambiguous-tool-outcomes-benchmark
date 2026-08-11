#!/usr/bin/env python3
"""Review a retained non-confirmatory smoke for technical formal compatibility."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import PROVIDERS, read_json


AMENDMENT_POLICY = Path(
    "configs/glm_deepseek_smoke_gate_amendment_v1_4.json"
)
AMENDMENT_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_smoke_gate_amendment.json"
)
DEFAULT_RUN_ROOT = Path("runs/sqj_v14/glm_deepseek_replication")
GO_DECISION = (
    "GO TO UNCHANGED FROZEN FORMAL SUBSET UNDER SMOKE-GATE AMENDMENT"
)


class SmokeGateReviewError(RuntimeError):
    pass


def evaluate_smoke_compatibility(
    *,
    provider_id: str,
    source_report: Mapping[str, Any],
    outcomes: Sequence[Mapping[str, Any]],
    amendment_policy: Mapping[str, Any],
) -> dict[str, Any]:
    """Separate technical compatibility from retained model behavior."""

    if provider_id not in PROVIDERS:
        raise SmokeGateReviewError(f"Unapproved provider: {provider_id}")
    source_checks = source_report.get("checks")
    if not isinstance(source_checks, Mapping):
        raise SmokeGateReviewError("Source smoke report has no checks object")
    required = amendment_policy.get("blocking_compatibility_checks")
    if not isinstance(required, list) or not required:
        raise SmokeGateReviewError("Amendment has no blocking checks")
    blocking = {str(name): source_checks.get(str(name)) is True for name in required}
    metadata_checks = {
        "source_is_nonconfirmatory": source_report.get("confirmatory_evidence") is False,
        "source_provider_matches": source_report.get("provider_id") == provider_id,
        "source_key_not_persisted": source_report.get("api_key_persisted") is False,
        "source_has_exact_requested_model": bool(source_report.get("returned_models"))
        and source_report.get("returned_models")
        == [source_report.get("requested_model")],
        "outcomes_are_present": len(outcomes) == 2,
    }
    behavioral_errors = [
        str(outcome["protocol_error"])
        for outcome in outcomes
        if outcome.get("protocol_error")
    ]
    behavior = {
        "source_no_complete_protocol_violation": source_checks.get(
            "no_complete_protocol_violation"
        )
        is True,
        "protocol_error_count": len(behavioral_errors),
        "protocol_errors": behavioral_errors,
        "exactly_once_successes": sum(
            outcome.get("exactly_once_success") is True for outcome in outcomes
        ),
        "outcome_count": len(outcomes),
        "retained_without_retry_or_cleanup": True,
        "blocking_for_provider_compatibility": False,
        "scored_in_formal_if_repeated": True,
    }
    passed = all(blocking.values()) and all(metadata_checks.values())
    return {
        "candidate_decision": GO_DECISION if passed else "NO-GO TECHNICAL SMOKE COMPATIBILITY",
        "provider_id": provider_id,
        "blocking_compatibility_checks": blocking,
        "metadata_checks": metadata_checks,
        "behavioral_observation": behavior,
        "source_candidate_decision": source_report.get("candidate_decision"),
        "confirmatory_evidence": False,
        "formal_schedule_changed": False,
        "formal_prompt_changed": False,
        "formal_scoring_changed": False,
        "provider_selection_based_on_smoke_behavior": False,
    }


def _load_source_outcomes(
    run_root: Path, source_report: Mapping[str, Any], provider_id: str
) -> list[dict[str, Any]]:
    execution_id = source_report.get("execution_id")
    if not isinstance(execution_id, str) or not execution_id:
        raise SmokeGateReviewError("Source smoke report has no execution ID")
    run_id = f"authenticated-smoke-{execution_id}-{provider_id}"
    database = run_root / "live/live.sqlite3"
    if not database.is_file():
        raise SmokeGateReviewError("Smoke ledger is missing")
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            "SELECT * FROM pair_results WHERE run_id=? ORDER BY rowid", (run_id,)
        ).fetchall()
    finally:
        connection.close()
    if len(rows) != 1 or rows[0]["status"] != "completed":
        raise SmokeGateReviewError("Expected one completed persisted smoke pair")
    result = json.loads(str(rows[0]["result_json"]))
    outcomes = result.get("outcomes")
    if not isinstance(outcomes, list):
        raise SmokeGateReviewError("Persisted smoke pair has no outcomes")
    return [dict(outcome) for outcome in outcomes]


def review_persisted_smoke(
    root: Path, provider_id: str, *, run_root: Path | None = None
) -> dict[str, Any]:
    from tools.audit_sqj_v14_smoke_gate_amendment import audit

    amendment_audit = audit(root)
    if not amendment_audit["passed"]:
        raise SmokeGateReviewError("Smoke-gate amendment audit failed")
    actual_run_root = run_root or root / DEFAULT_RUN_ROOT
    source_path = (
        actual_run_root / "authenticated_smoke" / provider_id / "smoke_report.json"
    )
    if not source_path.is_file():
        raise SmokeGateReviewError(f"Source smoke report is missing for {provider_id}")
    source_report = read_json(source_path)
    policy = read_json(root / AMENDMENT_POLICY)
    outcomes = _load_source_outcomes(actual_run_root, source_report, provider_id)
    report = evaluate_smoke_compatibility(
        provider_id=provider_id,
        source_report=source_report,
        outcomes=outcomes,
        amendment_policy=policy,
    )
    report.update(
        {
            "schema_version": 1,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "amendment_id": policy["amendment_id"],
            "parent_execution_id": policy["parent_execution_id"],
            "source_smoke_report": str(source_path.resolve()),
            "source_smoke_report_sha256": sha256_file(source_path),
            "amendment_commitment_sha256": sha256_file(
                root / AMENDMENT_COMMITMENT
            ),
            "network_requests": 0,
            "api_keys_read": False,
        }
    )
    output = (
        actual_run_root
        / "authenticated_smoke"
        / provider_id
        / "formal_gate_review.json"
    )
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=list(PROVIDERS))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = review_persisted_smoke(root, args.provider)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO TECHNICAL SMOKE COMPATIBILITY",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        key: report[key]
        for key in (
            "candidate_decision",
            "provider_id",
            "source_candidate_decision",
            "blocking_compatibility_checks",
            "behavioral_observation",
            "confirmatory_evidence",
            "network_requests",
            "api_keys_read",
            "report",
        )
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"] == GO_DECISION else 3


if __name__ == "__main__":
    raise SystemExit(main())
