#!/usr/bin/env python3
"""Audit the frozen exploratory Qwen error-analysis plan offline."""

from __future__ import annotations

import json
from pathlib import Path

from tools.analyze_sqj_v14_qwen_errors import (
    COMMITMENT,
    POLICY,
    audit_error_commitment,
)
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import _json


ROOT = Path(__file__).resolve().parents[1]


def audit(root: Path = ROOT) -> dict:
    policy = _json(root / POLICY)
    value = _json(root / COMMITMENT)
    commitment = audit_error_commitment(root)
    checks = {
        **commitment["checks"],
        "policy_analysis_id_exact": value.get("analysis_id")
        == policy.get("analysis_id"),
        "provider_and_alias_exact": value.get("provider_id")
        == policy.get("provider_id")
        and value.get("requested_model") == policy.get("requested_model"),
        "planned_tables_exact": value.get("planned_tables")
        == policy.get("planned_tables"),
        "intent_to_evaluate_preserved": value.get("intent_to_evaluate_is_primary")
        is True,
        "internal_mechanism_claims_forbidden": value.get(
            "internal_mechanism_claims_permitted"
        )
        is False,
        "outcome_suppression_forbidden": value.get(
            "outcome_based_table_suppression"
        )
        is False,
        "no_network": value.get("no_network_requests") is True,
        "results_unseen_at_freeze": value.get("subgroup_results_inspected_before_freeze")
        is False,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": commitment["file_checks"],
        "final_boundary": commitment["final_boundary"],
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO QWEN ERROR-ANALYSIS FREEZE",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 2
    decision = (
        "QWEN ERROR-ANALYSIS PLAN FROZEN - GO TO OFFLINE ANALYSIS"
        if report["passed"]
        else "NO-GO QWEN ERROR-ANALYSIS FREEZE"
    )
    print(
        json.dumps(
            {
                "candidate_decision": decision,
                "model_api_calls": 0,
                "network_requests": 0,
                "checks": report["checks"],
                "commitment_sha256": (
                    sha256_file(ROOT / COMMITMENT)
                    if (ROOT / COMMITMENT).is_file()
                    else None
                ),
            },
            sort_keys=True,
        )
    )
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
