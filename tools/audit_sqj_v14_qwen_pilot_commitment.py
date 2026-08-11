#!/usr/bin/env python3
"""Offline audit of the immutable Qwen pilot execution commitment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


def audit(root: Path) -> dict:
    path = root / "protocol/execution_commitment_sqj_v1_4_qwen_pilot.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_manifest_matches": value.get("parent_manifest_sha256")
        == sha256_file(root / "protocol/frozen_manifest_sqj_v1_4.json"),
        "parent_smoke_commitment_matches": value.get("parent_smoke_commitment_sha256")
        == sha256_file(root / "protocol/execution_commitment_sqj_v1_4_smoke.json"),
        "billing_attestation_matches": value.get("billing_attestation_sha256")
        == sha256_file(root / "runs/sqj_v14/billing/qwen_smoke_resource_pack_confirmation.json"),
        "offline_report_matches": value.get("offline_pilot_report_sha256")
        == sha256_file(root / "runs/sqj_v14_qwen_pilot_offline/offline_pilot_report.json"),
        "authorization_scope_exact": value.get("qwen_pilot_authorized") is True
        and value.get("other_provider_pilots_authorized") is False
        and value.get("formal_authorized") is False,
        "caps_exact": value.get("scheduled_pairs") == 63
        and value.get("maximum_chunk_pairs") == 9
        and value.get("pilot_http_attempt_cap") == 220
        and value.get("pilot_qwen_token_cap") == 600000,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {
        "candidate_decision": "EXECUTION COMMITMENT VERIFIED - GO TO NEXT QWEN PILOT PREFIX"
        if all(checks.values())
        else "NO-GO: QWEN PILOT COMMITMENT FAILED",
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
        print(json.dumps({"probe_complete": False, "error": str(exc), "model_api_calls": 0}))
        return 2
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "commitment_sha256": report["commitment_sha256"],
        "model_api_calls": 0,
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("EXECUTION") else 3


if __name__ == "__main__":
    raise SystemExit(main())
