#!/usr/bin/env python3
"""Freeze the Qwen-only pilot execution layer for SQJ v1.4."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_HAVE_REVIEWED_AND_COMMIT_THE_SQJ_V1_4_QWEN_PILOT"
OUTPUT = Path("protocol/execution_commitment_sqj_v1_4_qwen_pilot.json")
COMMITTED_FILES = [
    "configs/pilot_policy_sqj_v1_4_qwen.json",
    "tools/run_sqj_v14_qwen_pilot.py",
    "tools/sqj_v14_qwen_pilot_offline_probe.py",
    "tools/analyze_sqj_v14_qwen_pilot.py",
    "tools/create_sqj_v14_qwen_pilot_commitment.py",
    "tools/audit_sqj_v14_qwen_pilot_commitment.py",
    "scripts/32_verify_sqj_v14_qwen_pilot_offline.ps1",
    "scripts/33_commit_sqj_v14_qwen_pilot.ps1",
    "scripts/34_run_next_sqj_v14_qwen_pilot_chunk.ps1",
    "scripts/35_analyze_sqj_v14_qwen_pilot.ps1",
    "protocol/gates/phase29_sqj_v14_qwen_pilot_execution.md",
]


class PilotCommitmentError(RuntimeError):
    pass


def create(root: Path, confirmation: str) -> dict:
    if confirmation != CONFIRMATION:
        raise PilotCommitmentError("Exact Qwen pilot commitment confirmation is required")
    output = root / OUTPUT
    if output.exists():
        raise PilotCommitmentError("Qwen pilot commitment already exists; refusing overwrite")
    manifest_path = root / "protocol/frozen_manifest_sqj_v1_4.json"
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise PilotCommitmentError("Frozen parent audit failed")
    smoke_commitment_path = root / "protocol/execution_commitment_sqj_v1_4_smoke.json"
    smoke_commitment = json.loads(smoke_commitment_path.read_text(encoding="utf-8"))
    if smoke_commitment.get("formal_authorized") is not False:
        raise PilotCommitmentError("Smoke commitment state is invalid")
    billing_path = root / "runs/sqj_v14/billing/qwen_smoke_resource_pack_confirmation.json"
    billing = json.loads(billing_path.read_text(encoding="utf-8"))
    if not str(billing.get("candidate_decision", "")).startswith("RESOURCE PACK CONFIRMED"):
        raise PilotCommitmentError("Resource-pack billing gate has not passed")
    offline_path = root / "runs/sqj_v14_qwen_pilot_offline/offline_pilot_report.json"
    offline = json.loads(offline_path.read_text(encoding="utf-8"))
    if not str(offline.get("candidate_decision", "")).startswith("GO"):
        raise PilotCommitmentError("Passing offline pilot report is missing")
    if offline.get("model_api_calls") != 0 or offline.get("network_used") is not False:
        raise PilotCommitmentError("Offline pilot report is not zero-call")
    policy = json.loads(
        (root / "configs/pilot_policy_sqj_v1_4_qwen.json").read_text(encoding="utf-8")
    )
    commitment = {
        "schema_version": 1,
        "execution_commitment_id": "ambiguous-se-outcomes-v1.4-qwen-pilot-1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "frozen",
        "parent_protocol_id": "ambiguous-se-outcomes-v1.4",
        "parent_manifest_sha256": sha256_file(manifest_path),
        "parent_smoke_commitment_sha256": sha256_file(smoke_commitment_path),
        "billing_attestation_sha256": sha256_file(billing_path),
        "offline_pilot_report_sha256": sha256_file(offline_path),
        "qwen_pilot_authorized": True,
        "other_provider_pilots_authorized": False,
        "formal_authorized": False,
        "pilot_is_confirmatory_evidence": False,
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "scheduled_pairs": policy["scheduled_pairs"],
        "maximum_chunk_pairs": policy["maximum_chunk_pairs"],
        "pilot_http_attempt_cap": policy["pilot_http_attempt_cap"],
        "pilot_qwen_token_cap": policy[
            "pilot_aggregate_qwen_token_cap_including_smoke"
        ],
        "positive_effect_required": False,
        "human_confirmation": confirmation,
        "committed_files": {
            relative: sha256_file(root / relative) for relative in COMMITTED_FILES
        },
    }
    output.write_text(json.dumps(commitment, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return commitment


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        commitment = create(root, args.confirm)
    except (OSError, ValueError, PilotCommitmentError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    path = root / OUTPUT
    print(json.dumps({
        "candidate_decision": "QWEN PILOT COMMITTED - GO TO FIRST FROZEN PREFIX",
        "execution_commitment_id": commitment["execution_commitment_id"],
        "scheduled_pairs": commitment["scheduled_pairs"],
        "maximum_chunk_pairs": commitment["maximum_chunk_pairs"],
        "pilot_http_attempt_cap": commitment["pilot_http_attempt_cap"],
        "pilot_qwen_token_cap": commitment["pilot_qwen_token_cap"],
        "formal_authorized": False,
        "model_api_calls": 0,
        "commitment_sha256": sha256_file(path),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
