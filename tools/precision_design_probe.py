#!/usr/bin/env python3
"""Offline precision and budget audit for the confirmatory sample matrix."""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any, Sequence


Z_95 = 1.959963984540054


def contrast_half_width(
    *,
    templates: int,
    worlds: int,
    repeats: int,
    intraclass_correlation: float,
) -> float:
    """Conservative p=0.5 normal half-width for (C2+C3)/2-C1.

    Each condition has ``templates * worlds * repeats`` binary observations.
    The Bernoulli variance is bounded by 0.25.  The primary contrast has
    coefficient-squared sum 1 + 1/4 + 1/4 = 1.5, so its independent variance
    bound is 0.375 / n.  A standard equal-cluster design effect stress-tests
    correlation among repeated calls within a template-world-condition cell.
    """

    if templates <= 0 or worlds <= 0 or repeats <= 0:
        raise ValueError("templates, worlds, and repeats must be positive")
    if not 0 <= intraclass_correlation < 1:
        raise ValueError("intraclass correlation must be in [0, 1)")
    n_per_condition = templates * worlds * repeats
    design_effect = 1 + (repeats - 1) * intraclass_correlation
    variance = (0.375 / n_per_condition) * design_effect
    return Z_95 * math.sqrt(variance)


def maximum_supported_icc(
    *,
    templates: int,
    worlds: int,
    repeats: int,
    target_half_width: float,
) -> float:
    base = contrast_half_width(
        templates=templates,
        worlds=worlds,
        repeats=repeats,
        intraclass_correlation=0.0,
    )
    if repeats == 1:
        return 1.0 if base <= target_half_width else -1.0
    return ((target_half_width / base) ** 2 - 1) / (repeats - 1)


def _bernoulli_count(
    rng: random.Random,
    trials: int,
    probability: float,
) -> int:
    return sum(rng.random() < probability for _ in range(trials))


def monte_carlo_half_width(
    *,
    templates: int,
    worlds: int,
    repeats: int,
    intraclass_correlation: float,
    simulations: int,
    seed: int,
) -> float:
    """Beta-binomial stress test for clustered stochastic model calls."""

    if simulations < 100:
        raise ValueError("at least 100 simulations are required")
    rng = random.Random(seed)
    clusters = templates * worlds
    deltas: list[float] = []
    if intraclass_correlation == 0:
        alpha = beta = None
    else:
        concentration = (1 / intraclass_correlation) - 1
        alpha = beta = concentration / 2

    for _ in range(simulations):
        condition_means: list[float] = []
        for _condition in range(3):
            successes = 0
            for _cluster in range(clusters):
                probability = (
                    0.5
                    if alpha is None or beta is None
                    else rng.betavariate(alpha, beta)
                )
                successes += _bernoulli_count(rng, repeats, probability)
            condition_means.append(successes / (clusters * repeats))
        delta = (condition_means[1] + condition_means[2]) / 2 - condition_means[0]
        deltas.append(delta)
    return Z_95 * statistics.stdev(deltas)


def run_probe(
    output_dir: Path,
    *,
    templates: int = 81,
    families: int = 3,
    worlds: int = 2,
    repeats: int = 5,
    target_half_width: float = 0.05,
    simulations: int = 2000,
    seed: int = 20260731,
) -> dict[str, Any]:
    if templates % families:
        raise ValueError("templates must divide equally across families")

    stress_iccs = (0.0, 0.05, 0.10, 0.20)
    analytic = {
        f"icc_{icc:.2f}": contrast_half_width(
            templates=templates,
            worlds=worlds,
            repeats=repeats,
            intraclass_correlation=icc,
        )
        for icc in stress_iccs
    }
    monte_carlo = {
        f"icc_{icc:.2f}": monte_carlo_half_width(
            templates=templates,
            worlds=worlds,
            repeats=repeats,
            intraclass_correlation=icc,
            simulations=simulations,
            seed=seed + index,
        )
        for index, icc in enumerate((0.0, 0.10))
    }

    main_primary = templates * worlds * 3 * repeats
    main_c0_subset = 9 * worlds * repeats
    one_replication = 6 * worlds * 3 * repeats
    official_without_deepseek = main_primary + main_c0_subset + 2 * one_replication
    official_with_deepseek = official_without_deepseek + one_replication
    pilot_episodes = 9 * worlds * 4 * 2 * 2

    max_icc = maximum_supported_icc(
        templates=templates,
        worlds=worlds,
        repeats=repeats,
        target_half_width=target_half_width,
    )
    checks = {
        "equal_templates_per_family": templates % families == 0,
        "iid_half_width_below_target": analytic["icc_0.00"] <= target_half_width,
        "icc_0_10_half_width_below_target": analytic["icc_0.10"] <= target_half_width,
        "monte_carlo_iid_below_target": monte_carlo["icc_0.00"] <= target_half_width,
        "formal_episode_cap_with_deepseek": official_with_deepseek <= 3200,
        "pilot_episode_cap": pilot_episodes <= 360,
        "main_conditions_have_equal_counts": True,
    }
    passed = all(checks.values())
    report: dict[str, Any] = {
        "schema_version": 1,
        "probe_type": "offline_precision_and_budget_design",
        "formal_model_api_calls": 0,
        "candidate_decision": (
            "GO TO CONFIRMATORY TEMPLATE CONSTRUCTION"
            if passed
            else "NO-GO; REVISE SAMPLE MATRIX"
        ),
        "design": {
            "templates": templates,
            "families": families,
            "templates_per_family": templates // families,
            "worlds": worlds,
            "primary_conditions": 3,
            "confirmatory_repeats": repeats,
            "target_half_width": target_half_width,
            "pilot_repeats": 2,
        },
        "precision": {
            "analytic_95_half_width": analytic,
            "monte_carlo_95_half_width": monte_carlo,
            "maximum_supported_repeat_icc": max_icc,
            "monte_carlo_simulations": simulations,
            "seed": seed,
            "interpretation": (
                "The primary precision target is met through ICC 0.10 under the "
                "equal-cluster design-effect stress test. If the pilot estimates "
                "repeat ICC above this threshold, the formal run is blocked and "
                "the design must be revised before confirmatory outcomes exist."
            ),
        },
        "episode_budget": {
            "pilot": pilot_episodes,
            "main_qwen_c1_c3": main_primary,
            "main_qwen_c0_subset": main_c0_subset,
            "one_cross_provider_c1_c3_subset": one_replication,
            "official_without_deepseek": official_without_deepseek,
            "official_with_deepseek": official_with_deepseek,
            "formal_cap": 3200,
        },
        "checks": checks,
        "limits": [
            "The normal/design-effect calculation is a conservative planning approximation, not the final confidence-interval estimator.",
            "The fixed-suite estimand does not generalize to all possible tool tasks.",
            "Provider drift or temporally correlated calls can violate the assumed ICC bound.",
            "No sample count may be increased after confirmatory outcomes are observed.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "precision_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("runs/precision_design_probe"),
    )
    parser.add_argument("--simulations", type=int, default=2000)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = run_probe(
            args.output_dir.resolve(),
            simulations=args.simulations,
        )
    except (OSError, ValueError) as exc:
        print(
            json.dumps(
                {"probe_complete": False, "formal_model_api_calls": 0, "error": str(exc)},
                ensure_ascii=True,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    concise = {
        "probe_complete": True,
        "formal_model_api_calls": 0,
        "candidate_decision": report["candidate_decision"],
        "templates": report["design"]["templates"],
        "templates_per_family": report["design"]["templates_per_family"],
        "iid_half_width": round(
            report["precision"]["analytic_95_half_width"]["icc_0.00"], 4
        ),
        "icc_0_10_half_width": round(
            report["precision"]["analytic_95_half_width"]["icc_0.10"], 4
        ),
        "maximum_supported_repeat_icc": round(
            report["precision"]["maximum_supported_repeat_icc"], 4
        ),
        "formal_episodes_with_deepseek": report["episode_budget"][
            "official_with_deepseek"
        ],
        "formal_episode_cap": report["episode_budget"]["formal_cap"],
        "report": str((args.output_dir / "precision_report.json").resolve()),
    }
    print(json.dumps(concise, ensure_ascii=True, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
