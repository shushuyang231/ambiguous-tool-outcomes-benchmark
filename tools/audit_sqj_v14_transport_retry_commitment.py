#!/usr/bin/env python3
"""Audit the Qwen inference-transport retry commitment without network use."""

from __future__ import annotations

import json
from pathlib import Path

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    source_boundary_snapshot,
    verify_source_boundary,
)


ROOT = Path(__file__).resolve().parents[1]
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_transport_retry.json")
POLICY = Path("configs/qwen_formal_transport_retry_policy_v1_4.json")
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
DIRECT = Path("protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json")
INCIDENT = Path("protocol/execution_commitment_sqj_v1_4_incident_recovery.json")
DATABASE = Path("runs/sqj_v14/live/live.sqlite3")


def audit(root: Path = ROOT, database_path: Path | None = None) -> dict:
    value = json.loads((root / COMMITMENT).read_text(encoding="utf-8"))
    policy = json.loads((root / POLICY).read_text(encoding="utf-8"))
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    ledger = InferenceRetryLedgerV14(database_path or (root / DATABASE))
    try:
        boundary = source_boundary_snapshot(ledger, str(policy["source_run_id"]))
        verify_source_boundary(boundary, policy)
        boundary_exact = True
    except Exception:
        boundary_exact = False
        boundary = {}
    finally:
        ledger.close()
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_manifest_matches": value.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST),
        "parent_direct_commitment_matches": value.get(
            "parent_direct_formal_commitment_sha256"
        )
        == sha256_file(root / DIRECT),
        "superseded_incident_commitment_matches": value.get(
            "superseded_incident_commitment_sha256"
        )
        == sha256_file(root / INCIDENT),
        "amendment_matches": value.get("amendment_id")
        == policy.get("amendment_id"),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "bounded_retry_exact": value.get("maximum_attempts_per_inference") == 3,
        "large_batch_authorized": value.get("maximum_batch_pairs") == 756,
        "carry_forward_exact": value.get("completed_pairs_carried_forward") == 26,
        "outcome_based_selection_absent": value.get("outcome_based_selection") is False,
        "source_boundary_exact": boundary_exact,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "source_boundary": {
            key: value
            for key, value in boundary.items()
            if key != "pair_rows"
        },
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO TRANSPORT-RETRY COMMITMENT AUDIT",
                    "model_api_calls": 0,
                    "error": str(exc),
                }
            )
        )
        return 2
    decision = (
        "TRANSPORT-RETRY COMMITMENT VERIFIED - GO TO RESUMABLE FORMAL RUN"
        if report["passed"]
        else "NO-GO TRANSPORT-RETRY COMMITMENT AUDIT"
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
