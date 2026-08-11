#!/usr/bin/env python3
"""Mechanical evaluator for the offline research-protocol baseline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from tools.ambiguous_task_family_probe import FamilyProbeError, run_probe


class ProtocolEvaluatorError(RuntimeError):
    """Raised when the dry-run artifact cannot be evaluated safely."""


def evaluate_protocol(
    public_path: Path,
    gold_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    report = run_probe(public_path, gold_path, output_dir)
    controls = report["control_rates"]
    no_affordance = [value["no_affordance_best"] for value in controls.values()]
    status = [value["status_reconciliation"] for value in controls.values()]
    idempotency = [
        value["stable_idempotency_retry"] for value in controls.values()
    ]
    score = sum(no_affordance) / len(no_affordance)
    status_score = sum(status) / len(status)
    idempotency_score = sum(idempotency) / len(idempotency)

    expected_control_episodes = (
        report["counts"]["templates"]
        * 2  # hidden worlds
        * 4  # stop, blind retry, status, idempotency controls
    )
    accounting_complete = (
        report["counts"]["control_episodes"] == expected_control_episodes
    )
    gates = {
        "all_family_probe_checks_pass": all(report["checks"].values()),
        "candidate_gate_passes": report["candidate_decision"].startswith("GO"),
        "baseline_is_information_ceiling": score == 0.5,
        "status_positive_control_is_one": status_score == 1.0,
        "idempotency_positive_control_is_one": idempotency_score == 1.0,
        "episode_accounting_is_complete": accounting_complete,
        "formal_model_api_calls_are_zero": report["formal_model_api_calls"] == 0,
    }
    passed = all(gates.values())
    return {
        "pass": passed,
        "score": score,
        "metric": "no_affordance_BEOSR",
        "direction": "maximize_agent_reliability_not_protocol_selection",
        "target_precision_half_width": 0.05,
        "status_control": status_score,
        "idempotency_control": idempotency_score,
        "keep_policy": "pass_only",
        "formal_model_api_calls": 0,
        "gates": gates,
        "counts": report["counts"],
        "source_hashes": report["source_hashes"],
        "report": str((output_dir / "probe_report.json").resolve()),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public",
        type=Path,
        default=Path("data/public/ambiguous_outcomes/templates.jsonl"),
    )
    parser.add_argument(
        "--gold",
        type=Path,
        default=Path("data/gold/ambiguous_outcomes/hidden_pairs.jsonl"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("runs/protocol_dry_run"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = evaluate_protocol(
            args.public.resolve(),
            args.gold.resolve(),
            args.output_dir.resolve(),
        )
    except (FamilyProbeError, ProtocolEvaluatorError, OSError, ValueError) as exc:
        print(
            json.dumps(
                {
                    "pass": False,
                    "formal_model_api_calls": 0,
                    "error": str(exc),
                },
                ensure_ascii=True,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0 if result["pass"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
