#!/usr/bin/env python3
"""Audit the immutable execution commitment for official replications."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.protocol_freeze_audit import sha256_file


COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_official_replication.json")
POLICY = Path("configs/official_replication_policy_v1_4.json")
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
ERROR_COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_error_analysis.json")


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def audit(root: Path) -> dict[str, Any]:
    commitment = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    provider_models = {
        provider: item["requested_model"]
        for provider, item in policy["providers"].items()
    }
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "execution_id_matches": commitment.get("execution_id")
        == policy.get("execution_id"),
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST)
        == policy.get("parent_manifest_sha256"),
        "formal_schedule_matches": commitment.get("formal_schedule_sha256")
        == sha256_file(root / SCHEDULE)
        == policy.get("formal_schedule_sha256"),
        "parent_error_analysis_matches": commitment.get(
            "parent_qwen_error_analysis_commitment_sha256"
        )
        == sha256_file(root / ERROR_COMMITMENT)
        == policy.get("parent_qwen_error_analysis_commitment_sha256"),
        "providers_exact": commitment.get("provider_order")
        == policy.get("provider_order")
        == ["moonshot_kimi_official", "deepseek_official"],
        "models_exact": commitment.get("requested_models") == provider_models,
        "thirty_six_pairs_each": commitment.get("formal_pairs_each") == 36
        and all(
            int(item["formal_pairs"]) == 36
            for item in policy["providers"].values()
        ),
        "three_identical_attempt_cap": commitment.get(
            "maximum_attempts_per_inference"
        )
        == 3
        == int(policy["formal"]["maximum_attempts_per_inference"]),
        "infrastructure_itt_zero": commitment.get(
            "infrastructure_failure_primary_assignment"
        )
        == 0
        == int(policy["formal"]["infrastructure_failure_primary_assignment"]),
        "complete_protocol_not_retried": commitment.get(
            "complete_protocol_violations_are_retried"
        )
        is False
        and policy["formal"]["complete_protocol_violations_are_retried"] is False,
        "providers_not_pooled": commitment.get("providers_are_pooled") is False
        and policy["formal"]["providers_are_pooled"] is False,
        "prism_not_authorized": commitment.get("prism_authorized") is False
        and policy["prism_authorized"] is False,
        "no_outcomes_seen_before_freeze": commitment.get(
            "official_provider_outcomes_observed_before_freeze"
        )
        is False,
        "no_official_calls_before_freeze": commitment.get(
            "official_model_api_calls_before_freeze"
        )
        == 0,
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
                    "candidate_decision": "OFFICIAL REPLICATION COMMITMENT AUDIT FAILED",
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
            "FROZEN - GO TO OFFICIAL AUTHENTICATED SMOKES"
            if report["passed"]
            else "OFFICIAL REPLICATION COMMITMENT AUDIT FAILED"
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
