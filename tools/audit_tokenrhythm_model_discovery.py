#!/usr/bin/env python3
"""Audit the frozen, no-inference Token Rhythm discovery commitment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.protocol_freeze_audit import sha256_file


POLICY = Path("configs/tokenrhythm_model_discovery_policy_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_tokenrhythm_discovery.json")


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def audit(root: Path) -> dict[str, Any]:
    policy = _read(root / POLICY)
    commitment = _read(root / COMMITMENT)
    committed_files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in committed_files.items()
    }
    selection = policy.get("selection_rule") or {}
    identity = policy.get("identity_policy") or {}
    formal = policy.get("formal_experiment_status") or {}
    checks = {
        "status_frozen_before_query": policy.get("status")
        == "frozen_before_authenticated_account_inventory",
        "policy_id_exact": policy.get("policy_id") == commitment.get("policy_id"),
        "one_directory_request_only": policy.get("authenticated_directory_requests_allowed") == 1,
        "zero_inference_requests": policy.get("model_inference_requests_allowed") == 0,
        "endpoint_exact_https": policy.get("model_list_url")
        == "https://tokenrhythm.studio/v1/models",
        "credential_environment_only": policy.get("credential_environment")
        == "TOKENRHYTHM_API_KEY"
        and policy.get("api_key_or_hash_persisted") is False,
        "raw_body_not_persisted": policy.get("raw_directory_response_persisted") is False,
        "single_outcome_blind_model": selection.get("number_of_models") == 1
        and selection.get("selection_is_outcome_blind") is True,
        "fixed_candidate_order_exact": selection.get("fixed_candidate_order")
        == [
            "minimax-m2.7",
            "mimo-v2.5-pro",
            "kimi-k2.6",
            "kimi-k2.7-code",
            "kimi-k2.5",
        ],
        "existing_families_excluded": selection.get("existing_model_families_excluded")
        == ["qwen", "glm", "deepseek"],
        "aggregator_role_only": policy.get("evidence_role")
        == "aggregator_served_exploratory_directional_replication",
        "identity_claims_restricted": identity.get("upstream_weight_identity_claim_permitted") is False
        and identity.get("official_model_provider_claim_permitted") is False
        and identity.get("independent_provider_generalization_claim_permitted") is False
        and identity.get("provider_ranking_permitted") is False,
        "existing_results_immutable": formal.get("existing_qwen_glm_deepseek_results_remain_immutable") is True,
        "discovery_does_not_authorize_formal": formal.get("formal_inference_authorized_by_this_policy") is False,
        "committed_files_match": bool(file_checks) and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "policy_id": policy.get("policy_id"),
        "commitment_sha256": sha256_file(root / COMMITMENT),
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit(root)
    except Exception as exc:
        print(json.dumps({"candidate_decision": "TOKENRHYTHM DISCOVERY AUDIT FAILED", "model_inference_requests": 0, "error": f"{type(exc).__name__}: {exc}"}, sort_keys=True))
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": "FROZEN - GO TO AUTHENTICATED MODEL DIRECTORY" if report["passed"] else "TOKENRHYTHM DISCOVERY AUDIT FAILED",
                "model_inference_requests": 0,
                "network_requests": 0,
                "policy_id": report["policy_id"],
                "commitment_sha256": report["commitment_sha256"],
                "checks": report["checks"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
