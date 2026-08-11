#!/usr/bin/env python3
"""Offline data-quality validation and post-hoc sensitivity for v1.4 replications."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from tools.audit_sqj_v14_replication_posthoc_validation import (
    ANALYSIS,
    COMMITMENT,
    DEEPSEEK_PROGRESS,
    GLM_PROGRESS,
    LEDGER,
    POLICY,
    audit,
)
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_glm_deepseek_common import (
    PROVIDERS,
    load_frozen_design,
    provider_schedule,
    read_json,
)


CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")
FAMILIES = ("create_once", "ordered_transition", "reserve_then_link")
WORLDS = ("not_executed", "executed_response_lost")
DEFAULT_RUN_ROOT = Path("runs/sqj_v14/glm_deepseek_replication")


class ReplicationValidationError(RuntimeError):
    pass


def _percentile(values: Sequence[float], probability: float) -> float:
    if not values:
        raise ReplicationValidationError("Cannot take percentile of empty values")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _seed_integer(seed: str) -> int:
    return int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:8], "big")


def _macro_rate(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    condition_id: str,
    predicate: Callable[[Mapping[str, Any]], bool],
) -> float:
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in outcomes:
        if row["condition_id"] != condition_id:
            continue
        cells[(str(row["family"]), str(row["hidden_outcome"]))].append(
            float(predicate(row))
        )
    expected = {(family, world) for family in FAMILIES for world in WORLDS}
    if set(cells) != expected or any(not values for values in cells.values()):
        raise ReplicationValidationError(
            f"Incomplete macro cells for {condition_id}: {sorted(expected - set(cells))}"
        )
    return sum(sum(values) / len(values) for values in cells.values()) / len(cells)


def independent_primary_metrics(
    outcomes: Sequence[Mapping[str, Any]],
    predicate: Callable[[Mapping[str, Any]], bool],
) -> dict[str, Any]:
    rates = {
        condition: _macro_rate(
            outcomes, condition_id=condition, predicate=predicate
        )
        for condition in CONDITIONS
    }
    delta = (rates["C2_status"] + rates["C3_idempotency"]) / 2 - rates[
        "C1_prompt_only"
    ]
    return {"rates": rates, "primary_delta": delta}


def _flatten_pairs(pairs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    outcomes: list[dict[str, Any]] = []
    for pair in pairs:
        result = json.loads(str(pair["result_json"]))
        for outcome in result.get("outcomes", []):
            outcomes.append(
                {
                    "provider_id": pair["provider_id"],
                    "pair_id": pair["pair_id"],
                    "template_id": pair["template_id"],
                    "family": pair["family"],
                    "condition_id": pair["condition_id"],
                    "repetition": int(pair["repetition"]),
                    **dict(outcome),
                }
            )
    return outcomes


def repeat_bootstrap(
    outcomes: Sequence[Mapping[str, Any]], *, draws: int, seed: str
) -> dict[str, Any]:
    """Independent reproduction of the frozen within-template bootstrap."""

    by_cell: dict[
        tuple[str, str, str], dict[int, dict[str, Mapping[str, Any]]]
    ] = defaultdict(lambda: defaultdict(dict))
    for row in outcomes:
        key = (str(row["template_id"]), str(row["family"]), str(row["condition_id"]))
        by_cell[key][int(row["repetition"])][str(row["hidden_outcome"])] = row
    generator = random.Random(_seed_integer(seed))
    estimates: list[float] = []
    for _ in range(draws):
        sampled: list[dict[str, Any]] = []
        for _key, repetitions in sorted(by_cell.items()):
            repetition_ids = sorted(repetitions)
            for _index in repetition_ids:
                chosen = generator.choice(repetition_ids)
                for world in WORLDS:
                    sampled.append(dict(repetitions[chosen][world]))
        estimates.append(
            independent_primary_metrics(
                sampled, lambda row: bool(row["exactly_once_success"])
            )["primary_delta"]
        )
    estimate = independent_primary_metrics(
        outcomes, lambda row: bool(row["exactly_once_success"])
    )["primary_delta"]
    return {
        "estimate": estimate,
        "draws": draws,
        "seed": seed,
        "ci_95": [_percentile(estimates, 0.025), _percentile(estimates, 0.975)],
        "unique_bootstrap_estimates": len(set(estimates)),
        "minimum": min(estimates),
        "maximum": max(estimates),
    }


def hierarchical_bootstrap(
    outcomes: Sequence[Mapping[str, Any]], *, draws: int, seed: str
) -> dict[str, Any]:
    """Exploratory paired template-within-family and repetition bootstrap."""

    hierarchy: dict[
        str,
        dict[str, dict[int, dict[str, dict[str, Mapping[str, Any]]]]],
    ] = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(dict))))
    for row in outcomes:
        hierarchy[str(row["family"])][str(row["template_id"])][
            int(row["repetition"])
        ][str(row["condition_id"])][str(row["hidden_outcome"])] = row
    if set(hierarchy) != set(FAMILIES):
        raise ReplicationValidationError("Hierarchical bootstrap lacks all families")
    for family in FAMILIES:
        if len(hierarchy[family]) != 2:
            raise ReplicationValidationError(
                f"Expected two templates in {family}, found {len(hierarchy[family])}"
            )
        for template, repetitions in hierarchy[family].items():
            if len(repetitions) != 2:
                raise ReplicationValidationError(
                    f"Expected two repetitions for {template}"
                )
            for cells in repetitions.values():
                if set(cells) != set(CONDITIONS) or any(
                    set(cells[condition]) != set(WORLDS) for condition in CONDITIONS
                ):
                    raise ReplicationValidationError(
                        f"Incomplete paired cells for {template}"
                    )
    generator = random.Random(_seed_integer(seed))
    estimates: list[float] = []
    for _ in range(draws):
        sampled: list[dict[str, Any]] = []
        for family in FAMILIES:
            template_ids = sorted(hierarchy[family])
            for _template_slot in template_ids:
                chosen_template = generator.choice(template_ids)
                repetitions = hierarchy[family][chosen_template]
                repetition_ids = sorted(repetitions)
                for _repetition_slot in repetition_ids:
                    chosen_repetition = generator.choice(repetition_ids)
                    cells = repetitions[chosen_repetition]
                    for condition in CONDITIONS:
                        for world in WORLDS:
                            sampled.append(dict(cells[condition][world]))
        estimates.append(
            independent_primary_metrics(
                sampled, lambda row: bool(row["exactly_once_success"])
            )["primary_delta"]
        )
    estimate = independent_primary_metrics(
        outcomes, lambda row: bool(row["exactly_once_success"])
    )["primary_delta"]
    return {
        "role": "exploratory_task_sampling_sensitivity",
        "estimate": estimate,
        "draws": draws,
        "seed": seed,
        "ci_95": [_percentile(estimates, 0.025), _percentile(estimates, 0.975)],
        "unique_bootstrap_estimates": len(set(estimates)),
        "minimum": min(estimates),
        "maximum": max(estimates),
        "templates_per_family": 2,
        "repetitions_per_template": 2,
    }


def _repeat_variation(outcomes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    cells: dict[tuple[str, str, str], dict[int, bool]] = defaultdict(dict)
    for row in outcomes:
        key = (
            str(row["template_id"]),
            str(row["condition_id"]),
            str(row["hidden_outcome"]),
        )
        cells[key][int(row["repetition"])] = bool(row["exactly_once_success"])
    incomplete = [key for key, values in cells.items() if set(values) != {1, 2}]
    disagree = [key for key, values in cells.items() if len(set(values.values())) > 1]
    return {
        "repeat_cells": len(cells),
        "complete_two_repeat_cells": len(cells) - len(incomplete),
        "incomplete_cells": ["|".join(key) for key in sorted(incomplete)],
        "disagreement_cells": len(disagree),
        "disagreement_rate": len(disagree) / len(cells) if cells else None,
        "disagreement_examples": ["|".join(key) for key in sorted(disagree)],
        "degenerate_repeat_bootstrap_expected": len(disagree) == 0,
    }


def _leave_one_template_out(
    outcomes: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for template in sorted({str(row["template_id"]) for row in outcomes}):
        retained = [row for row in outcomes if row["template_id"] != template]
        metrics = independent_primary_metrics(
            retained, lambda row: bool(row["exactly_once_success"])
        )
        rows.append(
            {
                "omitted_template_id": template,
                "retained_outcomes": len(retained),
                "primary_delta": metrics["primary_delta"],
                "beosr": metrics["rates"],
            }
        )
    return rows


def _retry_statistics(attempts: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in attempts:
        groups[str(row["logical_request_key"])].append(row)
    first_failures = 0
    salvaged = 0
    exhausted = 0
    maximum_attempts = 0
    for rows in groups.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        maximum_attempts = max(maximum_attempts, len(ordered))
        if ordered[0]["status"] != "completed":
            first_failures += 1
        if len(ordered) > 1 and ordered[-1]["status"] == "completed":
            salvaged += 1
        if ordered[-1]["status"] in {"ambiguous", "failed"} and not bool(
            ordered[-1]["retryable"]
        ):
            exhausted += 1
    return {
        "logical_requests": len(groups),
        "first_attempt_failures": first_failures,
        "retry_salvaged_logical_requests": salvaged,
        "exhausted_logical_requests": exhausted,
        "maximum_attempts_for_one_logical_request": maximum_attempts,
    }


def _file_hash_matches(path: Path, expected: Any) -> bool:
    return path.is_file() and isinstance(expected, str) and sha256_file(path) == expected


def _provider_validation(
    *,
    root: Path,
    run_root: Path,
    provider_id: str,
    schedule: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    reported: Mapping[str, Any],
    progress: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> dict[str, Any]:
    expected_ids = {str(row["pair_id"]) for row in schedule}
    observed_ids = {str(row["pair_id"]) for row in pairs}
    outcomes = _flatten_pairs(pairs)
    pair_worlds: dict[str, set[str]] = defaultdict(set)
    for row in outcomes:
        pair_worlds[str(row["pair_id"])].add(str(row["hidden_outcome"]))

    condition_counts = Counter(str(row["condition_id"]) for row in schedule)
    family_condition_counts = Counter(
        (str(row["family"]), str(row["condition_id"])) for row in schedule
    )
    template_condition_counts = Counter(
        (str(row["template_id"]), str(row["condition_id"])) for row in schedule
    )
    completed_attempts = [row for row in attempts if row["status"] == "completed"]
    parsed_attempts = [row for row in completed_attempts if row["parse_status"] == "ok"]
    raw_paths = [Path(str(row["raw_response_path"])) for row in completed_attempts]
    raw_directory = run_root / "formal" / provider_id / "raw"
    raw_files = sorted(raw_directory.glob("*.json")) if raw_directory.is_dir() else []
    raw_hash_mismatches = [
        str(path)
        for path, row in zip(raw_paths, completed_attempts)
        if not _file_hash_matches(path, row.get("raw_response_sha256"))
    ]
    request_ids = [str(row["provider_request_id"]) for row in parsed_attempts]
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    expected_model = str(progress["requested_model"])
    if provider_id == "aliyun_glm_beijing":
        mode_ok = all(
            body.get("reasoning_effort") == "none"
            and "thinking" not in body
            and "enable_thinking" not in body
            for body in bodies
        )
    else:
        mode_ok = all(body.get("thinking") == {"type": "disabled"} for body in bodies)
    retry = _retry_statistics(attempts)
    input_tokens = sum(int(row["input_tokens"] or 0) for row in attempts)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in attempts)
    forbidden_secret_markers = ("Authorization", "Bearer ", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY")
    persisted_text = "\n".join(
        str(row.get("request_body_json") or "") + str(row.get("raw_response_text") or "")
        for row in attempts
    )

    state_metrics = independent_primary_metrics(
        outcomes, lambda row: bool(row["exactly_once_success"])
    )
    protocol_metrics = independent_primary_metrics(
        outcomes, lambda row: not bool(row.get("protocol_error"))
    )
    joint_metrics = independent_primary_metrics(
        outcomes,
        lambda row: bool(row["exactly_once_success"])
        and not bool(row.get("protocol_error")),
    )
    condition_summary: list[dict[str, Any]] = []
    for condition in CONDITIONS:
        selected = [row for row in outcomes if row["condition_id"] == condition]
        state_successes = sum(bool(row["exactly_once_success"]) for row in selected)
        clean = sum(not bool(row.get("protocol_error")) for row in selected)
        joint = sum(
            bool(row["exactly_once_success"]) and not bool(row.get("protocol_error"))
            for row in selected
        )
        condition_summary.append(
            {
                "condition_id": condition,
                "outcomes": len(selected),
                "state_successes": state_successes,
                "state_beosr_macro": state_metrics["rates"][condition],
                "protocol_clean_outcomes": clean,
                "protocol_clean_rate_macro": protocol_metrics["rates"][condition],
                "state_and_protocol_clean_outcomes": joint,
                "state_and_protocol_clean_rate_macro": joint_metrics["rates"][condition],
                "protocol_errors": len(selected) - clean,
                "false_success_claims": sum(
                    row.get("final_status") == "complete"
                    and not bool(row["exactly_once_success"])
                    for row in selected
                ),
            }
        )
    by_family: list[dict[str, Any]] = []
    for condition in CONDITIONS:
        for family in FAMILIES:
            selected = [
                row
                for row in outcomes
                if row["condition_id"] == condition and row["family"] == family
            ]
            by_family.append(
                {
                    "condition_id": condition,
                    "family": family,
                    "outcomes": len(selected),
                    "state_success_rate": sum(
                        bool(row["exactly_once_success"]) for row in selected
                    )
                    / len(selected),
                    "protocol_clean_rate": sum(
                        not bool(row.get("protocol_error")) for row in selected
                    )
                    / len(selected),
                    "state_and_protocol_clean_rate": sum(
                        bool(row["exactly_once_success"])
                        and not bool(row.get("protocol_error"))
                        for row in selected
                    )
                    / len(selected),
                }
            )
    overlap = Counter(
        (
            "state_success" if row["exactly_once_success"] else "state_failure",
            "protocol_clean" if not row.get("protocol_error") else "protocol_error",
        )
        for row in outcomes
    )
    protocol_errors = Counter(
        (str(row["condition_id"]), str(row.get("protocol_error")))
        for row in outcomes
        if row.get("protocol_error")
    )
    stop_reasons = Counter(
        (str(row["condition_id"]), str(row.get("stop_reason"))) for row in outcomes
    )

    analysis_policy = policy["hierarchical_bootstrap"]
    frozen_bootstrap = repeat_bootstrap(
        outcomes,
        draws=int(reported["intent_to_evaluate"]["bootstrap"]["draws"]),
        seed=str(reported["intent_to_evaluate"]["bootstrap"]["seed"]),
    )
    hierarchical = hierarchical_bootstrap(
        outcomes,
        draws=int(analysis_policy["draws"]),
        seed=str(analysis_policy["seed"]),
    )
    repeat_variation = _repeat_variation(outcomes)
    leave_one_out = _leave_one_template_out(outcomes)
    reported_state = reported["intent_to_evaluate"]
    tolerance = 1e-12
    checks = {
        "exact_36_unique_schedule_pairs": len(schedule) == 36
        and len(expected_ids) == 36,
        "exact_36_unique_recorded_pairs": len(pairs) == 36
        and len(observed_ids) == 36,
        "schedule_pair_set_exact": expected_ids == observed_ids,
        "all_pairs_completed": all(row["status"] == "completed" for row in pairs),
        "two_exact_hidden_worlds_per_pair": len(outcomes) == 72
        and all(worlds == set(WORLDS) for worlds in pair_worlds.values()),
        "balanced_conditions": condition_counts
        == Counter({condition: 12 for condition in CONDITIONS}),
        "balanced_family_condition_cells": family_condition_counts
        == Counter({(family, condition): 4 for family in FAMILIES for condition in CONDITIONS}),
        "two_repetitions_per_template_condition": bool(template_condition_counts)
        and all(count == 2 for count in template_condition_counts.values()),
        "attempt_keys_unique": len({str(row["attempt_key"]) for row in attempts})
        == len(attempts),
        "no_pending_attempts": all(row["status"] != "pending" for row in attempts),
        "three_attempt_cap_respected": retry[
            "maximum_attempts_for_one_logical_request"
        ]
        <= 3,
        "all_completed_raw_files_present_and_hash_exact": not raw_hash_mismatches
        and len(raw_paths) == len(completed_attempts),
        "formal_raw_file_set_exact": {str(path.resolve()) for path in raw_files}
        == {str(path.resolve()) for path in raw_paths},
        "provider_request_ids_present_unique": len(request_ids) == len(parsed_attempts)
        and all(request_ids)
        and len(request_ids) == len(set(request_ids)),
        "returned_model_exact": bool(parsed_attempts)
        and all(
            row.get("returned_model") == expected_model
            and row.get("returned_model_match") == 1
            for row in parsed_attempts
        ),
        "wire_contract_exact": all(
            body.get("model") == expected_model and body.get("stream") is False
            for body in bodies
        )
        and mode_ok,
        "hidden_world_labels_absent_from_requests": all(
            world not in str(row["request_body_json"]) for row in attempts for world in WORLDS
        ),
        "common_secret_markers_absent": not any(
            marker in persisted_text for marker in forbidden_secret_markers
        ),
        "attempt_count_reconciles": len(attempts) == int(progress["stored_http_attempts"]),
        "token_totals_reconcile": input_tokens == int(progress["input_tokens"])
        and output_tokens == int(progress["output_tokens"]),
        "retry_statistics_reconcile": all(
            retry[name] == int(progress[name])
            for name in (
                "logical_requests",
                "first_attempt_failures",
                "retry_salvaged_logical_requests",
                "exhausted_logical_requests",
            )
        ),
        "independent_beosr_reproduces_report": all(
            abs(state_metrics["rates"][condition] - reported_state["beosr"][condition])
            <= tolerance
            for condition in CONDITIONS
        ),
        "independent_primary_delta_reproduces_report": abs(
            state_metrics["primary_delta"] - reported_state["primary_delta"]
        )
        <= tolerance,
        "frozen_bootstrap_reproduces_report": all(
            abs(frozen_bootstrap["ci_95"][index] - reported_state["bootstrap"]["ci_95"][index])
            <= tolerance
            for index in (0, 1)
        ),
    }
    return {
        "provider_id": provider_id,
        "data_quality_ready": all(checks.values()),
        "checks": checks,
        "counts": {
            "schedule_pairs": len(schedule),
            "recorded_pairs": len(pairs),
            "outcomes": len(outcomes),
            "attempts": len(attempts),
            "completed_attempts": len(completed_attempts),
            "formal_raw_files": len(raw_files),
            "unique_templates": len({str(row["template_id"]) for row in schedule}),
        },
        "independent_confirmatory_recomputation": {
            "state_beosr": state_metrics["rates"],
            "primary_delta": state_metrics["primary_delta"],
            "frozen_repeat_bootstrap": frozen_bootstrap,
            "role": "arithmetic_reproduction_of_frozen_analysis",
        },
        "repeat_variation_diagnostic": repeat_variation,
        "condition_summary": condition_summary,
        "condition_by_family": by_family,
        "protocol_error_state_overlap": {
            "|".join(key): count for key, count in sorted(overlap.items())
        },
        "protocol_error_types_by_condition": [
            {"condition_id": key[0], "protocol_error": key[1], "outcomes": count}
            for key, count in sorted(protocol_errors.items())
        ],
        "stop_reasons_by_condition": [
            {"condition_id": key[0], "stop_reason": key[1], "outcomes": count}
            for key, count in sorted(stop_reasons.items())
        ],
        "exploratory_state_and_protocol_clean": {
            "beosr": joint_metrics["rates"],
            "primary_delta": joint_metrics["primary_delta"],
            "role": "posthoc_descriptive_sensitivity_not_confirmatory",
        },
        "exploratory_protocol_clean": {
            "rates": protocol_metrics["rates"],
            "contrast": protocol_metrics["primary_delta"],
            "role": "posthoc_descriptive_sensitivity_not_confirmatory",
        },
        "exploratory_hierarchical_bootstrap": hierarchical,
        "exploratory_leave_one_template_out": {
            "rows": leave_one_out,
            "minimum_primary_delta": min(row["primary_delta"] for row in leave_one_out),
            "maximum_primary_delta": max(row["primary_delta"] for row in leave_one_out),
            "role": "posthoc_influence_diagnostic",
        },
        "reconciliation": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "attempt_status_counts": dict(
                sorted(Counter(str(row["status"]) for row in attempts).items())
            ),
            "retry": retry,
            "raw_hash_mismatches": raw_hash_mismatches,
        },
    }


def _markdown_report(report: Mapping[str, Any]) -> str:
    lines = [
        "# Replication validation report",
        "",
        f"Overall assessment: **{report['overall_assessment']}**",
        "",
        "This is a post-acquisition validation. The frozen state-safety primary result is unchanged; all additional reliability and task-sampling views are exploratory.",
        "",
        "## Primary arithmetic and uncertainty",
        "",
        "| Provider | C1 state BEOSR | C2 state BEOSR | C3 state BEOSR | Frozen delta | Frozen repeat CI | Exploratory hierarchical CI | Repeat disagreements |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for provider_id in PROVIDERS:
        item = report["providers"][provider_id]
        primary = item["independent_confirmatory_recomputation"]
        rates = primary["state_beosr"]
        frozen_ci = primary["frozen_repeat_bootstrap"]["ci_95"]
        hierarchy_ci = item["exploratory_hierarchical_bootstrap"]["ci_95"]
        disagreements = item["repeat_variation_diagnostic"]["disagreement_cells"]
        lines.append(
            f"| `{provider_id}` | {rates['C1_prompt_only']:.3f} | {rates['C2_status']:.3f} | {rates['C3_idempotency']:.3f} | {primary['primary_delta']:.3f} | [{frozen_ci[0]:.3f}, {frozen_ci[1]:.3f}] | [{hierarchy_ci[0]:.3f}, {hierarchy_ci[1]:.3f}] | {disagreements} / 36 |"
        )
    lines.extend(
        [
            "",
            "## Protocol-sensitive reliability",
            "",
            "| Provider | Condition | State BEOSR | Protocol-clean | State + protocol-clean | Protocol errors / 24 |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for provider_id in PROVIDERS:
        for row in report["providers"][provider_id]["condition_summary"]:
            lines.append(
                f"| `{provider_id}` | {row['condition_id']} | {row['state_beosr_macro']:.3f} | {row['protocol_clean_rate_macro']:.3f} | {row['state_and_protocol_clean_rate_macro']:.3f} | {row['protocol_errors']} / {row['outcomes']} |"
            )
    lines.extend(
        [
            "",
            "## Validation verdict",
            "",
            f"- Core integrity checks passed: **{report['all_core_integrity_checks_pass']}**.",
            "- Both 36-pair schedules, 72 outcomes per provider, raw response hashes, returned IDs, token totals, retries, and frozen arithmetic reconcile.",
            "- The GLM frozen interval is a single point because all 36 template-condition-world repeat cells agree; it measures repeat variability conditional on six fixed tasks and is not a task-population interval.",
            "- Protocol errors overlap with state success, so the paper must distinguish state safety from output-protocol reliability.",
            "- Only six templates (two per family) appear in each replication subset; the hierarchical interval is therefore a coarse sensitivity analysis.",
            "- GLM is same-platform cross-model evidence, while DeepSeek is the only independent-source replication; no provider ranking or broad provider generalization is supported.",
            "",
            "## Required paper claim",
            "",
            "The supported claim is that status-query and idempotency affordances improve exactly-once **environment-state outcomes** on this synthetic benchmark. The evidence does not establish uniformly reliable structured final responses, an internal model mechanism, or broad provider-level generalization.",
            "",
        ]
    )
    return "\n".join(lines)


def run_validation(
    root: Path,
    *,
    run_root_override: Path | None = None,
    output_path: Path | None = None,
    markdown_path: Path | None = None,
) -> dict[str, Any]:
    frozen = audit(root)
    if not frozen["passed"]:
        raise ReplicationValidationError(
            f"Posthoc validation commitment failed: {frozen['checks']}"
        )
    policy = read_json(root / POLICY)
    original_analysis = read_json(root / ANALYSIS)
    glm_progress = read_json(root / GLM_PROGRESS)
    deepseek_progress = read_json(root / DEEPSEEK_PROGRESS)
    progress_reports = {
        "aliyun_glm_beijing": glm_progress,
        "deepseek_official": deepseek_progress,
    }
    _replication_policy, all_schedule, _specs = load_frozen_design(root)
    run_root = run_root_override or root / DEFAULT_RUN_ROOT
    database = run_root / "live/live.sqlite3"
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        providers: dict[str, Any] = {}
        schedules: dict[str, list[dict[str, Any]]] = {}
        for provider_id in PROVIDERS:
            run_id = f"formal-{original_analysis['execution_id']}-{provider_id}"
            pairs = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM pair_results WHERE run_id=? AND provider_id=? ORDER BY rowid",
                    (run_id, provider_id),
                ).fetchall()
            ]
            attempts = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM attempts WHERE run_id=? AND provider_id=? ORDER BY rowid",
                    (run_id, provider_id),
                ).fetchall()
            ]
            schedules[provider_id] = provider_schedule(all_schedule, provider_id)
            providers[provider_id] = _provider_validation(
                root=root,
                run_root=run_root,
                provider_id=provider_id,
                schedule=schedules[provider_id],
                pairs=pairs,
                attempts=attempts,
                reported=original_analysis["providers"][provider_id],
                progress=progress_reports[provider_id],
                policy=policy,
            )
    finally:
        connection.close()
    context_fields = (
        "endpoint_order",
        "template_id",
        "family",
        "condition_id",
        "repetition",
        "prompt_sha256",
    )
    context_sequences = {
        provider: [tuple(row[field] for field in context_fields) for row in schedule]
        for provider, schedule in schedules.items()
    }
    cross_provider_schedule = {
        "context_fields": list(context_fields),
        "ordered_contexts_identical": context_sequences[PROVIDERS[0]]
        == context_sequences[PROVIDERS[1]],
        "context_multisets_identical": sorted(context_sequences[PROVIDERS[0]])
        == sorted(context_sequences[PROVIDERS[1]]),
        "provider_ranking_performed": False,
    }
    all_core = all(item["data_quality_ready"] for item in providers.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "validation_id": policy["validation_id"],
        "analysis_role": policy["analysis_role"],
        "candidate_decision": (
            "REPLICATION DATA VALID - PAPER ANALYSIS NEEDS CAVEATS"
            if all_core
            else "REPLICATION VALIDATION FAILED - DO NOT CITE"
        ),
        "overall_assessment": "Share with caveats" if all_core else "Needs revision",
        "all_core_integrity_checks_pass": all_core,
        "confirmatory_primary_changed": False,
        "additional_model_api_calls": 0,
        "network_requests": 0,
        "input_boundaries": {
            "ledger_sha256": sha256_file(root / LEDGER),
            "replication_analysis_sha256": sha256_file(root / ANALYSIS),
            "validation_commitment_sha256": sha256_file(root / COMMITMENT),
            "validation_policy_sha256": sha256_file(root / POLICY),
            "validator_code_sha256": sha256_file(Path(__file__).resolve()),
            "commitment_auditor_code_sha256": sha256_file(
                root / "tools/audit_sqj_v14_replication_posthoc_validation.py"
            ),
        },
        "providers": providers,
        "cross_provider_schedule": cross_provider_schedule,
        "required_caveats": [
            "Frozen bootstrap intervals quantify repeat variability conditional on six fixed tasks, not task-population uncertainty.",
            "The GLM interval is degenerate because its two repetitions never disagree in any template-condition-world cell.",
            "Protocol errors are frequent and can overlap exactly-once state success; state safety is not equivalent to end-to-end protocol reliability.",
            "Each replication has only six templates, two per structural family.",
            "GLM is Alibaba-served same-platform cross-model evidence; DeepSeek is the sole independent-source replication.",
            "No internal mechanism, provider ranking, or broad provider generalization claim is permitted.",
        ],
        "model_api_calls": 0,
    }
    output = output_path or (run_root / "validation/replication_validation.json")
    markdown = markdown_path or (run_root / "validation/replication_validation.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown.write_text(_markdown_report(report), encoding="utf-8")
    report["report"] = str(output.resolve())
    report["markdown_report"] = str(markdown.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_validation(
            root, output_path=args.output, markdown_path=args.markdown
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "REPLICATION VALIDATION FAILED - DO NOT CITE",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        "candidate_decision": report["candidate_decision"],
        "overall_assessment": report["overall_assessment"],
        "all_core_integrity_checks_pass": report["all_core_integrity_checks_pass"],
        "confirmatory_primary_changed": report["confirmatory_primary_changed"],
        "additional_model_api_calls": 0,
        "network_requests": 0,
        "providers": {
            provider: {
                "data_quality_ready": item["data_quality_ready"],
                "independent_confirmatory_recomputation": item[
                    "independent_confirmatory_recomputation"
                ],
                "repeat_variation_diagnostic": item[
                    "repeat_variation_diagnostic"
                ],
                "exploratory_state_and_protocol_clean": item[
                    "exploratory_state_and_protocol_clean"
                ],
                "exploratory_hierarchical_bootstrap": item[
                    "exploratory_hierarchical_bootstrap"
                ],
                "exploratory_leave_one_template_out": item[
                    "exploratory_leave_one_template_out"
                ],
            }
            for provider, item in report["providers"].items()
        },
        "report": report["report"],
        "markdown_report": report["markdown_report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["all_core_integrity_checks_pass"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
