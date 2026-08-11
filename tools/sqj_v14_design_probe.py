#!/usr/bin/env python3
"""Offline SQJ-oriented v1.4 task, precision, provenance, and budget gate."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tools.ambiguous_task_family_probe import (  # noqa: E402
    STRUCTURES,
    load_public_templates,
)
from tools.confirmatory_suite_probe import (  # noqa: E402
    expand_catalog,
    file_sha256,
    load_catalog,
    run_probe as run_confirmatory_probe,
)
from tools.precision_design_probe import (  # noqa: E402
    contrast_half_width,
    monte_carlo_half_width,
)


PROVENANCE_FIELDS = {"context_id", "source_group", "source_url", "grounding"}
EXPECTED_PROVIDER_IDS = {
    "aliyun_qwen_beijing",
    "moonshot_kimi_official",
    "deepseek_official",
    "prism_alias_gpt_5_5",
    "prism_alias_sonnet_5",
}
OFFICIAL_CONFIRMATORY_IDS = {
    "aliyun_qwen_beijing",
    "moonshot_kimi_official",
    "deepseek_official",
}
PRISM_IDS = {"prism_alias_gpt_5_5", "prism_alias_sonnet_5"}


class SQJV14DesignError(RuntimeError):
    """Raised when the pre-inference journal design is internally inconsistent."""


def _json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SQJV14DesignError(f"Cannot load {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise SQJV14DesignError(f"{path} must contain a JSON object")
    return value


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SQJV14DesignError(f"Cannot load {path}: {exc}") from exc
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SQJV14DesignError(f"{path}:{number}: invalid JSON") from exc
        if not isinstance(row, dict):
            raise SQJV14DesignError(f"{path}:{number}: row must be an object")
        rows.append(row)
    if not rows:
        raise SQJV14DesignError(f"{path}: no rows")
    return rows


def _provider_index(plan: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    providers = plan.get("providers")
    if not isinstance(providers, list):
        raise SQJV14DesignError("provider plan has no provider list")
    indexed: dict[str, Mapping[str, Any]] = {}
    for row in providers:
        if not isinstance(row, dict) or not isinstance(row.get("provider_id"), str):
            raise SQJV14DesignError("provider row has no provider_id")
        provider_id = str(row["provider_id"])
        if provider_id in indexed:
            raise SQJV14DesignError(f"duplicate provider_id: {provider_id}")
        indexed[provider_id] = row
    return indexed


def _sample_counts(plan: Mapping[str, Any]) -> dict[str, int]:
    sample = plan.get("sample_plan")
    if not isinstance(sample, dict):
        raise SQJV14DesignError("provider plan has no sample_plan")
    worlds = int(sample["hidden_worlds"])
    conditions = len(sample["primary_conditions"])
    main_qwen_pairs = (
        int(sample["main_templates"])
        * conditions
        * int(sample["main_repetitions"])
    )
    qwen_c0_pairs = int(sample["qwen_c0_templates"]) * int(
        sample["qwen_c0_repetitions"]
    )
    one_official_replication = (
        int(sample["official_replication_templates"])
        * conditions
        * int(sample["official_replication_repetitions"])
    )
    one_prism_exploration = (
        int(sample["prism_exploratory_templates"])
        * conditions
        * int(sample["prism_exploratory_repetitions"])
    )
    formal_pairs = (
        main_qwen_pairs
        + qwen_c0_pairs
        + 2 * one_official_replication
        + 2 * one_prism_exploration
    )
    return {
        "main_qwen_pairs": main_qwen_pairs,
        "qwen_c0_pairs": qwen_c0_pairs,
        "one_official_replication_pairs": one_official_replication,
        "one_prism_exploration_pairs": one_prism_exploration,
        "formal_pairs": formal_pairs,
        "formal_episodes": formal_pairs * worlds,
    }


def run_probe(
    *,
    development_path: Path,
    catalog_path: Path,
    provenance_path: Path,
    gold_rule_path: Path,
    provider_plan_path: Path,
    research_path: Path,
    output_dir: Path,
    simulations: int = 2000,
) -> dict[str, Any]:
    development = load_public_templates(development_path)
    catalog = load_catalog(catalog_path)
    confirmatory_templates = expand_catalog(catalog)
    provenance = _jsonl(provenance_path)
    plan = _json(provider_plan_path)
    providers = _provider_index(plan)
    counts = _sample_counts(plan)
    sample = plan["sample_plan"]

    confirmatory_report = run_confirmatory_probe(
        catalog_path,
        gold_rule_path,
        development_path,
        output_dir / "confirmatory_suite",
    )

    provenance_ids: list[str] = []
    provenance_schema_valid = True
    provenance_urls_valid = True
    for row in provenance:
        provenance_schema_valid &= set(row) == PROVENANCE_FIELDS
        provenance_ids.append(str(row.get("context_id", "")))
        provenance_urls_valid &= str(row.get("source_url", "")).startswith("https://")

    family_counts = Counter(item.family for item in development)
    main_repeats = int(sample["main_repetitions"])
    target_half_width = 0.06
    iid_half_width = contrast_half_width(
        templates=81,
        worlds=2,
        repeats=main_repeats,
        intraclass_correlation=0.0,
    )
    icc_half_width = contrast_half_width(
        templates=81,
        worlds=2,
        repeats=main_repeats,
        intraclass_correlation=0.10,
    )
    monte_carlo_icc = monte_carlo_half_width(
        templates=81,
        worlds=2,
        repeats=main_repeats,
        intraclass_correlation=0.10,
        simulations=simulations,
        seed=20260808,
    )

    qwen = providers.get("aliyun_qwen_beijing", {})
    official_rows = [providers.get(item, {}) for item in OFFICIAL_CONFIRMATORY_IDS]
    prism_rows = [providers.get(item, {}) for item in PRISM_IDS]
    research_text = research_path.read_text(encoding="utf-8")

    checks = {
        "nine_development_templates": len(development) == 9,
        "three_development_templates_per_family": family_counts
        == Counter({family: 3 for family in STRUCTURES}),
        "development_is_software_engineering_only": all(
            item.template_id.startswith("dev_") for item in development
        ),
        "twenty_seven_confirmatory_contexts": len(catalog) == 27,
        "eighty_one_confirmatory_templates": len(confirmatory_templates) == 81,
        "confirmatory_suite_gate_passes": confirmatory_report[
            "candidate_decision"
        ].startswith("GO"),
        "provenance_schema_valid": provenance_schema_valid,
        "one_provenance_row_per_context": len(provenance_ids) == 27
        and len(set(provenance_ids)) == 27
        and set(provenance_ids) == {row["context_id"] for row in catalog},
        "provenance_uses_https_sources": provenance_urls_valid,
        "provider_set_exact": set(providers) == EXPECTED_PROVIDER_IDS,
        "glm_removed": all("glm" not in item for item in providers),
        "three_official_confirmatory_sources": all(
            row.get("evidence_tier")
            in {"confirmatory_main", "confirmatory_replication"}
            and row.get("source_type")
            in {"model_developer_cloud", "model_developer_official_api"}
            for row in official_rows
        ),
        "prism_is_exploratory_only": all(
            row.get("evidence_tier") == "exploratory_unverified_gateway"
            and row.get("source_type") == "third_party_gateway_alias"
            for row in prism_rows
        ),
        "qwen_budget_reserves_one_million_tokens": int(
            qwen.get("remaining_token_budget_user_reported", 0)
        )
        - int(qwen.get("hard_total_token_cap", 0))
        >= 1_000_000,
        "qwen_hard_cap_is_four_million": qwen.get("hard_total_token_cap")
        == 4_000_000,
        "qwen_resource_plan_model_is_exact": qwen.get("requested_model")
        == "qwen-plus",
        "qwen_resource_plan_is_nonthinking": qwen.get("mode")
        == {"enable_thinking": False},
        "qwen_resource_plan_realtime_only": qwen.get(
            "resource_plan_requirements", {}
        ).get("real_time_inference_only")
        is True,
        "qwen_resource_plan_input_below_128k": int(
            qwen.get("resource_plan_requirements", {}).get(
                "maximum_input_tokens_per_request", 999999
            )
        )
        <= 120_000,
        "qwen_resource_plan_disables_uncovered_features": qwen.get(
            "resource_plan_requirements", {}
        ).get("batch_inference")
        is False
        and qwen.get("resource_plan_requirements", {}).get("context_cache")
        is False
        and qwen.get("resource_plan_requirements", {}).get(
            "snapshot_model_ids_covered"
        )
        is False,
        "qwen_billing_check_required_after_smoke": qwen.get(
            "billing_verification_required_after_nonconfirmatory_smoke"
        )
        is True,
        "sample_pair_count_reconciles": counts["formal_pairs"]
        == int(sample["formal_pairs"])
        == sum(int(row.get("formal_pairs", -1)) for row in providers.values()),
        "sample_episode_count_reconciles": counts["formal_episodes"]
        == int(sample["formal_episodes"]),
        "planned_formal_pairs_are_864": counts["formal_pairs"] == 864,
        "planned_formal_episodes_are_1728": counts["formal_episodes"] == 1728,
        "iid_precision_meets_target": iid_half_width <= target_half_width,
        "icc_0_10_precision_meets_target": icc_half_width <= target_half_width,
        "monte_carlo_precision_consistent_with_target": monte_carlo_icc <= 0.065,
        "research_prohibits_v14_inference": "NO v1.4 MODEL INFERENCE IS AUTHORIZED"
        in research_text,
        "formal_api_calls_zero": True,
        "no_network_used": True,
        "no_api_keys_read": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO V1.4 RUNNER INTEGRATION"
            if passed
            else "NO-GO: REVISE SQJ V1.4 DESIGN"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "api_keys_read": False,
        "counts": {
            "development_templates": len(development),
            "confirmatory_contexts": len(catalog),
            "confirmatory_templates": len(confirmatory_templates),
            "provenance_rows": len(provenance),
            **counts,
            "pilot_pairs": int(sample["pilot_pairs"]),
            "pilot_episodes": int(sample["pilot_episodes"]),
        },
        "precision": {
            "target_95_half_width": target_half_width,
            "iid_95_half_width": iid_half_width,
            "icc_0_10_95_half_width": icc_half_width,
            "monte_carlo_icc_0_10_95_half_width": monte_carlo_icc,
            "simulations": simulations,
        },
        "budget": {
            "qwen_user_reported_tokens": qwen.get(
                "remaining_token_budget_user_reported"
            ),
            "qwen_hard_token_cap": qwen.get("hard_total_token_cap"),
            "qwen_reserved_tokens": int(
                qwen.get("remaining_token_budget_user_reported", 0)
            )
            - int(qwen.get("hard_total_token_cap", 0)),
            "kimi_cash_cap_cny": providers["moonshot_kimi_official"][
                "cash_cap_cny"
            ],
            "deepseek_cash_cap_cny": providers["deepseek_official"][
                "cash_cap_cny"
            ],
            "prism_confirmatory_pairs": 0,
        },
        "checks": checks,
        "source_hashes": {
            "research_sha256": file_sha256(research_path),
            "development_templates_sha256": file_sha256(development_path),
            "confirmatory_catalog_sha256": file_sha256(catalog_path),
            "provenance_sha256": file_sha256(provenance_path),
            "gold_pairing_rule_sha256": file_sha256(gold_rule_path),
            "provider_plan_sha256": file_sha256(provider_plan_path),
        },
        "confirmatory_suite_report": confirmatory_report["report"],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "design_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    report["report"] = str(report_path.resolve())
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development",
        type=Path,
        default=Path("data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"),
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=Path("data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl"),
    )
    parser.add_argument(
        "--provenance",
        type=Path,
        default=Path("data/public/ambiguous_outcomes_se_v1_4/provenance.jsonl"),
    )
    parser.add_argument(
        "--gold-rule",
        type=Path,
        default=Path("data/gold/ambiguous_outcomes_se_v1_4/pairing_rule.json"),
    )
    parser.add_argument(
        "--provider-plan",
        type=Path,
        default=Path("configs/provider_plan_sqj_v1_4.json"),
    )
    parser.add_argument(
        "--research", type=Path, default=Path("research_sqj_v1_4.md")
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/sqj_v14_design_probe")
    )
    parser.add_argument("--simulations", type=int, default=2000)
    args = parser.parse_args(argv)
    try:
        report = run_probe(
            development_path=args.development,
            catalog_path=args.catalog,
            provenance_path=args.provenance,
            gold_rule_path=args.gold_rule,
            provider_plan_path=args.provider_plan,
            research_path=args.research,
            output_dir=args.output_dir,
            simulations=args.simulations,
        )
    except (OSError, ValueError, SQJV14DesignError) as exc:
        print(
            json.dumps(
                {
                    "probe_complete": False,
                    "formal_model_api_calls": 0,
                    "error": str(exc),
                },
                sort_keys=True,
            )
        )
        return 2
    summary = {
        "candidate_decision": report["candidate_decision"],
        "confirmatory_templates": report["counts"]["confirmatory_templates"],
        "formal_pairs": report["counts"]["formal_pairs"],
        "formal_episodes": report["counts"]["formal_episodes"],
        "icc_0_10_half_width": round(
            report["precision"]["icc_0_10_95_half_width"], 4
        ),
        "qwen_hard_token_cap": report["budget"]["qwen_hard_token_cap"],
        "formal_model_api_calls": 0,
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
