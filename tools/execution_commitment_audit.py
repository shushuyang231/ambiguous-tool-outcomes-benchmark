#!/usr/bin/env python3
"""Verify the post-protocol schedules, live runners, and analysis commitment."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools.protocol_freeze_audit import audit_manifest, sha256_file


class ExecutionCommitmentError(RuntimeError):
    pass


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ExecutionCommitmentError(f"Expected object in {path}")
    return value


def audit_execution_commitment(root: Path, path: Path) -> dict[str, Any]:
    commitment = load_json(path)
    if commitment.get("schema_version") != 1:
        raise ExecutionCommitmentError("Unsupported execution commitment schema")
    manifest_path = root / "protocol/frozen_manifest.json"
    freeze = audit_manifest(root, manifest_path)
    frozen_files = commitment.get("committed_files")
    if not isinstance(frozen_files, dict) or not frozen_files:
        raise ExecutionCommitmentError("committed_files must be a non-empty mapping")
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in frozen_files.items()
    }
    schedule_report = load_json(
        root / "protocol/execution_schedules_v3/schedule_report.json"
    )
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "parent_protocol_frozen": freeze["candidate_decision"].startswith("FROZEN"),
        "parent_manifest_hash_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(manifest_path),
        "formal_api_still_prohibited": commitment.get("formal_api_authorized") is False,
        "all_committed_file_hashes_match": all(file_checks.values()),
        "pilot_schedule_hash_matches": commitment.get("pilot_schedule_sha256")
        == schedule_report.get("pilot_schedule_sha256"),
        "formal_schedule_hash_matches": commitment.get("formal_schedule_sha256")
        == schedule_report.get("formal_schedule_sha256"),
        "schedule_counts_exact": schedule_report.get("pilot_pairs") == 180
        and schedule_report.get("formal_pairs") == 1530,
        "prompt_hash_scope_exact_text": commitment.get("prompt_hash_scope")
        == "exact stripped UTF-8 system-message text",
        "smoke_and_pilot_caps_exact": commitment.get("authenticated_smoke_http_attempt_cap_per_provider")
        == 18
        and commitment.get("pilot_http_attempt_cap") == 900,
    }
    passed = all(checks.values())
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "EXECUTION COMMITMENT VERIFIED - GO TO AUTHENTICATED SMOKE"
            if passed
            else "NO-GO: EXECUTION COMMITMENT FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "execution_commitment_id": commitment.get("execution_commitment_id"),
        "execution_commitment_sha256": sha256_file(path),
        "checks": checks,
        "file_hash_matches": file_checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--commitment",
        type=Path,
        default=Path("protocol/execution_commitment.json"),
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/execution_commitment_audit")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit_execution_commitment(root, root / args.commitment)
    except (OSError, ValueError, ExecutionCommitmentError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    output_dir = root / args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "execution_commitment_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "execution_commitment_id": report["execution_commitment_id"],
                "execution_commitment_sha256": report["execution_commitment_sha256"],
                "formal_model_api_calls": 0,
                "report": str(report_path.resolve()),
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("EXECUTION") else 3


if __name__ == "__main__":
    sys.exit(main())
