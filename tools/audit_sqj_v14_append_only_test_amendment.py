#!/usr/bin/env python3
"""Audit the append-only test expectation amendment without network use."""

from __future__ import annotations

import json
from pathlib import Path

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from tools.analyze_sqj_v14_qwen_final_missingness import (
    DATABASE,
    POLICY as FINAL_POLICY,
    audit_final_commitment,
    final_retry_boundary_snapshot,
    verify_final_retry_boundary,
)
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import _json


ROOT = Path(__file__).resolve().parents[1]
COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_append_only_test_amendment.json"
)
PHASE33_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_protocol_correction.json"
)
PHASE34_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_final_missingness.json"
)
SUPERSEDED_TEST = "tests/test_sqj_v14_protocol_correction.py"
ORIGINAL_TEST_SHA256 = "126181ef942f648a0456538d6f0ebb3b08c8a89eb74569754a8f4baf267b9065"


def audit(root: Path = ROOT) -> dict:
    value = _json(root / COMMITMENT)
    phase33 = _json(root / PHASE33_COMMITMENT)
    phase33_file_checks = {
        relative: (
            expected == ORIGINAL_TEST_SHA256
            if relative == SUPERSEDED_TEST
            else (root / relative).is_file()
            and sha256_file(root / relative) == expected
        )
        for relative, expected in phase33["committed_files"].items()
    }
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    final_commitment = audit_final_commitment(root)
    final_policy = _json(root / FINAL_POLICY)
    ledger = InferenceRetryLedgerV14(root / DATABASE)
    try:
        boundary = final_retry_boundary_snapshot(ledger, final_policy)
        verify_final_retry_boundary(boundary, final_policy)
        boundary_exact = True
    except Exception:
        boundary = {}
        boundary_exact = False
    finally:
        ledger.close()
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "amendment_id_exact": value.get("amendment_id")
        == "ambiguous-se-outcomes-v1.4-append-only-test-5",
        "phase33_commitment_hash_exact": value.get(
            "phase33_commitment_sha256"
        )
        == sha256_file(root / PHASE33_COMMITMENT),
        "phase34_commitment_hash_exact": value.get(
            "phase34_commitment_sha256"
        )
        == sha256_file(root / PHASE34_COMMITMENT),
        "original_test_hash_preserved_in_phase33": phase33["committed_files"].get(
            SUPERSEDED_TEST
        )
        == ORIGINAL_TEST_SHA256,
        "all_other_phase33_files_unchanged": all(phase33_file_checks.values()),
        "phase34_commitment_passes": final_commitment["passed"],
        "final_data_boundary_exact": boundary_exact,
        "test_only_change": value.get("change_scope") == "test_expectation_only",
        "no_data_or_analysis_change": value.get("data_or_analysis_changed") is False,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "phase33_file_checks": phase33_file_checks,
        "final_boundary": boundary,
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO APPEND-ONLY TEST AMENDMENT",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": str(exc),
                }
            )
        )
        return 2
    decision = (
        "APPEND-ONLY TEST AMENDMENT VERIFIED - GO TO FINAL OFFLINE ANALYSIS"
        if report["passed"]
        else "NO-GO APPEND-ONLY TEST AMENDMENT"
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
