#!/usr/bin/env python3
"""Audit the frozen post-acquisition replication validation scope."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.audit_sqj_v14_glm_deepseek_commitment import audit as audit_replication
from tools.audit_sqj_v14_smoke_gate_amendment import audit as audit_smoke_gate
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import read_json


POLICY = Path("configs/replication_posthoc_validation_policy_v1_4.json")
COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_replication_posthoc_validation.json"
)
LEDGER = Path("runs/sqj_v14/glm_deepseek_replication/live/live.sqlite3")
ANALYSIS = Path(
    "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json"
)
GLM_PROGRESS = Path(
    "runs/sqj_v14/glm_deepseek_replication/formal/aliyun_glm_beijing/progress.json"
)
DEEPSEEK_PROGRESS = Path(
    "runs/sqj_v14/glm_deepseek_replication/formal/deepseek_official/progress.json"
)
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
PARENT_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_glm_deepseek_replication.json"
)
SMOKE_GATE_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_smoke_gate_amendment.json"
)


def audit(root: Path) -> dict[str, Any]:
    policy = read_json(root / POLICY)
    commitment = read_json(root / COMMITMENT)
    replication = audit_replication(root)
    smoke_gate = audit_smoke_gate(root)
    files = commitment.get("committed_files") or {}
    file_checks = {
        str(relative): (root / str(relative)).is_file()
        and sha256_file(root / str(relative)) == expected
        for relative, expected in files.items()
    }
    inputs = policy.get("inputs") or {}
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "validation_id_matches": commitment.get("validation_id")
        == policy.get("validation_id"),
        "role_is_posthoc": commitment.get("analysis_role")
        == policy.get("analysis_role")
        == "post_acquisition_data_quality_and_exploratory_sensitivity",
        "aggregate_results_disclosed_as_observed": commitment.get(
            "aggregate_results_were_observed_before_freeze"
        )
        is True
        and bool(policy.get("aggregate_results_observed_before_this_freeze")),
        "confirmatory_primary_immutable": commitment.get(
            "confirmatory_primary_is_immutable"
        )
        is True
        and policy.get("confirmatory_primary_is_immutable") is True,
        "no_more_api_or_network": commitment.get(
            "additional_model_api_calls_permitted"
        )
        is False
        and commitment.get("network_requests_permitted") is False
        and policy.get("additional_model_api_calls_permitted") is False
        and policy.get("network_requests_permitted") is False,
        "ledger_boundary_exact": commitment.get("replication_ledger_sha256")
        == inputs.get("replication_ledger_sha256")
        == sha256_file(root / LEDGER),
        "analysis_boundary_exact": commitment.get("replication_analysis_sha256")
        == inputs.get("replication_analysis_sha256")
        == sha256_file(root / ANALYSIS),
        "progress_boundaries_exact": commitment.get("glm_progress_sha256")
        == inputs.get("glm_progress_sha256")
        == sha256_file(root / GLM_PROGRESS)
        and commitment.get("deepseek_progress_sha256")
        == inputs.get("deepseek_progress_sha256")
        == sha256_file(root / DEEPSEEK_PROGRESS),
        "schedule_boundary_exact": commitment.get("parent_schedule_sha256")
        == inputs.get("parent_schedule_sha256")
        == sha256_file(root / SCHEDULE),
        "parent_commitments_exact": commitment.get(
            "parent_replication_commitment_sha256"
        )
        == inputs.get("parent_replication_commitment_sha256")
        == sha256_file(root / PARENT_COMMITMENT)
        and commitment.get("smoke_gate_commitment_sha256")
        == inputs.get("smoke_gate_commitment_sha256")
        == sha256_file(root / SMOKE_GATE_COMMITMENT),
        "parent_audits_pass": replication["passed"] and smoke_gate["passed"],
        "planned_output_count_exact": len(policy.get("planned_checks") or [])
        == commitment.get("planned_checks_count")
        == 17,
        "all_outputs_and_negative_results_required": policy.get(
            "all_planned_outputs_must_be_reported"
        )
        is True
        and policy.get("negative_or_contradictory_sensitivity_results_must_be_retained")
        is True,
        "claim_restrictions_intact": policy.get("subgroup_p_values_permitted")
        is False
        and policy.get("provider_ranking_permitted") is False
        and policy.get("internal_mechanism_claims_permitted") is False
        and policy.get("independent_provider_generalization_claim_permitted")
        is False,
        "committed_files_match": bool(file_checks) and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "validation_id": policy.get("validation_id"),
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
                    "candidate_decision": "POSTHOC VALIDATION AUDIT FAILED",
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
            "FROZEN - GO TO OFFLINE REPLICATION VALIDATION"
            if report["passed"]
            else "POSTHOC VALIDATION AUDIT FAILED"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "validation_id": report["validation_id"],
        "commitment_sha256": report["commitment_sha256"],
        "checks": report["checks"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
