#!/usr/bin/env python3
"""Audit the immutable SQJ v1.4 manifest without network or credentials."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


def audit(root: Path, manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    frozen = manifest.get("frozen_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in frozen.items()
    }
    schedule_report = json.loads(
        (root / "protocol/execution_schedules_sqj_v1_4/schedule_report.json").read_text(
            encoding="utf-8"
        )
    )
    checks = {
        "status_frozen": manifest.get("status") == "frozen",
        "inference_still_prohibited": manifest.get("formal_api_authorized") is False
        and manifest.get("pilot_api_authorized") is False,
        "all_frozen_hashes_match": bool(file_checks) and all(file_checks.values()),
        "protocol_id_exact": manifest.get("protocol_id") == "ambiguous-se-outcomes-v1.4",
        "qwen_model_exact": manifest.get("requested_models", [None])[0] == "qwen-plus",
        "counts_exact": manifest.get("sample_plan", {}).get("pilot_pairs") == 99
        and manifest.get("sample_plan", {}).get("formal_pairs") == 864
        and manifest.get("sample_plan", {}).get("formal_episodes") == 1728,
        "schedule_hashes_match": manifest.get("pilot_schedule_sha256")
        == schedule_report.get("pilot_schedule_sha256")
        and manifest.get("formal_schedule_sha256")
        == schedule_report.get("formal_schedule_sha256"),
        "prism_exploratory_only": all(
            tier == "exploratory_unverified_gateway"
            for provider, tier in manifest.get("evidence_tiers", {}).items()
            if provider.startswith("prism_")
        ),
    }
    return {
        "probe_complete": True,
        "candidate_decision": (
            "FROZEN - GO TO AUTHENTICATED SMOKE IMPLEMENTATION"
            if all(checks.values())
            else "NO-GO: SQJ V1.4 FREEZE AUDIT FAILED"
        ),
        "model_api_calls": 0,
        "network_used": False,
        "manifest_sha256": sha256_file(manifest_path),
        "checks": checks,
        "file_hash_matches": file_checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path, default=Path("protocol/frozen_manifest_sqj_v1_4.json")
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/sqj_v14_freeze_audit")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit(root, root / args.manifest)
    except (OSError, ValueError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    output = root / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    path = output / "freeze_report.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "manifest_sha256": report["manifest_sha256"],
        "model_api_calls": 0,
        "report": str(path.resolve()),
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("FROZEN") else 3


if __name__ == "__main__":
    raise SystemExit(main())
