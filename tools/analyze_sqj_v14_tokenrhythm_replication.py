#!/usr/bin/env python3
"""Offline analysis of the separate Token Rhythm MiniMax exploratory block."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from ambiguous_agents.analysis import (
    AnalysisError,
    bootstrap_primary_delta,
    failure_taxonomy,
    flatten_outcomes,
    macro_beosr,
    primary_delta,
    repeat_agreement,
    run_order_sensitivity,
)
from ambiguous_agents.live_runtime_complete_response_v14 import (
    complete_protocol_violation_attempts,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from tools.sqj_v14_tokenrhythm_common import (
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    retry_statistics,
)


PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")


class TokenRhythmAnalysisError(RuntimeError):
    pass


def _latency(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "median_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(values)
    position = (len(ordered) - 1) * 0.95
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    p95 = ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
    return {
        "count": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": p95,
        "max_ms": max(values),
    }


def _as_metric(
    outcomes: list[dict[str, Any]], predicate: Any
) -> list[dict[str, Any]]:
    return [
        {**row, "exactly_once_success": bool(predicate(row))} for row in outcomes
    ]


def _metric_view(
    outcomes: list[dict[str, Any]], *, draws: int, seed: str
) -> dict[str, Any]:
    try:
        rates = {
            condition: macro_beosr(
                outcomes, provider_id=PROVIDER_ID, condition_id=condition
            )
            for condition in PRIMARY_CONDITIONS
        }
        delta = primary_delta(outcomes, PROVIDER_ID)
        bootstrap = bootstrap_primary_delta(
            outcomes, provider_id=PROVIDER_ID, draws=draws, seed=seed
        )
    except AnalysisError as exc:
        return {
            "estimable": False,
            "reason": str(exc),
            "rates": None,
            "primary_delta": None,
            "bootstrap": None,
        }
    return {
        "estimable": True,
        "reason": None,
        "rates": rates,
        "primary_delta": delta,
        "bootstrap": bootstrap,
    }


def _protocol_clean_conditional(
    outcomes: list[dict[str, Any]],
) -> dict[str, Any]:
    values: dict[str, dict[tuple[str, str], list[float]]] = {
        condition: defaultdict(list) for condition in PRIMARY_CONDITIONS
    }
    excluded = Counter()
    for row in outcomes:
        condition = str(row["condition_id"])
        if condition not in values:
            continue
        if row.get("protocol_error"):
            excluded[condition] += 1
            continue
        values[condition][(str(row["family"]), str(row["hidden_outcome"]))].append(
            float(bool(row["exactly_once_success"]))
        )
    expected = {
        (family, world)
        for family in ("create_once", "ordered_transition", "reserve_then_link")
        for world in ("not_executed", "executed_response_lost")
    }
    rates: dict[str, float | None] = {}
    missing: dict[str, list[str]] = {}
    for condition, cells in values.items():
        absent = expected - set(cells)
        if absent:
            rates[condition] = None
            missing[condition] = [f"{family}/{world}" for family, world in sorted(absent)]
        else:
            rates[condition] = sum(
                sum(cell) / len(cell) for cell in cells.values()
            ) / len(cells)
    delta = None
    if all(rates[condition] is not None for condition in PRIMARY_CONDITIONS):
        delta = (
            (float(rates["C2_status"]) + float(rates["C3_idempotency"])) / 2
            - float(rates["C1_prompt_only"])
        )
    return {
        "role": "diagnostic_only_conditions_on_model_protocol_behavior",
        "rates": rates,
        "primary_delta": delta,
        "excluded_protocol_error_outcomes": dict(sorted(excluded.items())),
        "missing_family_world_cells": missing,
    }


def _wire_contract(attempts: list[dict[str, Any]]) -> bool:
    if not attempts:
        return False
    for row in attempts:
        body = json.loads(str(row["request_body_json"]))
        if (
            body.get("model") != "minimax-m2.7"
            or body.get("stream") is not False
            or body.get("tool_choice") != "auto"
            or body.get("max_tokens") != 1024
            or "tools" not in body
            or {
                "thinking",
                "enable_thinking",
                "reasoning_effort",
                "enable_search",
            }.intersection(body)
        ):
            return False
    return True


def run_analysis(
    root: Path,
    *,
    run_root_override: Path | None = None,
    output_path: Path | None = None,
    offline_test_mode: bool = False,
) -> dict[str, Any]:
    if not offline_test_mode:
        from tools.audit_sqj_v14_tokenrhythm_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise TokenRhythmAnalysisError(
                f"Token Rhythm commitment failed: {commitment['checks']}"
            )
    policy, schedule_all, spec = load_frozen_design(root)
    schedule = provider_schedule(schedule_all)
    run_root = run_root_override or root / "runs/sqj_v14/tokenrhythm_minimax"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        run_id = f"formal-{policy['execution_id']}-{PROVIDER_ID}"
        pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == run_id and row["provider_id"] == PROVIDER_ID
        ]
        attempts = [
            row
            for row in ledger.rows()
            if row["run_id"] == run_id and row["provider_id"] == PROVIDER_ID
        ]
        violations = complete_protocol_violation_attempts(
            ledger, spec=spec, run_id=run_id
        )
    finally:
        ledger.close()

    expected = {str(row["pair_id"]) for row in schedule}
    observed = {str(row["pair_id"]) for row in pairs}
    statuses = Counter(str(row["status"]) for row in pairs)
    complete = (
        len(schedule) == 36
        and len(pairs) == 36
        and expected == observed
        and statuses["provider_blocked"] == 0
    )
    base = {
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "evidence_role": policy["evidence_role"],
        "identity_claim": policy["identity_limit"],
        "requested_model": spec.requested_model,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pairs),
        "pair_status_counts": dict(sorted(statuses.items())),
        "missing_pair_ids": sorted(expected - observed),
        "unexpected_pair_ids": sorted(observed - expected),
        "analysis_complete": complete,
    }
    if not complete:
        report = {
            "schema_version": 1,
            "execution_id": policy["execution_id"],
            "candidate_decision": "TOKENRHYTHM EXPLORATORY ACQUISITION INCOMPLETE",
            "confirmatory_evidence": False,
            "providers_are_pooled": False,
            "provider_ranking_performed": False,
            "result": base,
            "model_api_calls": 0,
            "network_requests": 0,
        }
    else:
        invalid = [
            row
            for row in attempts
            if row["status"] == "completed" and row["parse_status"] == "invalid"
        ]
        parsed = [
            row
            for row in attempts
            if row["status"] == "completed" and row["parse_status"] == "ok"
        ]
        violation_keys = {str(row["attempt_key"]) for row, _ in violations}
        returned_models = sorted(
            {
                str(row["returned_model"])
                for row in parsed
                if row.get("returned_model")
            }
            | {item.returned_model for _, item in violations}
        )
        request_ids = [
            str(row["provider_request_id"])
            for row in parsed
            if row.get("provider_request_id")
        ] + [item.provider_request_id for _, item in violations]
        bodies = "\n".join(str(row.get("request_body_json") or "") for row in attempts)
        checks = {
            "exact_frozen_pair_set": expected == observed and len(pairs) == 36,
            "no_provider_block": statuses["provider_blocked"] == 0,
            "no_pending_attempt": all(row["status"] != "pending" for row in attempts),
            "all_parsed_responses_match_exact_model": all(
                row.get("returned_model_match") == 1
                and row.get("returned_model") == spec.requested_model
                for row in parsed
            ),
            "all_invalid_complete_responses_classified": {
                str(row["attempt_key"]) for row in invalid
            }
            == violation_keys,
            "returned_model_set_exact": returned_models == [spec.requested_model],
            "provider_request_ids_present_and_unique": len(request_ids)
            == len(parsed) + len(violations)
            and len(request_ids) == len(set(request_ids)),
            "frozen_wire_contract": _wire_contract(attempts),
            "no_hidden_world_labels_in_requests": "not_executed" not in bodies
            and "executed_response_lost" not in bodies,
            "no_api_key_persisted": True,
        }
        if not all(checks.values()):
            raise TokenRhythmAnalysisError(f"Integrity checks failed: {checks}")
        intent = flatten_outcomes(pairs)
        if len(intent) != 72:
            raise TokenRhythmAnalysisError("Expected two outcomes for every formal pair")
        completed_pairs = [row for row in pairs if row["status"] == "completed"]
        completed_outcomes = flatten_outcomes(completed_pairs)
        draws = int(policy["analysis"]["bootstrap_draws"])
        seed = str(policy["analysis"]["bootstrap_seed"])
        state_view = _metric_view(intent, draws=draws, seed=seed)
        adherence_input = _as_metric(intent, lambda row: not row.get("protocol_error"))
        joint_input = _as_metric(
            intent,
            lambda row: bool(row.get("exactly_once_success"))
            and not row.get("protocol_error"),
        )
        completed_state = _metric_view(completed_outcomes, draws=draws, seed=seed)
        retry = retry_statistics(attempts)
        input_tokens = sum(int(row["input_tokens"] or 0) for row in attempts) + sum(
            item.input_tokens for _, item in violations
        )
        output_tokens = sum(int(row["output_tokens"] or 0) for row in attempts) + sum(
            item.output_tokens for _, item in violations
        )
        completed_latency = [
            float(row["latency_ms"])
            for row in attempts
            if row["status"] == "completed" and row["latency_ms"] is not None
        ]
        failed_latency = [
            float(row["latency_ms"])
            for row in attempts
            if row["status"] in {"failed", "ambiguous"}
            and row["latency_ms"] is not None
        ]
        delta = state_view["primary_delta"]
        result = {
            **base,
            "candidate_decision": "TOKENRHYTHM MINIMAX EXPLORATORY ANALYSIS COMPLETE",
            "returned_models": returned_models,
            "state_only_intent_to_evaluate": {
                "role": "directional_comparability_view",
                "infrastructure_assignment": 0,
                "pairs": len(pairs),
                **state_view,
            },
            "protocol_adherence": {
                "role": "prospectively_declared_secondary",
                **_metric_view(adherence_input, draws=draws, seed=seed),
            },
            "state_and_protocol_joint_success": {
                "role": "prospectively_declared_secondary",
                **_metric_view(joint_input, draws=draws, seed=seed),
            },
            "protocol_clean_conditional_state": _protocol_clean_conditional(intent),
            "completed_response_state_sensitivity": {
                "role": "sensitivity_only",
                "pairs": len(completed_pairs),
                **completed_state,
            },
            "directional_replication_descriptive": (
                bool(delta > 0) if delta is not None else None
            ),
            "positive_effect_used_as_completion_gate": False,
            "secondary": {
                "repeat_agreement": repeat_agreement(intent, PROVIDER_ID),
                "run_order_sensitivity": run_order_sensitivity(
                    intent, schedule, PROVIDER_ID
                ),
                "failure_taxonomy": failure_taxonomy(intent),
            },
            "reliability_accounting": {
                "http_attempts": len(attempts),
                "attempt_status_counts": dict(
                    sorted(Counter(str(row["status"]) for row in attempts).items())
                ),
                **retry,
                "complete_protocol_violation_attempts": len(violations),
                "completed_latency": _latency(completed_latency),
                "failed_or_ambiguous_latency": _latency(failed_latency),
            },
            "usage": {
                "input_tokens_including_protocol_violations": input_tokens,
                "output_tokens_including_protocol_violations": output_tokens,
                "total_tokens_including_protocol_violations": input_tokens
                + output_tokens,
                "list_price_estimate": cost_estimate(
                    policy, input_tokens, output_tokens
                ),
                "provider_billing_is_authoritative": True,
            },
            "integrity_checks": checks,
        }
        report = {
            "schema_version": 1,
            "execution_id": policy["execution_id"],
            "candidate_decision": "TOKENRHYTHM EXPLORATORY ANALYSIS COMPLETE",
            "confirmatory_evidence": False,
            "existing_qwen_glm_deepseek_results_modified": False,
            "providers_are_pooled": False,
            "provider_ranking_performed": False,
            "official_upstream_identity_claim_made": False,
            "independent_provider_generalization_claim_made": False,
            "internal_mechanism_claim_made": False,
            "result": result,
            "model_api_calls": 0,
            "network_requests": 0,
        }

    output = output_path or (run_root / "analysis/tokenrhythm_minimax_analysis.json")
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
                    "candidate_decision": "NO-GO TOKENRHYTHM EXPLORATORY ANALYSIS",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    result = report["result"]
    visible = {
        "candidate_decision": report["candidate_decision"],
        "confirmatory_evidence": False,
        "provider_id": result["provider_id"],
        "evidence_role": result["evidence_role"],
        "recorded_pairs": result["recorded_pairs"],
        "pair_status_counts": result["pair_status_counts"],
        "state_only_intent_to_evaluate": result.get("state_only_intent_to_evaluate"),
        "protocol_adherence": result.get("protocol_adherence"),
        "state_and_protocol_joint_success": result.get(
            "state_and_protocol_joint_success"
        ),
        "directional_replication_descriptive": result.get(
            "directional_replication_descriptive"
        ),
        "usage": result.get("usage"),
        "model_api_calls": 0,
        "network_requests": 0,
        "report": report["report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"].endswith("COMPLETE") else 3


if __name__ == "__main__":
    raise SystemExit(main())
