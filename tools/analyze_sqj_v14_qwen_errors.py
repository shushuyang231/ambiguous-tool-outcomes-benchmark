#!/usr/bin/env python3
"""Exploratory, fully enumerated Qwen error analysis for SQJ v1.4."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from ambiguous_agents.live_runtime_protocol_v14 import protocol_violation_attempts
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14
from tools.analyze_sqj_v14_qwen_final_missingness import (
    COMMITMENT as FINAL_COMMITMENT,
    DATABASE,
    POLICY as FINAL_POLICY,
    final_retry_boundary_snapshot,
    verify_final_retry_boundary,
)
from tools.audit_sqj_v14_append_only_test_amendment import audit as audit_test_amendment
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import (
    SCHEDULE,
    _json,
    _rows,
    historic_protocol_observation,
)


POLICY = Path("configs/qwen_error_analysis_policy_v1_4.json")
PROTOCOL_POLICY = Path("configs/qwen_formal_protocol_correction_policy_v1_4.json")
CONFIRMATORY_REPORT = Path("runs/sqj_v14/final/qwen_confirmatory_analysis.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_error_analysis.json")
OUTPUT = Path("runs/sqj_v14/final/qwen_error_analysis.json")
CELL_CSV = Path("runs/sqj_v14/final/qwen_condition_family_summary.csv")
FAILURE_JSONL = Path("runs/sqj_v14/final/qwen_deterministic_failure_examples.jsonl")
APPEND_ONLY_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_append_only_test_amendment.json"
)


class ErrorAnalysisError(RuntimeError):
    pass


def audit_error_commitment(root: Path) -> dict[str, Any]:
    value = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    final_policy = _json(root / FINAL_POLICY)
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    parent = audit_test_amendment(root)
    ledger = InferenceRetryLedgerV14(root / DATABASE)
    try:
        boundary = final_retry_boundary_snapshot(ledger, final_policy)
        verify_final_retry_boundary(boundary, final_policy)
        boundary_exact = (
            boundary["pair_canonical_sha256"]
            == policy["data_boundary"]["pair_canonical_sha256"]
            and boundary["attempt_canonical_sha256"]
            == policy["data_boundary"]["attempt_canonical_sha256"]
        )
    except Exception:
        boundary = {}
        boundary_exact = False
    finally:
        ledger.close()
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "analysis_id_exact": value.get("analysis_id") == policy.get("analysis_id"),
        "exploratory_role": value.get("analysis_role")
        == "exploratory_descriptive_error_analysis",
        "confirmatory_report_exact": value.get("confirmatory_report_sha256")
        == sha256_file(root / CONFIRMATORY_REPORT),
        "final_parent_hash_exact": value.get(
            "parent_final_missingness_commitment_sha256"
        )
        == policy.get("parent_final_missingness_commitment_sha256")
        == sha256_file(root / FINAL_COMMITMENT),
        "append_only_parent_hash_exact": value.get(
            "parent_append_only_test_commitment_sha256"
        )
        == policy.get("parent_append_only_test_commitment_sha256")
        == sha256_file(root / APPEND_ONLY_COMMITMENT),
        "append_only_parent_audit_passes": parent["passed"],
        "final_data_boundary_exact": boundary_exact,
        "all_tables_required": value.get("all_planned_tables_must_be_reported")
        is True,
        "no_subgroup_p_values": value.get("subgroup_p_values_permitted") is False,
        "no_api": value.get("no_model_api_calls") is True,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": file_checks,
        "final_boundary": boundary,
    }


def _mean(values: list[float]) -> float | None:
    return None if not values else sum(values) / len(values)


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    successes = sum(bool(row["exactly_once_success"]) for row in rows)
    return {
        "outcomes": len(rows),
        "exactly_once_successes": successes,
        "beosr": successes / len(rows) if rows else None,
        "state_outcomes": dict(sorted(Counter(str(row["state_outcome"]) for row in rows).items())),
        "false_success_claims": sum(
            row.get("final_status") == "complete"
            and not row.get("exactly_once_success")
            for row in rows
        ),
        "protocol_errors": sum(bool(row.get("protocol_error")) for row in rows),
        "status_query_utilization": _mean(
            [float(int(row.get("status_queries", 0) > 0)) for row in rows]
        ),
        "mean_status_queries": _mean(
            [float(row.get("status_queries", 0)) for row in rows]
        ),
        "mean_recovery_action_calls": _mean(
            [float(max(int(row.get("action_calls", 0)) - 1, 0)) for row in rows]
        ),
        "mean_deduplicated_calls": _mean(
            [float(row.get("deduplicated_calls", 0)) for row in rows]
        ),
        "mean_model_turns": _mean(
            [float(row.get("model_turns", 0)) for row in rows]
        ),
    }


def _nested_summary(
    outcomes: list[dict[str, Any]], keys: tuple[str, ...]
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in outcomes:
        groups[tuple(str(row[key]) for key in keys)].append(row)
    values = []
    for group_key, rows in sorted(groups.items()):
        values.append({**dict(zip(keys, group_key, strict=True)), **_summary(rows)})
    return values


def _repeat_agreement_by_condition(outcomes: list[dict[str, Any]]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    conditions = sorted({str(row["condition_id"]) for row in outcomes})
    for condition in conditions:
        groups: dict[tuple[str, str], list[bool]] = defaultdict(list)
        for row in outcomes:
            if row["condition_id"] == condition:
                groups[(str(row["template_id"]), str(row["hidden_outcome"]))].append(
                    bool(row["exactly_once_success"])
                )
        eligible = [values for values in groups.values() if len(values) > 1]
        result[condition] = (
            None
            if not eligible
            else sum(
                max(sum(values), len(values) - sum(values)) / len(values)
                for values in eligible
            )
            / len(eligible)
        )
    return result


def _quartiles_by_condition(
    outcomes: list[dict[str, Any]], order: Mapping[str, int]
) -> dict[str, list[dict[str, Any]]]:
    pair_scores: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in outcomes:
        pair_scores[(str(row["condition_id"]), str(row["pair_id"]))].append(
            float(bool(row["exactly_once_success"]))
        )
    by_condition: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for (condition, pair_id), values in pair_scores.items():
        by_condition[condition].append((order[pair_id], sum(values) / len(values)))
    report: dict[str, list[dict[str, Any]]] = {}
    for condition, points in sorted(by_condition.items()):
        points.sort()
        n = len(points)
        quartiles = []
        for index in range(4):
            start = (index * n) // 4
            end = ((index + 1) * n) // 4
            selected = points[start:end]
            quartiles.append(
                {
                    "quartile": index + 1,
                    "pairs": len(selected),
                    "mean_pair_beosr": _mean([value for _, value in selected]),
                    "endpoint_order_min": selected[0][0] if selected else None,
                    "endpoint_order_max": selected[-1][0] if selected else None,
                }
            )
        report[condition] = quartiles
    return report


def _load_rows(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    audit = audit_test_amendment(root)
    if not audit["passed"]:
        raise ErrorAnalysisError(f"Parent audit failed: {audit['checks']}")
    policy = _json(root / POLICY)
    final_policy = _json(root / FINAL_POLICY)
    protocol_policy = _json(root / PROTOCOL_POLICY)
    schedule = [
        row
        for row in _rows(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    schedule_by_id = {str(row["pair_id"]): row for row in schedule}
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    spec = load_provider_specs_v14(
        root / "configs/provider_plan_sqj_v1_4.json"
    )[policy["provider_id"]]
    ledger = InferenceRetryLedgerV14(root / DATABASE)
    try:
        pairs = ledger.pair_rows()
        attempts = [
            row
            for row in ledger.rows()
            if row["run_id"]
            in {final_policy["source_run_id"], final_policy["retry_run_id"]}
        ]
        source = [
            row
            for row in pairs
            if row["run_id"] == final_policy["source_run_id"]
            and row["status"] == "completed"
        ]
        retry = [
            row for row in pairs if row["run_id"] == final_policy["retry_run_id"]
        ]
        violations = protocol_violation_attempts(
            ledger, spec=spec, run_id=str(final_policy["retry_run_id"])
        )
        historic = historic_protocol_observation(
            root=root,
            ledger=ledger,
            policy=protocol_policy,
            spec=spec,
            templates=templates,
            schedule_by_id=schedule_by_id,
        )
    finally:
        ledger.close()
    violation_ids = {str(row["pair_id"]) for row, _ in violations}
    retry_completed = [row for row in retry if row["status"] == "completed"]
    retry_infrastructure = [
        row for row in retry if row["status"] == "infrastructure_failure"
    ]
    recognized = [
        row
        for row in retry
        if row["status"] == "provider_blocked"
        and str(row["pair_id"]) in violation_ids
    ]
    if len(recognized) != 1:
        raise ErrorAnalysisError("Historic protocol violation did not reconcile")
    historic_row = dict(historic["pair"])
    historic_row["status"] = "completed"
    historic_row["result_json"] = json.dumps(
        historic["derived_result"], ensure_ascii=False, sort_keys=True
    )
    intent_rows = source + retry_completed + [historic_row] + retry_infrastructure
    if len(intent_rows) != 756 or len({row["pair_id"] for row in intent_rows}) != 756:
        raise ErrorAnalysisError("Intent-to-evaluate rows do not reconcile to 756")
    return intent_rows, schedule, attempts


def run_analysis(
    root: Path,
    *,
    output_path: Path | None = None,
    cell_csv_path: Path | None = None,
    failure_jsonl_path: Path | None = None,
) -> dict[str, Any]:
    policy = _json(root / POLICY)
    commitment = audit_error_commitment(root)
    if not commitment["passed"]:
        raise ErrorAnalysisError(f"Error-analysis commitment failed: {commitment['checks']}")
    if sha256_file(root / CONFIRMATORY_REPORT) != policy["confirmatory_report_sha256"]:
        raise ErrorAnalysisError("Confirmatory report hash mismatch")
    pair_rows, schedule, attempts = _load_rows(root)
    order = {str(row["pair_id"]): int(row["endpoint_order"]) for row in schedule}
    outcomes: list[dict[str, Any]] = []
    for pair in pair_rows:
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
                    "endpoint_order": order[str(pair["pair_id"])],
                    **outcome,
                }
            )
    if len(outcomes) != 1512:
        raise ErrorAnalysisError("Expected exactly 1,512 intent outcomes")

    condition_summary = _nested_summary(outcomes, ("condition_id",))
    condition_family = _nested_summary(outcomes, ("condition_id", "family"))
    condition_world = _nested_summary(outcomes, ("condition_id", "hidden_outcome"))
    failure_state = _nested_summary(
        [row for row in outcomes if not row["exactly_once_success"]],
        ("condition_id", "family", "state_outcome"),
    )
    false_success = _nested_summary(
        [
            row
            for row in outcomes
            if row.get("final_status") == "complete"
            and not row.get("exactly_once_success")
        ],
        ("condition_id", "family", "state_outcome"),
    )

    family_contrasts: dict[str, Any] = {}
    for family in ("create_once", "ordered_transition", "reserve_then_link"):
        selected = [row for row in outcomes if row["family"] == family]
        rates = {
            condition: _summary(
                [row for row in selected if row["condition_id"] == condition]
            )["beosr"]
            for condition in ("C1_prompt_only", "C2_status", "C3_idempotency")
        }
        family_contrasts[family] = {
            "beosr": rates,
            "primary_delta": (rates["C2_status"] + rates["C3_idempotency"]) / 2
            - rates["C1_prompt_only"],
            "status_minus_prompt": rates["C2_status"] - rates["C1_prompt_only"],
            "idempotency_minus_prompt": rates["C3_idempotency"]
            - rates["C1_prompt_only"],
        }

    c2 = [row for row in outcomes if row["condition_id"] == "C2_status"]
    c2_failures = [row for row in c2 if not row["exactly_once_success"]]
    c3 = [row for row in outcomes if row["condition_id"] == "C3_idempotency"]
    c1 = [row for row in outcomes if row["condition_id"] == "C1_prompt_only"]
    c1_pairs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in c1:
        c1_pairs[str(row["pair_id"])].append(row)
    c1_successes_per_pair = Counter(
        sum(bool(row["exactly_once_success"]) for row in rows)
        for rows in c1_pairs.values()
    )

    protocol_cases = [
        {
            "endpoint_order": row["endpoint_order"],
            "pair_id": row["pair_id"],
            "condition_id": row["condition_id"],
            "family": row["family"],
            "hidden_outcome": row["hidden_outcome"],
            "protocol_error": row["protocol_error"],
            "state_outcome": row["state_outcome"],
            "exactly_once_success": row["exactly_once_success"],
        }
        for row in outcomes
        if row.get("protocol_error")
    ]
    failures_by_state: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in outcomes:
        if not row["exactly_once_success"]:
            failures_by_state[str(row["state_outcome"])].append(row)
    deterministic_examples: list[dict[str, Any]] = []
    limit = int(policy["failure_example_selection"]["maximum_examples_per_state_outcome"])
    for state, rows in sorted(failures_by_state.items()):
        rows.sort(
            key=lambda row: (
                int(row["endpoint_order"]),
                str(row["pair_id"]),
                str(row["hidden_outcome"]),
            )
        )
        for row in rows[:limit]:
            deterministic_examples.append(
                {
                    "state_outcome": state,
                    "endpoint_order": row["endpoint_order"],
                    "pair_id": row["pair_id"],
                    "template_id": row["template_id"],
                    "condition_id": row["condition_id"],
                    "family": row["family"],
                    "repetition": row["repetition"],
                    "hidden_outcome": row["hidden_outcome"],
                    "stop_reason": row.get("stop_reason"),
                    "protocol_error": row.get("protocol_error"),
                    "final_status": row.get("final_status"),
                    "status_queries": row.get("status_queries"),
                    "recovery_action_calls": max(int(row.get("action_calls", 0)) - 1, 0),
                    "deduplicated_calls": row.get("deduplicated_calls"),
                }
            )

    condition_by_id = {row["condition_id"]: row for row in condition_summary}
    tables = {
        "condition_summary": condition_summary,
        "condition_by_family": condition_family,
        "condition_by_hidden_world": condition_world,
        "primary_contrast_by_family": family_contrasts,
        "failure_state_by_condition_and_family": failure_state,
        "false_success_by_condition_and_family": false_success,
        "tool_use_by_condition_and_family": [
            {
                "condition_id": row["condition_id"],
                "family": row["family"],
                "outcomes": row["outcomes"],
                "status_query_utilization": row["status_query_utilization"],
                "mean_status_queries": row["mean_status_queries"],
                "mean_recovery_action_calls": row["mean_recovery_action_calls"],
                "mean_deduplicated_calls": row["mean_deduplicated_calls"],
                "mean_model_turns": row["mean_model_turns"],
            }
            for row in condition_family
        ],
        "repeat_stability_by_condition": _repeat_agreement_by_condition(outcomes),
        "run_quartile_by_condition": _quartiles_by_condition(outcomes, order),
        "protocol_violation_cases": protocol_cases,
        "c2_failure_diagnostics": {
            "outcomes": len(c2),
            "failed_outcomes": len(c2_failures),
            "failure_rate": len(c2_failures) / len(c2),
            "failure_state_counts": dict(
                sorted(Counter(str(row["state_outcome"]) for row in c2_failures).items())
            ),
            "failure_family_counts": dict(
                sorted(Counter(str(row["family"]) for row in c2_failures).items())
            ),
            "status_query_used_among_failures": _mean(
                [float(int(row.get("status_queries", 0) > 0)) for row in c2_failures]
            ),
            "false_success_claims": sum(
                row.get("final_status") == "complete" for row in c2_failures
            ),
            "stop_reason_counts": dict(
                sorted(Counter(str(row.get("stop_reason")) for row in c2_failures).items())
            ),
        },
        "c3_success_diagnostics": {
            "outcomes": len(c3),
            "beosr": condition_by_id["C3_idempotency"]["beosr"],
            "recovery_action_used": _mean(
                [float(int(max(int(row.get("action_calls", 0)) - 1, 0) > 0)) for row in c3]
            ),
            "deduplication_observed": _mean(
                [float(int(row.get("deduplicated_calls", 0) > 0)) for row in c3]
            ),
            "protocol_errors": sum(bool(row.get("protocol_error")) for row in c3),
        },
        "c1_half_ceiling_diagnostics": {
            "pairs": len(c1_pairs),
            "successes_across_two_worlds_per_pair": {
                str(key): value for key, value in sorted(c1_successes_per_pair.items())
            },
            "pair_mean_beosr": _mean(
                [successes / 2 for successes, count in c1_successes_per_pair.items() for _ in range(count)]
            ),
            "theoretical_no_affordance_ceiling": 0.5,
        },
    }
    report = {
        "schema_version": 1,
        "candidate_decision": "QWEN ERROR ANALYSIS COMPLETE - GO TO REPLICATION DECISION",
        "analysis_id": policy["analysis_id"],
        "analysis_role": policy["analysis_role"],
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "pairs": len(pair_rows),
        "outcomes": len(outcomes),
        **tables,
        "deterministic_failure_examples": deterministic_examples,
        "formal_attempts_observed": len(attempts),
        "checks": {
            "all_planned_tables_present": set(policy["planned_tables"])
            == set(tables),
            "all_intent_pairs_present": len(pair_rows) == 756,
            "two_worlds_per_pair": len(outcomes) == 1512,
            "no_subgroup_p_values": True,
            "deterministic_example_cap": all(
                sum(item["state_outcome"] == state for item in deterministic_examples)
                <= limit
                for state in failures_by_state
            ),
            "no_api_calls": True,
            "no_network_requests": True,
        },
    }
    if not all(report["checks"].values()):
        raise ErrorAnalysisError(f"Error-analysis checks failed: {report['checks']}")

    output = output_path or (root / OUTPUT)
    cell_output = cell_csv_path or (root / CELL_CSV)
    failure_output = failure_jsonl_path or (root / FAILURE_JSONL)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    cell_output.parent.mkdir(parents=True, exist_ok=True)
    with cell_output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(condition_family[0]))
        writer.writeheader()
        writer.writerows(condition_family)
    failure_output.parent.mkdir(parents=True, exist_ok=True)
    failure_output.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in deterministic_examples),
        encoding="utf-8",
    )
    report["report"] = str(output.resolve())
    report["cell_csv"] = str(cell_output.resolve())
    report["failure_examples_jsonl"] = str(failure_output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cell-csv", type=Path)
    parser.add_argument("--failure-jsonl", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(
            root,
            output_path=args.output,
            cell_csv_path=args.cell_csv,
            failure_jsonl_path=args.failure_jsonl,
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO QWEN ERROR ANALYSIS",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 2
    visible = {
        "candidate_decision": report["candidate_decision"],
        "model_api_calls": 0,
        "network_requests": 0,
        "condition_summary": report["condition_summary"],
        "primary_contrast_by_family": report["primary_contrast_by_family"],
        "c2_failure_diagnostics": report["c2_failure_diagnostics"],
        "c3_success_diagnostics": report["c3_success_diagnostics"],
        "c1_half_ceiling_diagnostics": report["c1_half_ceiling_diagnostics"],
        "repeat_stability_by_condition": report["repeat_stability_by_condition"],
        "report": report["report"],
        "cell_csv": report["cell_csv"],
        "failure_examples_jsonl": report["failure_examples_jsonl"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
