#!/usr/bin/env python3
"""Audit the frozen Token Rhythm MiniMax exploratory commitment."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from ambiguous_agents.tokenrhythm_replication_v14 import (
    PROVIDER_ID,
    REQUESTED_MODEL,
    derive_tokenrhythm_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_tokenrhythm_common import (
    COMMITMENT,
    DISCOVERY_COMMITMENT,
    DISCOVERY_POLICY,
    INVENTORY,
    MANIFEST,
    PARENT_SCHEDULE,
    POLICY,
    read_json,
)


def audit(root: Path) -> dict[str, Any]:
    commitment = read_json(root / COMMITMENT)
    policy = read_json(root / POLICY)
    inventory = read_json(root / INVENTORY)
    derived = derive_tokenrhythm_schedule(load_parent_schedule(root / PARENT_SCHEDULE))
    files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    conditions = Counter(str(row["condition_id"]) for row in derived)
    families = Counter(str(row["family"]) for row in derived)
    listed = {str(row.get("id")) for row in inventory.get("models", [])}
    checks = {
        "status_frozen": commitment.get("status")
        == "frozen_before_tokenrhythm_model_inference"
        == policy.get("status"),
        "execution_id_matches": commitment.get("execution_id")
        == policy.get("execution_id"),
        "provider_exact": commitment.get("provider_id")
        == policy.get("provider_id")
        == PROVIDER_ID,
        "model_exact": commitment.get("requested_model")
        == policy.get("requested_model")
        == REQUESTED_MODEL,
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == policy.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST),
        "parent_schedule_matches": commitment.get("parent_formal_schedule_sha256")
        == policy.get("parent_formal_schedule_sha256")
        == sha256_file(root / PARENT_SCHEDULE),
        "discovery_inputs_match": policy.get("discovery_policy_sha256")
        == sha256_file(root / DISCOVERY_POLICY)
        and policy.get("discovery_commitment_sha256")
        == sha256_file(root / DISCOVERY_COMMITMENT),
        "retained_inventory_matches": commitment.get(
            "authenticated_inventory_sha256"
        )
        == policy.get("authenticated_inventory_sha256")
        == sha256_file(root / INVENTORY)
        and inventory.get("provisionally_selected_model") == REQUESTED_MODEL
        and REQUESTED_MODEL in listed
        and inventory.get("model_inference_requests") == 0,
        "derived_schedule_matches": commitment.get("derived_schedule_sha256")
        == policy.get("derived_schedule_sha256")
        == derived_schedule_sha256(derived),
        "schedule_is_exact_balanced_36": len(derived) == 36
        and commitment.get("formal_pairs") == 36
        and conditions
        == {"C1_prompt_only": 12, "C2_status": 12, "C3_idempotency": 12}
        and families
        == {"create_once": 12, "ordered_transition": 12, "reserve_then_link": 12},
        "three_identical_attempt_cap": commitment.get(
            "maximum_attempts_per_inference"
        )
        == policy["request_contract"]["maximum_attempts_per_logical_request"]
        == 3,
        "formal_caps_exact": commitment.get("maximum_formal_http_attempts")
        == policy["formal"]["maximum_formal_http_attempts"]
        == 220
        and commitment.get("hard_total_token_cap")
        == policy["formal"]["hard_total_token_cap"]
        == 500000
        and commitment.get("maximum_consecutive_exhausted_pairs")
        == policy["formal"]["maximum_consecutive_exhausted_pairs"]
        == 3,
        "smoke_behavior_not_selection_gate": commitment.get(
            "strict_final_json_is_behavioral_and_nonblocking_at_smoke"
        )
        is True
        and policy["smoke"]["strict_final_json_is_behavioral_and_nonblocking"]
        is True
        and policy["smoke"]["positive_beosr_required"] is False,
        "exploratory_only_not_pooled": commitment.get("confirmatory_evidence")
        is False
        and commitment.get("existing_results_modified_or_pooled") is False
        and policy["analysis"]["existing_provider_results_are_reanalyzed_or_pooled"]
        is False
        and policy["evidence_role"]
        == "aggregator_served_exploratory_directional_replication",
        "no_upstream_identity_or_ranking_claim": policy["analysis"][
            "official_upstream_identity_claim_permitted"
        ]
        is False
        and policy["analysis"]["provider_ranking_permitted"] is False,
        "positive_effect_not_completion_gate": commitment.get(
            "positive_effect_is_completion_gate"
        )
        is False
        and policy["analysis"]["positive_effect_is_completion_gate"] is False,
        "user_authorization_and_cap_exact": policy["authorization"][
            "user_authorized_model_inference"
        ]
        is True
        and commitment.get("user_authorized_absolute_ceiling_cny")
        == policy["budget"]["user_authorized_absolute_ceiling_cny"]
        == 200,
        "freeze_boundary_recorded_before_inference": commitment.get(
            "tokenrhythm_model_inference_calls_at_freeze"
        )
        == 0
        and commitment.get("tokenrhythm_result_artifacts_present_at_freeze") is False,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "commitment_sha256": sha256_file(root / COMMITMENT),
        "derived_schedule_sha256": derived_schedule_sha256(derived),
    }


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit(root)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "TOKENRHYTHM COMMITMENT AUDIT FAILED",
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
            "FROZEN - GO TO TOKENRHYTHM MINIMAX TECHNICAL SMOKE"
            if report["passed"]
            else "TOKENRHYTHM COMMITMENT AUDIT FAILED"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "commitment_sha256": report["commitment_sha256"],
        "derived_schedule_sha256": report["derived_schedule_sha256"],
        "checks": report["checks"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
