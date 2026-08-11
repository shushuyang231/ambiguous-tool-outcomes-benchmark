#!/usr/bin/env python3
"""Freeze the direct-Qwen formal amendment and execution layer."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_HAVE_REVIEWED_AND_COMMIT_THE_DIRECT_SQJ_V1_4_QWEN_FORMAL_RUN"
OUTPUT = Path("protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json")
COMMITTED_FILES = [
    "protocol/gates/phase30_direct_qwen_formal_amendment.md",
    "configs/direct_qwen_formal_policy_sqj_v1_4.json",
    "tools/run_sqj_v14_qwen_formal.py",
    "tools/analyze_sqj_v14_qwen_formal.py",
    "tools/sqj_v14_direct_formal_offline_probe.py",
    "tools/create_sqj_v14_direct_formal_commitment.py",
    "tools/audit_sqj_v14_direct_formal_commitment.py",
    "scripts/40_verify_sqj_v14_direct_formal_offline.ps1",
    "scripts/41_commit_sqj_v14_direct_formal.ps1",
    "scripts/42_run_next_sqj_v14_direct_formal_chunk.ps1",
    "scripts/43_analyze_sqj_v14_direct_formal.ps1",
]


class DirectFormalCommitmentError(RuntimeError):
    pass


def create(root: Path, confirmation: str) -> dict:
    if confirmation != CONFIRMATION:
        raise DirectFormalCommitmentError("Exact direct-formal confirmation is required")
    output = root / OUTPUT
    if output.exists():
        raise DirectFormalCommitmentError("Direct-formal commitment already exists; refusing overwrite")
    manifest_path = root / "protocol/frozen_manifest_sqj_v1_4.json"
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise DirectFormalCommitmentError("Frozen parent audit failed")
    smoke_commitment = root / "protocol/execution_commitment_sqj_v1_4_smoke.json"
    if json.loads(smoke_commitment.read_text(encoding="utf-8")).get("formal_authorized") is not False:
        raise DirectFormalCommitmentError("Smoke commitment state invalid")
    billing = root / "runs/sqj_v14/billing/qwen_smoke_resource_pack_confirmation.json"
    if not str(json.loads(billing.read_text(encoding="utf-8")).get("candidate_decision", "")).startswith("RESOURCE PACK CONFIRMED"):
        raise DirectFormalCommitmentError("Resource-pack billing gate missing")
    offline = root / "runs/sqj_v14_direct_formal_offline/offline_direct_formal_report.json"
    if not str(json.loads(offline.read_text(encoding="utf-8")).get("candidate_decision", "")).startswith("GO"):
        raise DirectFormalCommitmentError("Passing direct-formal offline report missing")
    policy = json.loads((root / "configs/direct_qwen_formal_policy_sqj_v1_4.json").read_text(encoding="utf-8"))
    commitment = {
        "schema_version": 1,
        "execution_commitment_id": "ambiguous-se-outcomes-v1.4-direct-qwen-formal-1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "frozen",
        "parent_protocol_id": "ambiguous-se-outcomes-v1.4",
        "parent_manifest_sha256": sha256_file(manifest_path),
        "parent_smoke_commitment_sha256": sha256_file(smoke_commitment),
        "billing_attestation_sha256": sha256_file(billing),
        "offline_report_sha256": sha256_file(offline),
        "amendment_id": policy["amendment_id"],
        "direct_qwen_formal_authorized": True,
        "pilot_prerequisite_removed": True,
        "other_provider_formal_authorized": False,
        "formal_pairs": policy["formal_pairs"],
        "formal_episodes": policy["formal_episodes"],
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "maximum_chunk_pairs": policy["maximum_chunk_pairs"],
        "formal_http_attempt_cap": policy["formal_http_attempt_cap"],
        "formal_qwen_token_cap": policy["formal_qwen_token_cap_including_smoke"],
        "positive_effect_required": False,
        "human_confirmation": confirmation,
        "committed_files": {relative: sha256_file(root / relative) for relative in COMMITTED_FILES},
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
    except (OSError, ValueError, DirectFormalCommitmentError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    print(json.dumps({
        "candidate_decision": "DIRECT QWEN FORMAL COMMITTED - GO TO FIRST FORMAL PREFIX",
        "execution_commitment_id": commitment["execution_commitment_id"],
        "amendment_id": commitment["amendment_id"],
        "formal_pairs": commitment["formal_pairs"],
        "formal_http_attempt_cap": commitment["formal_http_attempt_cap"],
        "formal_qwen_token_cap": commitment["formal_qwen_token_cap"],
        "other_provider_formal_authorized": False,
        "model_api_calls": 0,
        "commitment_sha256": sha256_file(root / OUTPUT),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
