#!/usr/bin/env python3
"""Offline audit of the SQJ v1.4 Qwen smoke execution commitment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


def audit(root: Path) -> dict:
    path = root / "protocol/execution_commitment_sqj_v1_4_smoke.json"
    commitment = json.loads(path.read_text(encoding="utf-8"))
    manifest = root / "protocol/frozen_manifest_sqj_v1_4.json"
    files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    offline = root / "runs/sqj_v14_smoke_offline/offline_smoke_report.json"
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(manifest),
        "only_smoke_authorized": commitment.get("authenticated_smoke_authorized") is True
        and commitment.get("pilot_authorized") is False
        and commitment.get("formal_authorized") is False,
        "qwen_alias_exact": commitment.get("requested_model") == "qwen-plus",
        "caps_exact": commitment.get("maximum_http_attempts") == 8
        and commitment.get("smoke_total_token_cap") == 40000,
        "manual_billing_gate_present": commitment.get(
            "manual_resource_pack_confirmation_required"
        ) is True,
        "offline_report_hash_matches": offline.is_file()
        and commitment.get("offline_report_sha256") == sha256_file(offline),
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {
        "candidate_decision": "EXECUTION COMMITMENT VERIFIED - GO TO QWEN SMOKE"
        if all(checks.values())
        else "NO-GO: SMOKE EXECUTION COMMITMENT FAILED",
        "probe_complete": True,
        "model_api_calls": 0,
        "network_used": False,
        "commitment_sha256": sha256_file(path),
        "checks": checks,
        "file_hash_matches": file_checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        report = audit(args.root.resolve())
    except (OSError, ValueError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "commitment_sha256": report["commitment_sha256"],
        "model_api_calls": 0,
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("EXECUTION") else 3


if __name__ == "__main__":
    raise SystemExit(main())
