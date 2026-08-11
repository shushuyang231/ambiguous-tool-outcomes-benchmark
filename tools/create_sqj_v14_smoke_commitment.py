#!/usr/bin/env python3
"""Freeze the execution layer for the one Qwen authenticated smoke."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_HAVE_REVIEWED_AND_COMMIT_THE_SQJ_V1_4_QWEN_SMOKE"
OUTPUT = Path("protocol/execution_commitment_sqj_v1_4_smoke.json")
COMMITTED_FILES = [
    "configs/authenticated_smoke_policy_sqj_v1_4.json",
    "tools/authenticated_smoke_sqj_v14.py",
    "tools/audit_authenticated_smoke_sqj_v14.py",
    "tools/sqj_v14_smoke_offline_probe.py",
    "tools/create_sqj_v14_smoke_commitment.py",
    "tools/audit_sqj_v14_smoke_commitment.py",
    "scripts/28_verify_sqj_v14_smoke_offline.ps1",
    "scripts/29_commit_sqj_v14_smoke.ps1",
    "scripts/30_run_sqj_v14_qwen_smoke.ps1",
    "tools/record_qwen_resource_pack_confirmation.py",
    "scripts/31_record_qwen_resource_pack_confirmation.ps1",
    "protocol/gates/phase28_sqj_v14_authenticated_smoke.md",
]


class SmokeCommitmentError(RuntimeError):
    pass


def create(root: Path, confirmation: str) -> dict:
    if confirmation != CONFIRMATION:
        raise SmokeCommitmentError("Exact smoke commitment confirmation was not supplied")
    output = root / OUTPUT
    if output.exists():
        raise SmokeCommitmentError("Smoke commitment already exists; refusing overwrite")
    manifest_path = root / "protocol/frozen_manifest_sqj_v1_4.json"
    freeze = audit_freeze(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise SmokeCommitmentError("Parent v1.4 freeze audit failed")
    offline_path = root / "runs/sqj_v14_smoke_offline/offline_smoke_report.json"
    offline = json.loads(offline_path.read_text(encoding="utf-8"))
    if not str(offline.get("candidate_decision", "")).startswith("GO"):
        raise SmokeCommitmentError("Passing zero-call smoke integration report is missing")
    if offline.get("model_api_calls") != 0 or offline.get("network_used") is not False:
        raise SmokeCommitmentError("Pre-commit smoke report was not offline")
    policy = json.loads(
        (root / "configs/authenticated_smoke_policy_sqj_v1_4.json").read_text(
            encoding="utf-8"
        )
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if policy["manifest_sha256"] != sha256_file(manifest_path):
        raise SmokeCommitmentError("Smoke policy is not bound to the parent manifest")
    commitment = {
        "schema_version": 1,
        "execution_commitment_id": "ambiguous-se-outcomes-v1.4-qwen-smoke-1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "frozen",
        "parent_protocol_id": manifest["protocol_id"],
        "parent_manifest_sha256": sha256_file(manifest_path),
        "authenticated_smoke_authorized": True,
        "pilot_authorized": False,
        "formal_authorized": False,
        "confirmatory_evidence": False,
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "template_id": policy["template_id"],
        "condition_id": policy["condition_id"],
        "maximum_http_attempts": policy["maximum_http_attempts"],
        "smoke_total_token_cap": policy["smoke_total_token_cap"],
        "manual_resource_pack_confirmation_required": True,
        "offline_report_sha256": sha256_file(offline_path),
        "human_confirmation": confirmation,
        "committed_files": {
            relative: sha256_file(root / relative) for relative in COMMITTED_FILES
        },
    }
    output.write_text(
        json.dumps(commitment, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return commitment


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        commitment = create(root, args.confirm)
    except (OSError, ValueError, SmokeCommitmentError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    path = root / OUTPUT
    print(json.dumps({
        "candidate_decision": "SMOKE COMMITTED - AUTHENTICATED QWEN SMOKE ONLY",
        "execution_commitment_id": commitment["execution_commitment_id"],
        "requested_model": commitment["requested_model"],
        "maximum_http_attempts": commitment["maximum_http_attempts"],
        "smoke_total_token_cap": commitment["smoke_total_token_cap"],
        "pilot_authorized": False,
        "formal_authorized": False,
        "model_api_calls": 0,
        "commitment_sha256": sha256_file(path),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
