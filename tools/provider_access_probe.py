#!/usr/bin/env python3
"""Mechanically audit a secret-free serving-source plan without API calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

from tools.ambiguous_task_family_probe import load_public_templates
from tools.confirmatory_suite_probe import expand_catalog, load_catalog


EXPECTED = {
    "aliyun_qwen_beijing": {
        "host": "dashscope.aliyuncs.com",
        "model": "qwen3.7-plus-2026-05-26",
        "role": "main",
        "source_type": "model_developer_cloud",
    },
    "aliyun_glm_beijing": {
        "host": "dashscope.aliyuncs.com",
        "model": "glm-5.2",
        "role": "platform_cross_model",
        "source_type": "documented_third_party_model_on_alibaba_cloud",
    },
    "aliyun_kimi_beijing": {
        "host": "dashscope.aliyuncs.com",
        "model": "kimi-k2.7-code",
        "role": "platform_cross_model",
        "source_type": "documented_third_party_model_on_alibaba_cloud",
    },
    "deepseek_official": {
        "host": "api.deepseek.com",
        "model": "deepseek-v4-pro",
        "role": "independent_replication",
        "source_type": "model_developer_official_api",
    },
}
SECRET_MARKERS = ("api_key", "apikey", "secret", "bearer ", "sk-")


class ProviderPlanError(RuntimeError):
    pass


def load_plan(path: Path) -> dict[str, Any]:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderPlanError(f"Cannot read provider plan: {exc}") from exc
    if not isinstance(plan, dict) or plan.get("schema_version") != 1:
        raise ProviderPlanError("Unsupported provider plan schema")
    serialized = json.dumps(plan, sort_keys=True).lower()
    if any(marker in serialized for marker in SECRET_MARKERS):
        raise ProviderPlanError("Provider plan contains a secret-like marker")
    return plan


def select_by_hash(templates: Sequence[Any], *, per_family: int, seed: str) -> list[str]:
    selected: list[str] = []
    for family in sorted({item.family for item in templates}):
        candidates = [item for item in templates if item.family == family]
        ranked = sorted(
            candidates,
            key=lambda item: hashlib.sha256(
                f"{seed}\0{item.template_id}".encode("utf-8")
            ).hexdigest(),
        )
        selected.extend(item.template_id for item in ranked[:per_family])
    return selected


def estimate_cost(provider: Mapping[str, Any], assumptions: Mapping[str, int]) -> dict[str, Any]:
    requests = int(provider["maximum_requests"])
    input_million = requests * int(assumptions["input_tokens"]) / 1_000_000
    output_key = "kimi_thinking_output_tokens" if provider["provider_id"] == "aliyun_kimi_beijing" else "nonthinking_output_tokens"
    output_million = requests * int(assumptions[output_key]) / 1_000_000
    pricing = provider["pricing"]
    amount = input_million * float(pricing["input_per_million"]) + output_million * float(pricing["output_per_million"])
    return {
        "currency": pricing["currency"],
        "estimated_input_tokens": round(input_million * 1_000_000),
        "estimated_output_tokens": round(output_million * 1_000_000),
        "estimated_amount": round(amount, 4),
    }


def run_probe(
    plan_path: Path,
    catalog_path: Path,
    output_dir: Path,
    development_path: Path = Path("data/public/ambiguous_outcomes/templates.jsonl"),
) -> dict[str, Any]:
    plan = load_plan(plan_path)
    templates = expand_catalog(load_catalog(catalog_path))
    providers = plan.get("providers")
    if not isinstance(providers, list):
        raise ProviderPlanError("providers must be a list")
    by_id = {item.get("provider_id"): item for item in providers}
    rules = plan["subset_rules"]
    development_templates = load_public_templates(development_path)
    pilot_smoke = select_by_hash(
        development_templates,
        per_family=int(rules["pilot_smoke_templates_per_family"]),
        seed=str(rules["pilot_smoke_seed"]),
    )
    qwen_c0 = select_by_hash(templates, per_family=int(rules["qwen_c0_templates_per_family"]), seed=str(rules["qwen_c0_seed"]))
    replication = select_by_hash(templates, per_family=int(rules["replication_templates_per_family"]), seed=str(rules["replication_seed"]))
    by_template = {item.template_id: item for item in templates}

    endpoint_checks: dict[str, bool] = {}
    documentation_checks: dict[str, bool] = {}
    for provider_id, expected in EXPECTED.items():
        provider = by_id.get(provider_id, {})
        parsed = urlparse(str(provider.get("base_url", "")))
        endpoint_checks[provider_id] = (
            provider.get("role") == expected["role"]
            and provider.get("source_type") == expected["source_type"]
            and provider.get("requested_model") == expected["model"]
            and parsed.scheme == "https"
            and parsed.hostname == expected["host"]
        )
        docs = provider.get("documentation", [])
        documentation_checks[provider_id] = bool(docs) and all(urlparse(str(url)).scheme == "https" for url in docs)

    qwen_counts = Counter(by_template[item].family for item in qwen_c0)
    replication_counts = Counter(by_template[item].family for item in replication)
    pilot_lookup = {item.template_id: item.family for item in development_templates}
    pilot_counts = Counter(pilot_lookup[item] for item in pilot_smoke)
    estimates = {provider_id: estimate_cost(provider, plan["token_assumptions_per_request"]) for provider_id, provider in by_id.items()}
    total_episodes = sum(int(item["formal_episodes"]) for item in providers)
    total_requests = sum(int(item["maximum_requests"]) for item in providers)
    excluded = {item.get("provider_id") for item in plan.get("excluded_from_confirmatory", [])}
    checks = {
        "exact_documented_serving_set": set(by_id) == set(EXPECTED),
        "documented_endpoints_models_and_roles_match": all(endpoint_checks.values()),
        "serving_source_documentation_present": all(documentation_checks.values()),
        "dated_qwen_snapshot_used": by_id.get("aliyun_qwen_beijing", {}).get("requested_model") == "qwen3.7-plus-2026-05-26",
        "kimi_thinking_only_flagged": by_id.get("aliyun_kimi_beijing", {}).get("mode", {}).get("value") == "required_enabled",
        "qwen_glm_kimi_share_alibaba_cloud": {
            by_id.get(provider_id, {}).get("serving_source")
            for provider_id in (
                "aliyun_qwen_beijing",
                "aliyun_glm_beijing",
                "aliyun_kimi_beijing",
            )
        }
        == {"Alibaba Cloud Model Studio"},
        "only_deepseek_is_independent_replication": by_id.get(
            "deepseek_official", {}
        ).get("role")
        == "independent_replication",
        "formal_calls_still_prohibited": plan.get("formal_api_authorized") is False,
        "pilot_smoke_subset_balanced": set(pilot_counts.values()) == {1},
        "formal_schedule_seed_frozen": rules.get("formal_schedule_seed") == "ambiguous-outcomes-formal-v1",
        "qwen_c0_subset_balanced": set(qwen_counts.values()) == {3},
        "replication_subset_balanced": set(replication_counts.values()) == {2},
        "formal_episode_cap_respected": total_episodes == 3060 and total_episodes <= 3200,
        "formal_request_cap_respected": total_requests == 7275 and total_requests <= 8000,
        "prism_excluded_from_confirmatory": "prism_gateway" in excluded,
        "deepseek_no_automatic_topup": "no automatic" in by_id.get("deepseek_official", {}).get("cash_policy", ""),
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": "GO TO SECRET-FREE ADAPTER BUILD" if passed else "NO-GO: DOCUMENTED PROVIDER PLAN FAILED",
        "formal_model_api_calls": 0,
        "live_account_access_verified": False,
        "total_formal_episodes": total_episodes,
        "maximum_formal_requests": total_requests,
        "qwen_c0_template_ids": qwen_c0,
        "replication_template_ids": replication,
        "pilot_smoke_template_ids": pilot_smoke,
        "endpoint_checks": endpoint_checks,
        "documentation_checks": documentation_checks,
        "cost_estimates": estimates,
        "checks": checks,
        "limitations": [
            "Documentation proves product availability, not this account's quota or authentication.",
            "Rolling endpoint identities can change unless the serving platform exposes a dated snapshot.",
            "Qwen, GLM, and Kimi share Alibaba Cloud serving infrastructure; they are cross-model checks, not independent-provider replications.",
            "Kimi K2.7 Code is thinking-only and coding-oriented, so its results are never pooled with other model-endpoint cells."
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "provider_access_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("configs/provider_plan.json"))
    parser.add_argument("--catalog", type=Path, default=Path("data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"))
    parser.add_argument("--development", type=Path, default=Path("data/public/ambiguous_outcomes/templates.jsonl"))
    parser.add_argument("--output-dir", type=Path, default=Path("runs/provider_access_probe"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        report = run_probe(args.plan, args.catalog, args.output_dir, args.development)
    except ProviderPlanError as exc:
        print(json.dumps({"probe_complete": False, "error": str(exc)}))
        return 2
    summary = {
        "candidate_decision": report["candidate_decision"],
        "formal_model_api_calls": report["formal_model_api_calls"],
        "live_account_access_verified": report["live_account_access_verified"],
        "total_formal_episodes": report["total_formal_episodes"],
        "maximum_formal_requests": report["maximum_formal_requests"],
        "qwen_c0_templates": len(report["qwen_c0_template_ids"]),
        "replication_templates": len(report["replication_template_ids"]),
        "pilot_smoke_templates": len(report["pilot_smoke_template_ids"]),
        "cost_estimates": report["cost_estimates"],
        "probe_complete": report["probe_complete"],
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
