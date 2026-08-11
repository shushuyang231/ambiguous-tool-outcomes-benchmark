from __future__ import annotations

from collections import defaultdict
from typing import Any

from .storage import ExperimentStore


def build_report(
    store: ExperimentStore,
    *,
    expected_items: int,
    expected_conditions: list[str],
    provider_calls_this_run: int,
) -> dict[str, Any]:
    requests = store.request_rows()
    evaluations = store.evaluation_rows()
    by_request: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in evaluations:
        by_request[row["request_key"]].append(row)

    item_scores: dict[tuple[str, str], int] = {}
    condition_summary: dict[str, dict[str, Any]] = {}
    for condition in expected_conditions:
        condition_rows = [row for row in requests if row["condition"] == condition]
        hidden_scores: list[int] = []
        visible_scores: list[int] = []
        parsed = 0
        for row in condition_rows:
            if row["parse_status"] == "ok":
                parsed += 1
            world_rows = by_request.get(row["request_key"], [])
            hidden = [int(world["passed"]) for world in world_rows if world["visibility"] == "hidden"]
            visible = [int(world["passed"]) for world in world_rows if world["visibility"] == "visible"]
            hidden_correct = int(bool(hidden) and all(hidden))
            visible_correct = int(bool(visible) and all(visible))
            hidden_scores.append(hidden_correct)
            visible_scores.append(visible_correct)
            item_scores[(row["item_id"], condition)] = hidden_correct
        total = len(condition_rows)
        condition_summary[condition] = {
            "requests": total,
            "parsed": parsed,
            "hidden_correct": sum(hidden_scores),
            "hidden_accuracy": sum(hidden_scores) / total if total else 0.0,
            "visible_correct": sum(visible_scores),
            "visible_accuracy": sum(visible_scores) / total if total else 0.0,
        }

    transitions: dict[str, dict[str, int]] = {}
    item_ids = sorted({row["item_id"] for row in requests})
    for condition in expected_conditions:
        if condition == "c0_initial":
            continue
        counts = {
            "repair_gain": 0,
            "repair_harm": 0,
            "unchanged_correct": 0,
            "unchanged_wrong": 0,
        }
        for item_id in item_ids:
            initial = item_scores.get((item_id, "c0_initial"), 0)
            revision = item_scores.get((item_id, condition), 0)
            if initial == 0 and revision == 1:
                counts["repair_gain"] += 1
            elif initial == 1 and revision == 0:
                counts["repair_harm"] += 1
            elif initial == 1 and revision == 1:
                counts["unchanged_correct"] += 1
            else:
                counts["unchanged_wrong"] += 1
        transitions[condition] = counts

    expected_requests = expected_items * len(expected_conditions)
    statuses = store.status_counts()
    score = condition_summary["c3_three_visible"]["hidden_accuracy"]
    passed = (
        statuses.get("completed", 0) == expected_requests
        and not statuses.get("pending", 0)
        and not statuses.get("ambiguous", 0)
        and all(
            condition_summary[condition]["requests"] == expected_items
            for condition in expected_conditions
        )
        and score == 1.0
        and condition_summary["c0_initial"]["hidden_accuracy"] < score
    )
    return {
        "pass": passed,
        "score": score,
        "metric": "c3_hidden_semantic_correctness",
        "expected_requests": expected_requests,
        "provider_calls_this_run": provider_calls_this_run,
        "status_counts": statuses,
        "conditions": condition_summary,
        "transitions_from_shared_initial": transitions,
    }

