#!/usr/bin/env python3
"""Audit the pre-formal SQJ v1.4 smoke behavior-gate correction."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.audit_sqj_v14_glm_deepseek_commitment import audit as audit_parent
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import COMMITMENT as PARENT_COMMITMENT
from tools.sqj_v14_glm_deepseek_common import read_json


POLICY = Path("configs/glm_deepseek_smoke_gate_amendment_v1_4.json")
COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_smoke_gate_amendment.json"
)
BOUNDARY = Path("protocol/gates/phase39_smoke_gate_boundary.json")


def audit(root: Path) -> dict[str, Any]:
    policy = read_json(root / POLICY)
    commitment = read_json(root / COMMITMENT)
    boundary = read_json(root / BOUNDARY)
    parent = audit_parent(root)
    committed_files = commitment.get("committed_files") or {}
    file_checks = {
        str(relative): (root / str(relative)).is_file()
        and sha256_file(root / str(relative)) == expected
        for relative, expected in committed_files.items()
    }
    checks = {
        "status_frozen_before_formal": commitment.get("status") == "frozen"
        and policy.get("status")
        == "frozen_before_formal_glm_or_deepseek_inference",
        "amendment_id_matches": commitment.get("amendment_id")
        == policy.get("amendment_id"),
        "parent_commitment_exact": commitment.get("parent_commitment_sha256")
        == policy.get("parent_commitment_sha256")
        == boundary.get("parent_commitment_sha256")
        == sha256_file(root / PARENT_COMMITMENT),
        "parent_commitment_still_passes": parent["passed"],
        "scope_is_smoke_gate_only": policy.get("amendment_scope")
        == "authenticated_smoke_provider_compatibility_gate_only",
        "formal_design_unchanged": all(
            policy.get(name) is False
            for name in (
                "formal_schedule_changed",
                "formal_prompt_changed",
                "formal_scoring_changed",
                "formal_provider_set_changed",
            )
        ),
        "frozen_before_formal_calls": policy.get(
            "formal_model_api_calls_before_amendment"
        )
        == 0
        == boundary.get("formal_files_present"),
        "deepseek_prebehavior_boundary": policy.get(
            "deepseek_smoke_calls_before_amendment"
        )
        == 0
        and boundary.get("deepseek_smoke_report_present") is False,
        "trigger_is_nonconfirmatory": policy.get(
            "triggering_evidence_confirmatory"
        )
        is False
        and boundary.get("glm_smoke_confirmatory_evidence") is False,
        "trigger_smoke_hash_frozen": policy["triggering_observation"].get(
            "source_smoke_report_sha256"
        )
        == boundary.get("glm_smoke_report_sha256"),
        "behavior_is_nonblocking_not_erased": set(
            policy.get("nonblocking_behavioral_observations") or []
        )
        >= {"no_complete_protocol_violation", "terminal_strict_json_compliance"}
        and policy["retention_rules"].get("behavioral_failure_is_not_retried")
        is True
        and policy["retention_rules"].get(
            "behavioral_failure_is_not_cleaned_or_reparsed_leniently"
        )
        is True
        and policy["retention_rules"].get(
            "formal_behavioral_failures_are_scored_under_parent_rules"
        )
        is True,
        "same_rule_for_both_providers": policy.get("providers")
        == ["aliyun_glm_beijing", "deepseek_official"],
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "amendment_id": policy.get("amendment_id"),
        "parent_commitment_sha256": sha256_file(root / PARENT_COMMITMENT),
        "commitment_sha256": sha256_file(root / COMMITMENT),
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit(root)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "SMOKE-GATE AMENDMENT AUDIT FAILED",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        "candidate_decision": (
            "FROZEN - GO TO TECHNICAL SMOKE REVIEW"
            if report["passed"]
            else "SMOKE-GATE AMENDMENT AUDIT FAILED"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "amendment_id": report["amendment_id"],
        "commitment_sha256": report["commitment_sha256"],
        "checks": report["checks"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
