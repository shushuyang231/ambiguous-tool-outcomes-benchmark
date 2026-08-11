#!/usr/bin/env python3
"""Audit the frozen SQJ v1.4 Kimi-to-GLM substitution commitment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ambiguous_agents.glm_deepseek_replication_v14 import (
    derive_amended_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import (
    COMMITMENT,
    MANIFEST,
    PARENT_SCHEDULE,
    POLICY,
    PROVIDERS,
    SUPERSEDED_COMMITMENT,
    read_json,
)


ERROR_COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_error_analysis.json")
V7_RUN_ROOT = Path("runs/sqj_v14/official_replication")


def audit(root: Path) -> dict[str, Any]:
    commitment = read_json(root / COMMITMENT)
    policy = read_json(root / POLICY)
    derived = derive_amended_schedule(load_parent_schedule(root / PARENT_SCHEDULE))
    files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    v7_artifacts = [
        V7_RUN_ROOT / "live/live.sqlite3",
        V7_RUN_ROOT / "authenticated_smoke/moonshot_kimi_official/smoke_report.json",
        V7_RUN_ROOT / "authenticated_smoke/deepseek_official/smoke_report.json",
        V7_RUN_ROOT / "formal/moonshot_kimi_official/progress.json",
        V7_RUN_ROOT / "formal/deepseek_official/progress.json",
    ]
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "execution_id_matches": commitment.get("execution_id")
        == policy.get("execution_id"),
        "supersedes_exact_v7_commitment": commitment.get(
            "superseded_commitment_sha256"
        )
        == sha256_file(root / SUPERSEDED_COMMITMENT)
        == policy.get("superseded_commitment_sha256"),
        "v7_outcome_boundary_is_empty": not any(
            (root / relative).exists() for relative in v7_artifacts
        )
        and policy.get("official_provider_outcomes_observed_at_amendment") is False
        and policy.get("official_model_api_calls_at_amendment") == 0,
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST)
        == policy.get("parent_manifest_sha256"),
        "parent_schedule_matches": commitment.get(
            "parent_formal_schedule_sha256"
        )
        == sha256_file(root / PARENT_SCHEDULE)
        == policy.get("parent_formal_schedule_sha256"),
        "derived_schedule_matches": commitment.get("derived_schedule_sha256")
        == derived_schedule_sha256(derived)
        == policy.get("derived_schedule_sha256"),
        "parent_error_analysis_matches": commitment.get(
            "parent_qwen_error_analysis_commitment_sha256"
        )
        == sha256_file(root / ERROR_COMMITMENT)
        == policy.get("parent_qwen_error_analysis_commitment_sha256"),
        "providers_exact": commitment.get("provider_order")
        == list(PROVIDERS)
        == policy.get("provider_order"),
        "models_exact": commitment.get("requested_models")
        == {
            "aliyun_glm_beijing": "glm-5.2",
            "deepseek_official": "deepseek-v4-pro",
        },
        "thirty_six_pairs_each": commitment.get("formal_pairs_each") == 36
        and all(
            sum(row["provider_id"] == provider for row in derived) == 36
            for provider in PROVIDERS
        ),
        "glm_is_same_platform_not_independent": commitment.get(
            "glm_evidence_role"
        )
        == "same_platform_cross_model_directional_replication"
        == policy["providers"]["aliyun_glm_beijing"]["evidence_role"],
        "deepseek_remains_independent": commitment.get("deepseek_evidence_role")
        == "independent_source_directional_replication"
        == policy["providers"]["deepseek_official"]["evidence_role"],
        "three_identical_attempt_cap": commitment.get(
            "maximum_attempts_per_inference"
        )
        == 3
        == policy["formal"]["maximum_attempts_per_inference"],
        "infrastructure_itt_zero": commitment.get(
            "infrastructure_failure_primary_assignment"
        )
        == 0
        == policy["formal"]["infrastructure_failure_primary_assignment"],
        "complete_protocol_not_retried": commitment.get(
            "complete_protocol_violations_are_retried"
        )
        is False
        and policy["formal"]["complete_protocol_violations_are_retried"] is False,
        "providers_not_pooled": commitment.get("providers_are_pooled") is False
        and policy["formal"]["providers_are_pooled"] is False,
        "kimi_and_prism_unauthorized": commitment.get("kimi_authorized") is False
        and commitment.get("prism_authorized") is False
        and policy["kimi_authorized"] is False
        and policy["prism_authorized"] is False,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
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
                    "candidate_decision": "GLM/DEEPSEEK COMMITMENT AUDIT FAILED",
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
            "FROZEN - GO TO GLM/DEEPSEEK AUTHENTICATED SMOKES"
            if report["passed"]
            else "GLM/DEEPSEEK COMMITMENT AUDIT FAILED"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "commitment_sha256": report["commitment_sha256"],
        "checks": report["checks"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
