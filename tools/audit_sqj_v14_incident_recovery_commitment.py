#!/usr/bin/env python3
"""Audit the immutable Qwen transport-incident recovery commitment."""

from __future__ import annotations

import json
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


ROOT = Path(__file__).resolve().parents[1]
COMMITMENT = ROOT / "protocol/execution_commitment_sqj_v1_4_incident_recovery.json"
DIRECT = ROOT / "protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json"


def audit(root: Path = ROOT) -> dict:
    value = json.loads((root / COMMITMENT.relative_to(ROOT)).read_text(encoding="utf-8"))
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file() and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_direct_commitment_matches": value.get("parent_direct_formal_commitment_sha256") == sha256_file(root / DIRECT.relative_to(ROOT)),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "counts_exact": value.get("scheduled_pairs") == 756 and value.get("maximum_chunk_pairs") == 9,
        "ambiguous_never_retried": value.get("ambiguous_requests_are_never_retried") is True,
        "no_outcome_selection": value.get("outcome_based_selection") is False,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"candidate_decision": "NO-GO INCIDENT COMMITMENT AUDIT", "error": str(exc)}))
        return 2
    print(json.dumps({
        "candidate_decision": "INCIDENT COMMITMENT VERIFIED - GO TO NEXT PREFIX" if report["passed"] else "NO-GO INCIDENT COMMITMENT AUDIT",
        "model_api_calls": 0,
        "checks": report["checks"],
        "commitment_sha256": sha256_file(COMMITMENT),
    }, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
