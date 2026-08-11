#!/usr/bin/env python3
"""Freeze the narrow post-transmission-ambiguity recovery amendment."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_HAVE_REVIEWED_AND_COMMIT_QWEN_TRANSPORT_INCIDENT_RECOVERY"
OUTPUT = Path("protocol/execution_commitment_sqj_v1_4_incident_recovery.json")
DIRECT = Path("protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json")
POLICY = Path("configs/qwen_formal_incident_recovery_policy_v1_4.json")
FILES = [
    "protocol/gates/phase31_qwen_transport_incident_amendment.md",
    "configs/qwen_formal_incident_recovery_policy_v1_4.json",
    "tools/analyze_sqj_v14_qwen_formal_incident.py",
    "tools/create_sqj_v14_incident_recovery_commitment.py",
    "tools/audit_sqj_v14_incident_recovery_commitment.py",
    "scripts/44_continue_sqj_v14_after_qwen_ambiguity.ps1",
]


class IncidentRecoveryCommitmentError(RuntimeError):
    pass


def create(root: Path, confirmation: str) -> dict:
    if confirmation != CONFIRMATION:
        raise IncidentRecoveryCommitmentError("Exact incident-recovery confirmation is required")
    output = root / OUTPUT
    if output.exists():
        raise IncidentRecoveryCommitmentError("Incident commitment already exists; refusing overwrite")
    direct = json.loads((root / DIRECT).read_text(encoding="utf-8"))
    policy = json.loads((root / POLICY).read_text(encoding="utf-8"))
    if direct.get("status") != "frozen" or direct.get("requested_model") != "qwen-plus":
        raise IncidentRecoveryCommitmentError("Parent direct-formal commitment is invalid")
    if policy.get("parent_direct_formal_commitment") != "protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json":
        raise IncidentRecoveryCommitmentError("Incident policy is not bound to direct commitment")
    if policy.get("scheduled_pairs") != 756 or policy.get("maximum_chunk_pairs") != 9:
        raise IncidentRecoveryCommitmentError("Incident policy counts are invalid")
    commitment = {
        "schema_version": 1,
        "execution_commitment_id": "ambiguous-se-outcomes-v1.4-qwen-transport-incident-1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "frozen",
        "parent_direct_formal_commitment_sha256": sha256_file(root / DIRECT),
        "incident_amendment_id": policy["incident_amendment_id"],
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "scheduled_pairs": policy["scheduled_pairs"],
        "maximum_chunk_pairs": policy["maximum_chunk_pairs"],
        "maximum_infrastructure_missing_pairs": policy["maximum_infrastructure_missing_pairs"],
        "ambiguous_requests_are_never_retried": True,
        "outcome_based_selection": False,
        "complete_block_required_for_confirmatory_estimate": True,
        "human_confirmation": confirmation,
        "committed_files": {relative: sha256_file(root / relative) for relative in FILES},
    }
    output.write_text(json.dumps(commitment, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return commitment


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        commitment = create(root, args.confirm)
    except (OSError, ValueError, IncidentRecoveryCommitmentError) as exc:
        print(json.dumps({"model_api_calls": 0, "probe_complete": False, "error": str(exc)}))
        return 2
    print(json.dumps({
        "candidate_decision": "INCIDENT RECOVERY COMMITTED - GO TO NEXT DIRECT FORMAL PREFIX",
        "execution_commitment_id": commitment["execution_commitment_id"],
        "incident_amendment_id": commitment["incident_amendment_id"],
        "model_api_calls": 0,
        "commitment_sha256": sha256_file(root / OUTPUT),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
