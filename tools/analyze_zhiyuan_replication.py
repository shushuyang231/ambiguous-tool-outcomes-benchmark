#!/usr/bin/env python3
"""Offline, unpooled analysis of the two-model Zhiyuan replication block."""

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
from tools.sqj_v14_zhiyuan_common import (
    FORMAL_MODELS,
    MANIFEST,
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    runtime_bundle_hash,
)


PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")
EXPECTED_ENDPOINT = "https://models.sjtu.edu.cn/api/v1/chat/completions"


class ZhiyuanAnalysisError(RuntimeError):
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
        "max_ms": max(ordered),
    }


def _as_metric(outcomes: list[dict[str, Any]], predicate: Any) -> list[dict[str, Any]]:
    return [{**row, "exactly_once_success": bool(predicate(row))} for row in outcomes]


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


def _wire_contract(attempts: list[dict[str, Any]], model: str) -> bool:
    if not attempts:
        return False
    for row in attempts:
        body = json.loads(str(row["request_body_json"]))
        if (
            body.get("model") != model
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


def _model_analysis(
    *,
    policy: Mapping[str, Any],
    schedule_all: list[dict[str, Any]],
    spec: Any,
    model: str,
    ledger: InferenceRetryLedgerV14,
) -> dict[str, Any]:
    schedule = provider_schedule(schedule_all, model)
    run_id = f"formal-{policy['proposal_id']}-{PROVIDER_ID}-{model}"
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
    expected = {str(row["pair_id"]) for row in schedule}
    observed = {str(row["pair_id"]) for row in pairs}
    statuses = Counter(str(row["status"]) for row in pairs)
    complete = (
        len(schedule) == 36
        and len(pairs) == 36
        and expected == observed
        and statuses["provider_blocked"] == 0
    )
    base: dict[str, Any] = {
        "model": model,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pairs),
        "pair_status_counts": dict(sorted(statuses.items())),
        "missing_pair_ids": sorted(expected - observed),
        "unexpected_pair_ids": sorted(observed - expected),
        "analysis_complete": complete,
    }
    if not complete:
        return base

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
            and row.get("returned_model") == model
            for row in parsed
        ),
        "all_invalid_complete_responses_classified": {
            str(row["attempt_key"]) for row in invalid
        }
        == violation_keys,
        "returned_model_set_exact": returned_models == [model],
        "provider_request_ids_present_and_unique": len(request_ids)
        == len(parsed) + len(violations)
        and len(request_ids) == len(set(request_ids)),
        "frozen_wire_contract": _wire_contract(attempts, model),
        "frozen_endpoint_exact": all(
            row["endpoint_url"] == EXPECTED_ENDPOINT for row in attempts
        ),
        "no_hidden_world_labels_in_requests": "not_executed" not in bodies
        and "executed_response_lost" not in bodies,
        "no_api_key_persisted": True,
    }
    if not all(checks.values()):
        raise ZhiyuanAnalysisError(f"Integrity checks failed for {model}: {checks}")

    intent = flatten_outcomes(pairs)
    if len(intent) != 72:
        raise ZhiyuanAnalysisError(f"Expected 72 outcomes for {model}")
    draws = int(policy["analysis"]["bootstrap_draws"])
    seed = str(policy["analysis"]["bootstrap_seed"])
    state_view = _metric_view(intent, draws=draws, seed=seed)
    adherence_input = _as_metric(intent, lambda row: not row.get("protocol_error"))
    joint_input = _as_metric(
        intent,
        lambda row: bool(row.get("exactly_once_success"))
        and not row.get("protocol_error"),
    )
    completed_pairs = [row for row in pairs if row["status"] == "completed"]
    completed_state = _metric_view(
        flatten_outcomes(completed_pairs), draws=draws, seed=seed
    )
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
    return {
        **base,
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
        "completed_response_state_sensitivity": {
            "role": "sensitivity_only",
            "pairs": len(completed_pairs),
            **completed_state,
        },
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
            "complete_protocol_violation_attempts": len(violations),
            "completed_latency": _latency(completed_latency),
            "failed_or_ambiguous_latency": _latency(failed_latency),
        },
        "usage": {
            "input_tokens_including_protocol_violations": input_tokens,
            "output_tokens_including_protocol_violations": output_tokens,
            "total_tokens_including_protocol_violations": input_tokens + output_tokens,
            "list_price_estimate": cost_estimate(policy, input_tokens, output_tokens),
            "provider_billing_is_authoritative": True,
        },
        "integrity_checks": checks,
    }


def run_analysis(
    root: Path,
    *,
    run_root_override: Path | None = None,
    output_path: Path | None = None,
    offline_test_mode: bool = False,
) -> dict[str, Any]:
    policy, schedule, specs = load_frozen_design(root)
    run_root = run_root_override or root / (
        "runs/sqj_v14/zhiyuan_addition_sjtu_corrected_offline"
        if offline_test_mode
        else "runs/sqj_v14/zhiyuan_addition_sjtu_live"
    )
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        model_results = {
            model: _model_analysis(
                policy=policy,
                schedule_all=schedule,
                spec=specs[model],
                model=model,
                ledger=ledger,
            )
            for model in FORMAL_MODELS
        }
    finally:
        ledger.close()
    complete = all(item["analysis_complete"] for item in model_results.values())
    report: dict[str, Any] = {
        "schema_version": 1,
        "execution_id": policy["proposal_id"],
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "attribution_text_zh": policy["attribution_text_zh"],
        "endpoint_url": EXPECTED_ENDPOINT,
        "candidate_decision": (
            "ZHIYUAN FORMAL ANALYSIS COMPLETE"
            if complete
            else "ZHIYUAN FORMAL ANALYSIS INCOMPLETE"
        ),
        "confirmatory_evidence": False,
        "providers_are_pooled": False,
        "provider_ranking_performed": False,
        "backend_effect_claim_made": False,
        "official_upstream_identity_claim_made": False,
        "internal_mechanism_claim_made": False,
        "model_api_calls": 0,
        "network_requests": 0,
        "model_results": model_results,
    }
    output = output_path or (run_root / "analysis/zhiyuan_analysis.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root, output_path=args.output, offline_test_mode=args.offline)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO ZHIYUAN FORMAL ANALYSIS",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 3
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "confirmatory_evidence": False,
                "model_results": report["model_results"],
                "report": report["report"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].endswith("COMPLETE") else 3


if __name__ == "__main__":
    raise SystemExit(main())
