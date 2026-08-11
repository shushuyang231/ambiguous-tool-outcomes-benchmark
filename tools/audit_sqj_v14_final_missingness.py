#!/usr/bin/env python3
"""Audit the frozen final Qwen missingness analysis without network use."""

from __future__ import annotations

import json
from pathlib import Path

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from tools.analyze_sqj_v14_qwen_final_missingness import (
    COMMITMENT,
    DATABASE,
    MANIFEST,
    PARENT_COMMITMENT,
    POLICY,
    PROTOCOL_POLICY,
    TRANSPORT_POLICY,
    _verify_missing_rows,
    audit_final_commitment,
    final_retry_boundary_snapshot,
    verify_final_retry_boundary,
)
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import (
    _json,
    audit_protocol_commitment,
    retry_prefix_snapshot,
    verify_retry_prefix,
)
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    source_boundary_snapshot,
    verify_source_boundary,
)


ROOT = Path(__file__).resolve().parents[1]


def audit(root: Path = ROOT, database_path: Path | None = None) -> dict:
    value = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    transport_policy = _json(root / TRANSPORT_POLICY)
    protocol_policy = _json(root / PROTOCOL_POLICY)
    ledger = InferenceRetryLedgerV14(database_path or (root / DATABASE))
    try:
        source = source_boundary_snapshot(ledger, str(policy["source_run_id"]))
        verify_source_boundary(source, transport_policy)
        protocol_prefix = retry_prefix_snapshot(ledger, protocol_policy)
        verify_retry_prefix(protocol_prefix, protocol_policy)
        final_boundary = final_retry_boundary_snapshot(ledger, policy)
        verify_final_retry_boundary(final_boundary, policy)
        retry_pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == policy["retry_run_id"]
        ]
        missing = _verify_missing_rows(
            ledger=ledger, policy=policy, retry_pairs=retry_pairs
        )
        boundary_ok = True
    except Exception:
        source = {}
        protocol_prefix = {}
        final_boundary = {}
        missing = {"passed": False}
        boundary_ok = False
    finally:
        ledger.close()
    commitment = audit_final_commitment(root)
    parent = audit_protocol_commitment(root)
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_manifest_matches": value.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST),
        "parent_protocol_commitment_matches": value.get(
            "parent_protocol_correction_commitment_sha256"
        )
        == sha256_file(root / PARENT_COMMITMENT),
        "parent_protocol_commitment_passes": parent["passed"],
        "amendment_matches": value.get("amendment_id")
        == policy.get("amendment_id"),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "all_boundaries_exact": boundary_ok,
        "two_missing_rows_exact": missing["passed"]
        and len(missing.get("details", [])) == 2,
        "intent_to_evaluate_primary": value.get("primary_estimand")
        == "intent_to_evaluate",
        "complete_case_sensitivity_only": value.get(
            "completed_response_analysis_role"
        )
        == "sensitivity_only",
        "no_more_main_inference": value.get(
            "no_further_qwen_inference_for_main_block"
        )
        is True,
        "exhausted_requests_not_retried": value.get(
            "exhausted_requests_retried_after_boundary"
        )
        is False,
        "outcome_selection_absent": value.get("outcome_based_selection") is False,
        "all_committed_hashes_match": commitment["checks"][
            "all_committed_hashes_match"
        ],
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": commitment["file_checks"],
        "source_boundary": {
            key: item for key, item in source.items() if key != "pair_rows"
        },
        "protocol_prefix": protocol_prefix,
        "final_boundary": final_boundary,
        "missing": missing,
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO FINAL-MISSINGNESS AUDIT",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": str(exc),
                }
            )
        )
        return 2
    decision = (
        "FINAL MISSINGNESS POLICY FROZEN - GO TO OFFLINE CONFIRMATORY ANALYSIS"
        if report["passed"]
        else "NO-GO FINAL-MISSINGNESS AUDIT"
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
