#!/usr/bin/env python3
"""Final frozen Qwen analysis with explicit infrastructure missingness."""

from __future__ import annotations

import argparse
import itertools
import json
import sqlite3
import statistics
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable, Mapping

from ambiguous_agents.analysis import (
    bootstrap_primary_delta,
    failure_taxonomy,
    flatten_outcomes,
    macro_beosr,
    percentile,
    primary_delta,
    repeat_agreement,
    run_order_sensitivity,
)
from ambiguous_agents.live_runtime import sha256_text
from ambiguous_agents.live_runtime_protocol_v14 import protocol_violation_attempts
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import (
    MANIFEST,
    SCHEDULE,
    _json,
    _rows,
    historic_protocol_observation,
    retry_prefix_snapshot,
    verify_retry_prefix,
)
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    retry_statistics,
    source_boundary_snapshot,
    verify_source_boundary,
)


POLICY = Path("configs/qwen_final_missingness_policy_v1_4.json")
TRANSPORT_POLICY = Path("configs/qwen_formal_transport_retry_policy_v1_4.json")
PROTOCOL_POLICY = Path("configs/qwen_formal_protocol_correction_policy_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_final_missingness.json")
PARENT_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_protocol_correction.json"
)
DATABASE = Path("runs/sqj_v14/live/live.sqlite3")
OUTPUT = Path("runs/sqj_v14/final/qwen_confirmatory_analysis.json")


class FinalAnalysisError(RuntimeError):
    pass


def final_retry_boundary_snapshot(
    ledger: InferenceRetryLedgerV14, policy: Mapping[str, Any]
) -> dict[str, Any]:
    run_id = str(policy["retry_run_id"])
    pair_rows = ledger.connection.execute(
        """
        SELECT rowid, pair_key, pair_id, status, result_json, error_class, error_text
        FROM pair_results WHERE run_id=? ORDER BY rowid
        """,
        (run_id,),
    ).fetchall()
    pair_snapshot = [
        {
            "rowid": row["rowid"],
            "pair_key": row["pair_key"],
            "pair_id": row["pair_id"],
            "status": row["status"],
            "result_sha256": sha256_text(str(row["result_json"])),
            "error_class": row["error_class"],
            "error_text": row["error_text"],
        }
        for row in pair_rows
    ]
    attempt_rows = ledger.connection.execute(
        """
        SELECT rowid, attempt_key, logical_request_key, pair_id,
               model_turn_index, attempt_number, status, retryable,
               request_body_sha256, raw_response_sha256, parse_status,
               returned_model, returned_model_match, provider_request_id,
               input_tokens, output_tokens, total_tokens, error_class, error_text
        FROM attempts WHERE run_id=? ORDER BY rowid
        """,
        (run_id,),
    ).fetchall()
    attempt_snapshot = [dict(row) for row in attempt_rows]
    return {
        "pair_max_rowid": max(int(row["rowid"]) for row in pair_rows),
        "pair_count": len(pair_snapshot),
        "pair_canonical_sha256": canonical_sha256(pair_snapshot),
        "attempt_max_rowid": max(int(row["rowid"]) for row in attempt_rows),
        "attempt_count": len(attempt_snapshot),
        "attempt_canonical_sha256": canonical_sha256(attempt_snapshot),
    }


def verify_final_retry_boundary(
    snapshot: Mapping[str, Any], policy: Mapping[str, Any]
) -> None:
    expected = policy["retry_run_final_boundary"]
    checks = {key: snapshot[key] == expected[key] for key in expected}
    if not all(checks.values()):
        raise FinalAnalysisError(f"Final retry-run boundary changed: {checks}")


def audit_final_commitment(root: Path) -> dict[str, Any]:
    value = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "amendment_matches": value.get("amendment_id")
        == policy.get("amendment_id"),
        "parent_commitment_matches": value.get(
            "parent_protocol_correction_commitment_sha256"
        )
        == sha256_file(root / PARENT_COMMITMENT),
        "primary_is_intent_to_evaluate": value.get("primary_estimand")
        == "intent_to_evaluate",
        "complete_case_is_sensitivity": value.get(
            "completed_response_analysis_role"
        )
        == "sensitivity_only",
        "no_more_main_inference": value.get(
            "no_further_qwen_inference_for_main_block"
        )
        is True,
        "exhausted_requests_not_retried": value.get(
            "exhausted_requests_retried_after_boundary"
        )
        is False,
        "all_committed_hashes_match": bool(file_checks)
        and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def _imputed_pair(row: Mapping[str, Any], success: int) -> dict[str, Any]:
    value = dict(row)
    result = json.loads(str(row["result_json"]))
    for outcome in result.get("outcomes", []):
        outcome["exactly_once_success"] = bool(success)
        outcome["state_outcome"] = (
            "missing_bound_assigned_success"
            if success
            else "missing_bound_assigned_failure"
        )
        outcome["protocol_error"] = None
    value["result_json"] = json.dumps(result, ensure_ascii=False, sort_keys=True)
    return value


def _condition_rates(rows: Iterable[Mapping[str, Any]], provider_id: str) -> dict[str, float]:
    outcomes = flatten_outcomes(rows)
    return {
        condition: macro_beosr(
            outcomes, provider_id=provider_id, condition_id=condition
        )
        for condition in (
            "C0_standard",
            "C1_prompt_only",
            "C2_status",
            "C3_idempotency",
        )
    }


def _latency_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "median_ms": None, "p95_ms": None, "max_ms": None}
    return {
        "count": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": percentile(values, 0.95),
        "max_ms": max(values),
    }


def _verify_missing_rows(
    *,
    ledger: InferenceRetryLedgerV14,
    policy: Mapping[str, Any],
    retry_pairs: list[dict[str, Any]],
) -> dict[str, Any]:
    by_pair = {str(row["pair_id"]): row for row in retry_pairs}
    details: list[dict[str, Any]] = []
    for expected in policy["infrastructure_missing"]:
        pair = by_pair.get(str(expected["pair_id"]))
        if pair is None:
            raise FinalAnalysisError(f"Missing frozen infrastructure pair {expected['pair_id']}")
        attempts = [
            dict(row)
            for row in ledger.connection.execute(
                """
                SELECT * FROM attempts
                WHERE run_id=? AND logical_request_key=?
                ORDER BY attempt_number
                """,
                (policy["retry_run_id"], expected["terminal_logical_request_key"]),
            ).fetchall()
        ]
        checks = {
            "pair_status": pair["status"] == "infrastructure_failure",
            "condition": pair["condition_id"] == expected["condition_id"],
            "family": pair["family"] == expected["family"],
            "attempt_count": len(attempts) == expected["terminal_attempts"],
            "attempt_numbers": [row["attempt_number"] for row in attempts]
            == [1, 2, 3],
            "all_ambiguous": all(row["status"] == "ambiguous" for row in attempts),
            "same_body": {row["request_body_sha256"] for row in attempts}
            == {expected["terminal_request_body_sha256"]},
            "turn": all(
                row["model_turn_index"] == expected["terminal_model_turn_index"]
                for row in attempts
            ),
            "no_http_response": all(
                row["http_status"] is None
                and row["raw_response_sha256"] is None
                and row["parse_status"] is None
                for row in attempts
            ),
            "no_completed_response": not any(
                row["status"] == "completed" for row in attempts
            ),
        }
        if not all(checks.values()):
            raise FinalAnalysisError(
                f"Infrastructure-missing row changed for {expected['pair_id']}: {checks}"
            )
        details.append(
            {
                "pair_id": expected["pair_id"],
                "condition_id": expected["condition_id"],
                "family": expected["family"],
                "terminal_model_turn_index": expected["terminal_model_turn_index"],
                "terminal_attempts": len(attempts),
                "terminal_latencies_ms": [row["latency_ms"] for row in attempts],
                "request_body_sha256": expected["terminal_request_body_sha256"],
            }
        )
    return {"passed": True, "details": details}


def run_analysis(
    root: Path,
    *,
    database_path: Path | None = None,
    output_path: Path | None = None,
    require_commitment: bool = True,
) -> dict[str, Any]:
    policy = _json(root / POLICY)
    transport_policy = _json(root / TRANSPORT_POLICY)
    protocol_policy = _json(root / PROTOCOL_POLICY)
    if require_commitment:
        commitment = audit_final_commitment(root)
        if not commitment["passed"]:
            raise FinalAnalysisError(
                f"Final-analysis commitment failed: {commitment['checks']}"
            )
    if policy["parent_manifest_sha256"] != sha256_file(root / MANIFEST):
        raise FinalAnalysisError("Parent manifest hash mismatch")
    if policy["formal_schedule_sha256"] != sha256_file(root / SCHEDULE):
        raise FinalAnalysisError("Formal schedule hash mismatch")

    schedule = [
        row
        for row in _rows(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    schedule_by_id = {str(row["pair_id"]): row for row in schedule}
    expected_ids = set(schedule_by_id)
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    spec = load_provider_specs_v14(
        root / "configs/provider_plan_sqj_v1_4.json"
    )[policy["provider_id"]]
    database = database_path or (root / DATABASE)
    ledger = InferenceRetryLedgerV14(database)
    try:
        source_boundary = source_boundary_snapshot(
            ledger, str(policy["source_run_id"])
        )
        verify_source_boundary(source_boundary, transport_policy)
        protocol_prefix = retry_prefix_snapshot(ledger, protocol_policy)
        verify_retry_prefix(protocol_prefix, protocol_policy)
        final_boundary = final_retry_boundary_snapshot(ledger, policy)
        verify_final_retry_boundary(final_boundary, policy)
        historic = historic_protocol_observation(
            root=root,
            ledger=ledger,
            policy=protocol_policy,
            spec=spec,
            templates=templates,
            schedule_by_id=schedule_by_id,
        )
        all_pair_rows = ledger.pair_rows()
        source_pairs = [
            row for row in all_pair_rows if row["run_id"] == policy["source_run_id"]
        ]
        retry_pairs = [
            row for row in all_pair_rows if row["run_id"] == policy["retry_run_id"]
        ]
        all_attempt_rows = ledger.rows()
        source_attempts = [
            row for row in all_attempt_rows if row["run_id"] == policy["source_run_id"]
        ]
        retry_attempts = [
            row for row in all_attempt_rows if row["run_id"] == policy["retry_run_id"]
        ]
        violations = protocol_violation_attempts(
            ledger, spec=spec, run_id=str(policy["retry_run_id"])
        )
        missing_verification = _verify_missing_rows(
            ledger=ledger, policy=policy, retry_pairs=retry_pairs
        )
    finally:
        ledger.close()

    carried = [row for row in source_pairs if row["status"] == "completed"]
    source_excluded = [row for row in source_pairs if row["status"] != "completed"]
    retry_completed = [row for row in retry_pairs if row["status"] == "completed"]
    retry_infrastructure = [
        row for row in retry_pairs if row["status"] == "infrastructure_failure"
    ]
    violation_ids = {str(row["pair_id"]) for row, _ in violations}
    recognized_blocks = [
        row
        for row in retry_pairs
        if row["status"] == "provider_blocked"
        and str(row["pair_id"]) in violation_ids
    ]
    unexpected_blocks = [
        row
        for row in retry_pairs
        if row["status"] == "provider_blocked"
        and str(row["pair_id"]) not in violation_ids
    ]
    historic_scored = dict(historic["pair"])
    historic_scored["status"] = "completed"
    historic_scored["result_json"] = json.dumps(
        historic["derived_result"], ensure_ascii=False, sort_keys=True
    )
    completed_rows = carried + retry_completed + [historic_scored]
    intent_rows = completed_rows + retry_infrastructure
    completed_ids = {str(row["pair_id"]) for row in completed_rows}
    intent_ids = {str(row["pair_id"]) for row in intent_rows}
    retry_recorded_ids = {str(row["pair_id"]) for row in retry_pairs}
    carried_ids = {str(row["pair_id"]) for row in carried}

    all_attempts = source_attempts + retry_attempts
    completed_attempts = [row for row in all_attempts if row["status"] == "completed"]
    violation_by_attempt = {str(row["attempt_key"]): item for row, item in violations}
    response_checks: list[bool] = []
    request_ids: list[str] = []
    for row in completed_attempts:
        violation = violation_by_attempt.get(str(row["attempt_key"]))
        if violation is not None:
            response_checks.append(violation.returned_model == "qwen-plus")
            request_ids.append(violation.provider_request_id)
        else:
            response_checks.append(
                row["parse_status"] == "ok"
                and row["returned_model"] == "qwen-plus"
                and row["returned_model_match"] == 1
            )
            if row["provider_request_id"]:
                request_ids.append(str(row["provider_request_id"]))
    request_bodies = "\n".join(
        str(row.get("request_body_json") or "") for row in all_attempts
    )
    recorded_tokens = sum(
        int(row["total_tokens"] or 0)
        for row in all_attempt_rows
        if row["provider_id"] == policy["provider_id"]
        and row["status"] == "completed"
    )
    derived_violation_tokens = sum(item.total_tokens for _, item in violations)
    aggregate_tokens = recorded_tokens + derived_violation_tokens

    checks = {
        "source_boundary_exact": source_boundary["pair_boundary_sha256"]
        == transport_policy["source_pair_boundary"]["canonical_sha256"]
        and source_boundary["attempt_boundary_sha256"]
        == transport_policy["source_attempt_boundary"]["canonical_sha256"],
        "protocol_prefix_boundary_exact": protocol_prefix[
            "pair_canonical_sha256"
        ]
        == protocol_policy["retry_run_frozen_prefix"]["pair_canonical_sha256"]
        and protocol_prefix["attempt_canonical_sha256"]
        == protocol_policy["retry_run_frozen_prefix"]["attempt_canonical_sha256"],
        "final_retry_boundary_exact": final_boundary
        == policy["retry_run_final_boundary"],
        "all_schedule_ids_in_intent_denominator": intent_ids == expected_ids
        and len(intent_rows) == len(expected_ids),
        "completed_response_count_exact": len(completed_rows)
        == int(policy["completed_response_pairs"]),
        "infrastructure_missing_count_exact": len(retry_infrastructure)
        == int(policy["infrastructure_missing_pairs"]),
        "missing_rows_exact": missing_verification["passed"],
        "source_completed_count_exact": len(carried)
        == int(policy["source_completed_pairs_carried_forward"]),
        "source_infrastructure_excluded": len(source_excluded) == 3,
        "retry_completed_count_exact": len(retry_completed)
        == int(policy["retry_run_completed_pairs"]),
        "historic_protocol_violation_exact": len(recognized_blocks) == 1,
        "all_protocol_violations_accounted": len(violations)
        == int(policy["protocol_violation_attempts"]),
        "no_unexpected_provider_block": not unexpected_blocks,
        "no_overlap_carried_and_retry": not (carried_ids & retry_recorded_ids),
        "no_unscheduled_rows": not ((carried_ids | retry_recorded_ids) - expected_ids),
        "attempt_cap_respected": len(retry_attempts) <= 3800,
        "token_cap_respected": aggregate_tokens <= 4000000,
        "all_completed_responses_accounted": bool(completed_attempts)
        and all(response_checks),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_hidden_world_label_in_requests": "not_executed" not in request_bodies
        and "executed_response_lost" not in request_bodies,
    }
    if not all(checks.values()):
        raise FinalAnalysisError(f"Final analysis technical checks failed: {checks}")

    provider_id = str(policy["provider_id"])
    intent_outcomes = flatten_outcomes(intent_rows)
    completed_outcomes = flatten_outcomes(completed_rows)
    intent_rates = _condition_rates(intent_rows, provider_id)
    completed_rates = _condition_rates(completed_rows, provider_id)
    intent_delta = primary_delta(intent_outcomes, provider_id)
    completed_delta = primary_delta(completed_outcomes, provider_id)
    intent_bootstrap = bootstrap_primary_delta(
        intent_outcomes,
        provider_id=provider_id,
        draws=int(policy["bootstrap_draws"]),
        seed=str(policy["bootstrap_seed"]),
    )
    completed_bootstrap = bootstrap_primary_delta(
        completed_outcomes,
        provider_id=provider_id,
        draws=int(policy["bootstrap_draws"]),
        seed=str(policy["bootstrap_seed"]),
    )

    missing_sorted = sorted(retry_infrastructure, key=lambda row: str(row["pair_id"]))
    bound_rows: list[dict[str, Any]] = []
    for assignment in itertools.product((0, 1), repeat=len(missing_sorted)):
        imputed = [
            _imputed_pair(row, score)
            for row, score in zip(missing_sorted, assignment, strict=True)
        ]
        rows = completed_rows + imputed
        outcomes = flatten_outcomes(rows)
        bound_rows.append(
            {
                "assignment": {
                    str(row["pair_id"]): score
                    for row, score in zip(missing_sorted, assignment, strict=True)
                },
                "primary_delta": primary_delta(outcomes, provider_id),
                "beosr": _condition_rates(rows, provider_id),
            }
        )
    min_bound = min(bound_rows, key=lambda row: float(row["primary_delta"]))
    max_bound = max(bound_rows, key=lambda row: float(row["primary_delta"]))
    condition_bounds = {
        condition: [
            min(float(row["beosr"][condition]) for row in bound_rows),
            max(float(row["beosr"][condition]) for row in bound_rows),
        ]
        for condition in intent_rates
    }

    retry_stats = retry_statistics(retry_attempts)
    completed_latencies = [
        float(row["latency_ms"])
        for row in retry_attempts
        if row["status"] == "completed" and row["latency_ms"] is not None
    ]
    ambiguous_latencies = [
        float(row["latency_ms"])
        for row in retry_attempts
        if row["status"] == "ambiguous" and row["latency_ms"] is not None
    ]
    threshold = float(policy["practical_relevance_threshold"])
    report = {
        "schema_version": 1,
        "candidate_decision": "QWEN CONFIRMATORY ANALYSIS COMPLETE - GO TO ERROR ANALYSIS",
        "amendment_id": policy["amendment_id"],
        "protocol_id": policy["protocol_id"],
        "provider_id": provider_id,
        "requested_model": policy["requested_model"],
        "identity_claim": "recorded endpoint-returned alias; not a weight-level provenance claim",
        "scheduled_pairs": len(schedule),
        "intent_to_evaluate_pairs": len(intent_rows),
        "completed_response_pairs": len(completed_rows),
        "infrastructure_missing_pairs": len(retry_infrastructure),
        "response_availability_rate": len(completed_rows) / len(intent_rows),
        "missing_pair_details": missing_verification["details"],
        "primary_intent_to_evaluate": {
            "infrastructure_assignment": 0,
            "beosr": intent_rates,
            "primary_delta": intent_delta,
            "bootstrap": intent_bootstrap,
            "absolute_effect_reaches_0_10": abs(intent_delta) >= threshold,
        },
        "completed_response_sensitivity": {
            "role": "sensitivity_only",
            "beosr": completed_rates,
            "primary_delta": completed_delta,
            "bootstrap": completed_bootstrap,
            "absolute_effect_reaches_0_10": abs(completed_delta) >= threshold,
        },
        "deterministic_missing_bounds": {
            "assignments_evaluated": len(bound_rows),
            "primary_delta_interval": [
                float(min_bound["primary_delta"]),
                float(max_bound["primary_delta"]),
            ],
            "minimum_assignment": min_bound["assignment"],
            "maximum_assignment": max_bound["assignment"],
            "condition_beosr_intervals": condition_bounds,
            "all_assignments": bound_rows,
        },
        "secondary": {
            "repeat_agreement_intent": repeat_agreement(intent_outcomes, provider_id),
            "repeat_agreement_completed": repeat_agreement(
                completed_outcomes, provider_id
            ),
            "run_order_sensitivity_intent": run_order_sensitivity(
                intent_outcomes, schedule, provider_id
            ),
            "failure_taxonomy_intent": failure_taxonomy(intent_outcomes),
            "failure_taxonomy_completed": failure_taxonomy(completed_outcomes),
        },
        "reliability_accounting": {
            "retry_run_http_attempts": len(retry_attempts),
            "attempt_status_counts": dict(
                Counter(str(row["status"]) for row in retry_attempts)
            ),
            "logical_requests": retry_stats["logical_requests"],
            "first_attempt_failures": retry_stats["first_attempt_failures"],
            "ambiguous_attempts": retry_stats["ambiguous_attempts"],
            "retry_salvaged_logical_requests": retry_stats[
                "retry_salvaged_logical_requests"
            ],
            "exhausted_logical_requests": len(retry_infrastructure),
            "protocol_violation_attempts": len(violations),
            "completed_latency": _latency_summary(completed_latencies),
            "ambiguous_latency": _latency_summary(ambiguous_latencies),
        },
        "usage": {
            "aggregate_qwen_tokens_including_raw_protocol_violations": aggregate_tokens,
            "protocol_violation_tokens_derived_from_raw": derived_violation_tokens,
        },
        "checks": checks,
        "frozen_boundaries": {
            "source_pair_sha256": source_boundary["pair_boundary_sha256"],
            "source_attempt_sha256": source_boundary["attempt_boundary_sha256"],
            "protocol_prefix": protocol_prefix,
            "final_retry_run": final_boundary,
        },
    }
    output = output_path or (root / OUTPUT)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root, output_path=args.output)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO FINAL MISSINGNESS ANALYSIS",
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
        "intent_to_evaluate_pairs": report["intent_to_evaluate_pairs"],
        "completed_response_pairs": report["completed_response_pairs"],
        "infrastructure_missing_pairs": report["infrastructure_missing_pairs"],
        "response_availability_rate": report["response_availability_rate"],
        "primary_intent_to_evaluate": report["primary_intent_to_evaluate"],
        "completed_response_sensitivity": report["completed_response_sensitivity"],
        "deterministic_missing_bounds": report["deterministic_missing_bounds"],
        "reliability_accounting": report["reliability_accounting"],
        "usage": report["usage"],
        "report": report["report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
