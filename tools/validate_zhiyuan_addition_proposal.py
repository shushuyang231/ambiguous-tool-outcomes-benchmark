"""Offline validator for the proposed SJTU Zhiyuan v1.4 amendment."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "configs/zhiyuan_addition_proposal_v1_4.json"
PARENT_MANIFEST = ROOT / "protocol/frozen_manifest_sqj_v1_4.json"
OUT = ROOT / "runs/sqj_v14/zhiyuan_addition_proposal"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    policy = json.loads(POLICY.read_text(encoding="utf-8"))
    manifest = json.loads(PARENT_MANIFEST.read_text(encoding="utf-8"))
    checks = {
        "proposal_not_frozen": policy["status"] == "PROPOSED_NOT_FROZEN",
        "parent_protocol_matches": policy["protocol_id"] == manifest["protocol_id"],
        "parent_manifest_exists": PARENT_MANIFEST.is_file(),
        "institution_attribution_present": "上海交通大学" in policy["attribution_text_zh"] and "致远一号" in policy["attribution_text_zh"],
        "neutral_provider_id_used": policy["provider_id"] == "sjtu_zhiyuan_no1_self_deployed_ascend910b",
        "self_deployed_service_declared": policy["deployment_type"] == "institution_operated_self_deployed_inference_service",
        "ascend_backend_declared": policy["hardware_backend"] == "Huawei Ascend 910B NPU" and "CANN" in policy["software_backend"],
        "base_url_is_https": policy["base_url"].startswith("https://"),
        "formal_models_are_exactly_two": [item["model_id"] for item in policy["formal_models_default"]] == ["minimax-m2.7", "qwen3.6-27b"],
        "smoke_model_is_separate": policy["smoke_only_model"]["model_id"] == "deepseek-reasoner",
        "fixed_pair_scope": policy["formal_pairs_per_model"] == 36 and policy["formal_pairs_default"] == 72,
        "same_conditions": policy["conditions"] == ["C1_prompt_only", "C2_status", "C3_idempotency"],
        "no_pooling_or_ranking": policy["analysis"]["pooling_permitted"] is False and policy["analysis"]["provider_ranking_permitted"] is False,
        "no_outcome_based_selection": policy["analysis"]["outcome_based_model_selection"] is False,
        "no_backend_effect_claim": policy["analysis"]["backend_effect_claim_permitted"] is False and policy["analysis"]["same_checkpoint_cuda_ascend_comparison"] is False,
        "smoke_nonconfirmatory": policy["smoke_gate"]["confirmatory_evidence"] is False and policy["smoke_gate"]["positive_beosr_is_not_required"] is True,
        "secret_handling_declared": policy["security"]["key_persisted"] is False and policy["security"]["key_is_read_only_from_environment"] is True,
        "no_secret_shaped_value": not re.search(r"sk-[A-Za-z0-9]{16,}", POLICY.read_text(encoding="utf-8")),
    }
    report = {
        "candidate_decision": "GO TO OFFLINE AMENDMENT FREEZE" if all(checks.values()) else "NO-GO PROPOSAL VALIDATION",
        "model_api_calls": 0,
        "network_requests": 0,
        "policy_sha256": sha256(POLICY),
        "parent_manifest_sha256": sha256(PARENT_MANIFEST),
        "checks": checks,
        "formal_models_default": policy["formal_models_default"],
        "smoke_only_model": policy["smoke_only_model"],
        "formal_pairs_default": policy["formal_pairs_default"],
    }
    (OUT / "proposal_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
