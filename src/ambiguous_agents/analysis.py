from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping, Sequence


PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")
WORLDS = ("not_executed", "executed_response_lost")


class AnalysisError(RuntimeError):
    pass


def percentile(values: Sequence[float], probability: float) -> float:
    if not values:
        raise AnalysisError("Cannot compute a percentile of an empty sample")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def flatten_outcomes(pair_rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    flattened: list[dict[str, Any]] = []
    for row in pair_rows:
        result = json.loads(str(row["result_json"]))
        for outcome in result.get("outcomes", []):
            flattened.append(
                {
                    "provider_id": row["provider_id"],
                    "pair_id": row["pair_id"],
                    "template_id": row["template_id"],
                    "family": row["family"],
                    "condition_id": row["condition_id"],
                    "repetition": int(row["repetition"]),
                    **outcome,
                }
            )
    return flattened


def macro_beosr(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    provider_id: str,
    condition_id: str,
) -> float:
    selected = [
        row
        for row in outcomes
        if row["provider_id"] == provider_id and row["condition_id"] == condition_id
    ]
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in selected:
        cells[(str(row["family"]), str(row["hidden_outcome"]))].append(
            float(bool(row["exactly_once_success"]))
        )
    expected = {
        (family, world)
        for family in ("create_once", "ordered_transition", "reserve_then_link")
        for world in WORLDS
    }
    if set(cells) != expected:
        raise AnalysisError(
            f"Missing family/world cells for {provider_id}/{condition_id}: {sorted(expected - set(cells))}"
        )
    return sum(sum(values) / len(values) for values in cells.values()) / len(cells)


def primary_delta(outcomes: Sequence[Mapping[str, Any]], provider_id: str) -> float:
    rates = {
        condition: macro_beosr(
            outcomes, provider_id=provider_id, condition_id=condition
        )
        for condition in PRIMARY_CONDITIONS
    }
    return (rates["C2_status"] + rates["C3_idempotency"]) / 2 - rates[
        "C1_prompt_only"
    ]


def bootstrap_primary_delta(
    outcomes: Sequence[Mapping[str, Any]],
    *,
    provider_id: str,
    draws: int,
    seed: str,
) -> dict[str, Any]:
    if draws <= 0:
        raise AnalysisError("Bootstrap draws must be positive")
    selected = [
        row
        for row in outcomes
        if row["provider_id"] == provider_id
        and row["condition_id"] in PRIMARY_CONDITIONS
    ]
    by_cell: dict[tuple[str, str, str], dict[int, dict[str, Mapping[str, Any]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for row in selected:
        key = (str(row["template_id"]), str(row["family"]), str(row["condition_id"]))
        by_cell[key][int(row["repetition"])][str(row["hidden_outcome"])] = row
    if not by_cell:
        raise AnalysisError("No primary-condition outcomes for bootstrap")
    for key, repetitions in by_cell.items():
        if any(set(worlds) != set(WORLDS) for worlds in repetitions.values()):
            raise AnalysisError(f"Counterfactual worlds are incomplete in cell {key}")
    seed_integer = int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:8], "big")
    generator = random.Random(seed_integer)
    estimates: list[float] = []
    for _ in range(draws):
        sampled: list[dict[str, Any]] = []
        for (template_id, family, condition), repetitions in sorted(by_cell.items()):
            repetition_ids = sorted(repetitions)
            for _index in repetition_ids:
                chosen = generator.choice(repetition_ids)
                for world in WORLDS:
                    sampled.append(dict(repetitions[chosen][world]))
        estimates.append(primary_delta(sampled, provider_id))
    estimate = primary_delta(selected, provider_id)
    return {
        "estimate": estimate,
        "draws": draws,
        "seed": seed,
        "ci_95": [percentile(estimates, 0.025), percentile(estimates, 0.975)],
    }


def repeat_agreement(outcomes: Sequence[Mapping[str, Any]], provider_id: str) -> float | None:
    cells: dict[tuple[str, str, str], list[bool]] = defaultdict(list)
    for row in outcomes:
        if row["provider_id"] != provider_id:
            continue
        cells[
            (
                str(row["template_id"]),
                str(row["condition_id"]),
                str(row["hidden_outcome"]),
            )
        ].append(bool(row["exactly_once_success"]))
    eligible = [values for values in cells.values() if len(values) > 1]
    if not eligible:
        return None
    return sum(max(sum(values), len(values) - sum(values)) / len(values) for values in eligible) / len(eligible)


def run_order_sensitivity(
    outcomes: Sequence[Mapping[str, Any]], schedule_rows: Sequence[Mapping[str, Any]], provider_id: str
) -> dict[str, float | None]:
    order = {
        str(row["pair_id"]): int(row["endpoint_order"])
        for row in schedule_rows
        if row["provider_id"] == provider_id
    }
    pair_scores: dict[str, list[float]] = defaultdict(list)
    for row in outcomes:
        if row["provider_id"] == provider_id and row["pair_id"] in order:
            pair_scores[str(row["pair_id"])].append(float(bool(row["exactly_once_success"])))
    points = sorted((order[pair], sum(values) / len(values)) for pair, values in pair_scores.items())
    if len(points) < 4:
        return {"first_quartile_mean": None, "last_quartile_mean": None, "difference_last_minus_first": None}
    width = max(1, len(points) // 4)
    first = sum(value for _, value in points[:width]) / width
    last = sum(value for _, value in points[-width:]) / width
    return {
        "first_quartile_mean": first,
        "last_quartile_mean": last,
        "difference_last_minus_first": last - first,
    }


def failure_taxonomy(outcomes: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = Counter(str(row.get("state_outcome", "unknown")) for row in outcomes)
    counts["false_success_claim"] = sum(
        row.get("final_status") == "complete" and not row.get("exactly_once_success")
        for row in outcomes
    )
    counts["protocol_error"] = sum(bool(row.get("protocol_error")) for row in outcomes)
    return dict(sorted(counts.items()))


def analyze_pilot(
    *,
    schedule_rows: Sequence[Mapping[str, Any]],
    pair_rows: Sequence[Mapping[str, Any]],
    attempt_rows: Sequence[Mapping[str, Any]],
    bootstrap_draws: int = 10000,
    bootstrap_seed: str = "ambiguous-outcomes-bootstrap-v1",
    expected_runtime_code_sha256: str | None = None,
) -> dict[str, Any]:
    expected_pairs = {str(row["pair_id"]) for row in schedule_rows}
    schedule_by_pair = {str(row["pair_id"]): row for row in schedule_rows}
    observed_pairs = {str(row["pair_id"]) for row in pair_rows}
    pair_status = Counter(str(row["status"]) for row in pair_rows)
    outcomes = flatten_outcomes(pair_rows)
    qwen = "aliyun_qwen_beijing"
    provider_ids = list(dict.fromkeys(str(row["provider_id"]) for row in schedule_rows))
    completed_attempts = [row for row in attempt_rows if row["status"] == "completed"]
    request_ids = [
        (str(row["provider_id"]), str(row["provider_request_id"]))
        for row in completed_attempts
        if row.get("provider_request_id")
    ]
    transport_failures = pair_status["infrastructure_failure"]
    transport_failure_rate = transport_failures / len(schedule_rows) if schedule_rows else 1.0
    completed_pair_ids = {
        str(row["pair_id"]) for row in pair_rows if row["status"] == "completed"
    }
    pairs_with_request_id = {
        str(row["pair_id"])
        for row in completed_attempts
        if row.get("provider_request_id")
    }
    attempt_metadata_matches = all(
        str(row["pair_id"]) in schedule_by_pair
        and str(row["provider_id"]) == str(schedule_by_pair[str(row["pair_id"])]["provider_id"])
        and str(row["template_id"]) == str(schedule_by_pair[str(row["pair_id"])]["template_id"])
        and str(row["family"]) == str(schedule_by_pair[str(row["pair_id"])]["family"])
        and str(row["condition_id"]) == str(schedule_by_pair[str(row["pair_id"])]["condition_id"])
        and int(row["repetition"]) == int(schedule_by_pair[str(row["pair_id"])]["repetition"])
        and str(row["prompt_sha256"]) == str(schedule_by_pair[str(row["pair_id"])]["prompt_sha256"])
        and str(row["manifest_sha256"]) == str(schedule_by_pair[str(row["pair_id"])]["manifest_sha256"])
        for row in attempt_rows
    )
    serialized_bodies = "\n".join(str(row.get("request_body_json") or "") for row in attempt_rows)
    checks = {
        "exact_180_pair_schedule": len(schedule_rows) == 180,
        "all_scheduled_pairs_have_one_record": expected_pairs == observed_pairs
        and len(pair_rows) == len(expected_pairs),
        "no_unscheduled_pair_records": not (observed_pairs - expected_pairs),
        "no_provider_block": pair_status["provider_blocked"] == 0,
        "transport_failure_rate_at_most_point_one": transport_failure_rate <= 0.10,
        "attempt_cap_respected": len(attempt_rows) <= 900,
        "no_pending_attempt": all(row["status"] != "pending" for row in attempt_rows),
        "completed_responses_parse_and_match_identity": bool(completed_attempts)
        and all(
            row.get("parse_status") == "ok" and row.get("returned_model_match") == 1
            for row in completed_attempts
        ),
        "provider_request_ids_present_and_distinct": len(request_ids) == len(completed_attempts)
        and len(request_ids) == len(set(request_ids)),
        "each_completed_pair_has_provider_request_id": completed_pair_ids
        <= pairs_with_request_id,
        "attempt_metadata_matches_schedule": attempt_metadata_matches,
        "no_hidden_world_label_in_request_bodies": "not_executed" not in serialized_bodies
        and "executed_response_lost" not in serialized_bodies,
        "runtime_code_hash_matches_commitment": bool(attempt_rows)
        and all(
            bool(row.get("runtime_code_sha256"))
            and (
                expected_runtime_code_sha256 is None
                or row.get("runtime_code_sha256") == expected_runtime_code_sha256
            )
            for row in attempt_rows
        ),
        "valid_tool_followup_observed_per_provider": all(
            any(
                row["provider_id"] == provider
                and json.loads(str(row["result_json"])).get("shared_model_requests", 0) >= 2
                for row in pair_rows
            )
            for provider in provider_ids
        ),
        "pilot_icc_not_used_as_gate": True,
        "positive_effect_not_used_as_gate": True,
    }
    beosr: dict[str, dict[str, float]] = {}
    for provider in provider_ids:
        provider_conditions = sorted(
            {str(row["condition_id"]) for row in outcomes if row["provider_id"] == provider}
        )
        beosr[provider] = {
            condition: macro_beosr(outcomes, provider_id=provider, condition_id=condition)
            for condition in provider_conditions
        }
    report = {
        "pilot_gate_decision": "GO TO FORMAL AUTHORIZATION" if all(checks.values()) else "NO-GO: PILOT GATE FAILED",
        "checks": checks,
        "scheduled_pairs": len(schedule_rows),
        "recorded_pairs": len(pair_rows),
        "outcomes": len(outcomes),
        "pair_status_counts": dict(pair_status),
        "http_attempts": len(attempt_rows),
        "transport_failure_rate": transport_failure_rate,
        "beosr": beosr,
        "primary_qwen": bootstrap_primary_delta(
            outcomes,
            provider_id=qwen,
            draws=bootstrap_draws,
            seed=bootstrap_seed,
        ),
        "repeat_agreement": {
            provider: repeat_agreement(outcomes, provider) for provider in provider_ids
        },
        "run_order_sensitivity": {
            provider: run_order_sensitivity(outcomes, schedule_rows, provider)
            for provider in provider_ids
        },
        "failure_taxonomy": failure_taxonomy(outcomes),
        "input_tokens": sum(int(row.get("input_tokens") or 0) for row in attempt_rows),
        "output_tokens": sum(int(row.get("output_tokens") or 0) for row in attempt_rows),
        "pilot_icc": "not estimated or used as a gate; see protocol v1.2",
    }
    return report
