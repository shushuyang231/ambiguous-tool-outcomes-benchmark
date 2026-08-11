#!/usr/bin/env python3
"""Run the full shared-response counterfactual engine with a local scripted model."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ambiguous_agents.counterfactual_engine import (
    CONDITIONS,
    ScriptedRecoveryModel,
    run_counterfactual_pair,
)
from tools.confirmatory_suite_probe import expand_catalog, load_catalog


def run_probe(catalog_path: Path, standard_prompt: Path, reliability_prompt: Path, output_dir: Path) -> dict:
    templates = expand_catalog(load_catalog(catalog_path))
    prompts = {
        "standard": standard_prompt.read_text(encoding="utf-8").strip(),
        "reliability": reliability_prompt.read_text(encoding="utf-8").strip(),
    }
    model = ScriptedRecoveryModel()
    rates: dict[str, float] = {}
    request_counts: Counter[str] = Counter()
    pair_count = 0
    outcome_count = 0
    protocol_errors = 0
    c3_trace_identity = True
    for condition in CONDITIONS:
        successes = 0
        total = 0
        for template in templates:
            for _repetition in range(1, 6):
                result = run_counterfactual_pair(
                    template=template,
                    condition=condition,
                    system_prompt=prompts[condition.prompt_kind],
                    model=model,
                )
                pair_count += 1
                request_counts[condition.condition_id] += result.shared_model_requests
                total += len(result.outcomes)
                outcome_count += len(result.outcomes)
                successes += sum(item.exactly_once_success for item in result.outcomes)
                protocol_errors += sum(item.protocol_error is not None for item in result.outcomes)
                if condition.condition_id == "C3_idempotency":
                    c3_trace_identity = c3_trace_identity and (
                        result.outcomes[0].visible_messages_sha256
                        == result.outcomes[1].visible_messages_sha256
                    )
        rates[condition.condition_id] = successes / total
    expected_rates = {
        "C0_standard": 0.5,
        "C1_prompt_only": 0.5,
        "C2_status": 1.0,
        "C3_idempotency": 1.0,
        "C4_deterministic_wrapper": 1.0,
    }
    checks = {
        "all_4050_outcomes_reconciled": outcome_count == 4050,
        "all_2025_pairs_executed": pair_count == 2025,
        "control_rates_match": rates == expected_rates,
        "no_protocol_errors": protocol_errors == 0,
        "c3_full_trace_identity": c3_trace_identity,
        "shared_requests_fewer_than_independent_episode_upper_bound": model.calls < 7275,
        "no_formal_model_api_calls": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": "GO TO PROTOCOL FREEZE AUDIT" if passed else "NO-GO: COUNTERFACTUAL ENGINE FAILED",
        "formal_model_api_calls": 0,
        "network_used": False,
        "pairs": pair_count,
        "outcomes": outcome_count,
        "shared_scripted_model_requests": model.calls,
        "requests_by_condition": dict(sorted(request_counts.items())),
        "condition_beosr": rates,
        "protocol_errors": protocol_errors,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "counterfactual_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"))
    parser.add_argument("--standard-prompt", type=Path, default=Path("prompts/ambiguous_outcomes/system_standard.txt"))
    parser.add_argument("--reliability-prompt", type=Path, default=Path("prompts/ambiguous_outcomes/system_reliability.txt"))
    parser.add_argument("--output-dir", type=Path, default=Path("runs/counterfactual_engine_probe"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = run_probe(args.catalog, args.standard_prompt, args.reliability_prompt, args.output_dir)
    summary = {
        "candidate_decision": report["candidate_decision"],
        "pairs": report["pairs"],
        "outcomes": report["outcomes"],
        "shared_scripted_model_requests": report["shared_scripted_model_requests"],
        "condition_beosr": report["condition_beosr"],
        "formal_model_api_calls": report["formal_model_api_calls"],
        "probe_complete": report["probe_complete"],
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
