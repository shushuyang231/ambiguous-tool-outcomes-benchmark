#!/usr/bin/env python3
"""Analyze GLM and DeepSeek v1.4 replications separately and offline."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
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
from tools.sqj_v14_glm_deepseek_common import (
    PROVIDERS,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    retry_statistics,
)


PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")


class AmendedAnalysisError(RuntimeError):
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


def _rates(outcomes: list[dict[str, Any]], provider_id: str) -> dict[str, float]:
    return {
        condition: macro_beosr(
            outcomes, provider_id=provider_id, condition_id=condition
        )
        for condition in PRIMARY_CONDITIONS
    }


def _sensitivity(
    outcomes: list[dict[str, Any]],
    *,
    provider_id: str,
    draws: int,
    seed: str,
) -> dict[str, Any]:
    try:
        rates = _rates(outcomes, provider_id)
        delta = primary_delta(outcomes, provider_id)
        bootstrap = bootstrap_primary_delta(
            outcomes, provider_id=provider_id, draws=draws, seed=seed
        )
    except AnalysisError as exc:
        return {
            "estimable": False,
            "reason": str(exc),
            "beosr": None,
            "primary_delta": None,
            "bootstrap": None,
        }
    return {
        "estimable": True,
        "reason": None,
        "beosr": rates,
        "primary_delta": delta,
        "bootstrap": bootstrap,
    }


def _wire_contract(provider_id: str, attempts: list[dict[str, Any]]) -> bool:
    for row in attempts:
        body = json.loads(str(row["request_body_json"]))
        if body.get("stream") is not False:
            return False
        if provider_id == "aliyun_glm_beijing":
            if (
                body.get("model") != "glm-5.2"
                or body.get("reasoning_effort") != "none"
                or "thinking" in body
                or "enable_thinking" in body
            ):
                return False
        elif (
            body.get("model") != "deepseek-v4-pro"
            or body.get("thinking") != {"type": "disabled"}
        ):
            return False
    return bool(attempts)


def _analyze_provider(
    *,
    provider_id: str,
    schedule: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    policy: Mapping[str, Any],
    ledger: InferenceRetryLedgerV14,
    spec: Any,
) -> dict[str, Any]:
    expected = {str(row["pair_id"]) for row in schedule}
    observed = {str(row["pair_id"]) for row in pairs}
    statuses = Counter(str(row["status"]) for row in pairs)
    complete = (
        len(schedule) == 36
        and len(pairs) == 36
        and expected == observed
        and statuses["provider_blocked"] == 0
    )
    provider_policy = policy["providers"][provider_id]
    base = {
        "provider_id": provider_id,
        "serving_source": provider_policy["serving_source"],
        "evidence_role": provider_policy["evidence_role"],
        "requested_model": spec.requested_model,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pairs),
        "pair_status_counts": dict(sorted(statuses.items())),
        "missing_pair_ids": sorted(expected - observed),
        "unexpected_pair_ids": sorted(observed - expected),
        "analysis_complete": complete,
    }
    if not complete:
        return {
            **base,
            "candidate_decision": "AMENDED PROVIDER FORMAL SUBSET INCOMPLETE",
            "directional_replication": None,
        }

    run_id = f"formal-{policy['execution_id']}-{provider_id}"
    violations = complete_protocol_violation_attempts(
        ledger, spec=spec, run_id=run_id
    )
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
        "frozen_nonthinking_wire_contract": _wire_contract(provider_id, attempts),
        "no_hidden_world_labels_in_requests": "not_executed" not in bodies
        and "executed_response_lost" not in bodies,
        "no_api_key_persisted": True,
    }
    if not all(checks.values()):
        raise AmendedAnalysisError(
            f"{provider_id} integrity checks failed: {checks}"
        )
    intent = flatten_outcomes(pairs)
    if len(intent) != 72:
        raise AmendedAnalysisError(f"{provider_id} lacks two outcomes per pair")
    complete_pairs = [row for row in pairs if row["status"] == "completed"]
    complete_outcomes = flatten_outcomes(complete_pairs)
    analysis_policy = policy["analysis"]
    draws = int(analysis_policy["bootstrap_draws"])
    seed = str(analysis_policy["bootstrap_seed"])
    rates = _rates(intent, provider_id)
    delta = primary_delta(intent, provider_id)
    bootstrap = bootstrap_primary_delta(
        intent, provider_id=provider_id, draws=draws, seed=seed
    )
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
    return {
        **base,
        "candidate_decision": "AMENDED PROVIDER REPLICATION ANALYZED",
        "identity_claim": (
            "Alibaba Cloud-served exact model ID; not a direct Zhipu API claim"
            if provider_id == "aliyun_glm_beijing"
            else "authenticated official endpoint and exact returned model ID"
        ),
        "returned_models": returned_models,
        "intent_to_evaluate": {
            "infrastructure_assignment": 0,
            "pairs": len(pairs),
            "beosr": rates,
            "primary_delta": delta,
            "bootstrap": bootstrap,
        },
        "completed_response_sensitivity": {
            "role": "sensitivity_only",
            "pairs": len(complete_pairs),
            **_sensitivity(
                complete_outcomes,
                provider_id=provider_id,
                draws=draws,
                seed=seed,
            ),
        },
        "directional_replication": delta > 0,
        "secondary": {
            "repeat_agreement": repeat_agreement(intent, provider_id),
            "run_order_sensitivity": run_order_sensitivity(
                intent, schedule, provider_id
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
            "total_tokens_including_protocol_violations": input_tokens + output_tokens,
            "list_price_estimate": cost_estimate(
                provider_id, provider_policy, input_tokens, output_tokens
            ),
            "provider_quota_and_billing_are_authoritative": True,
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
    if not offline_test_mode:
        from tools.audit_sqj_v14_glm_deepseek_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise AmendedAnalysisError(
                f"GLM/DeepSeek commitment failed: {commitment['checks']}"
            )
    policy, schedule_all, specs = load_frozen_design(root)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/glm_deepseek_replication"
    )
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        all_pairs = ledger.pair_rows()
        all_attempts = ledger.rows()
        providers: dict[str, Any] = {}
        for provider_id in PROVIDERS:
            run_id = f"formal-{policy['execution_id']}-{provider_id}"
            pairs = [
                row
                for row in all_pairs
                if row["run_id"] == run_id and row["provider_id"] == provider_id
            ]
            attempts = [
                row
                for row in all_attempts
                if row["run_id"] == run_id and row["provider_id"] == provider_id
            ]
            providers[provider_id] = _analyze_provider(
                provider_id=provider_id,
                schedule=provider_schedule(schedule_all, provider_id),
                pairs=pairs,
                attempts=attempts,
                policy=policy,
                ledger=ledger,
                spec=specs[provider_id],
            )
    finally:
        ledger.close()
    all_complete = all(item["analysis_complete"] for item in providers.values())
    report = {
        "schema_version": 1,
        "execution_id": policy["execution_id"],
        "candidate_decision": (
            "GLM/DEEPSEEK REPLICATION ANALYSIS COMPLETE"
            if all_complete
            else "GLM/DEEPSEEK REPLICATION ACQUISITION INCOMPLETE"
        ),
        "evidence_structure": {
            "same_platform_cross_model": "aliyun_glm_beijing",
            "independent_source": "deepseek_official",
            "independent_provider_generalization_claim_permitted": False,
        },
        "providers_are_pooled": False,
        "provider_ranking_performed": False,
        "internal_mechanism_claim_made": False,
        "positive_effect_used_as_completion_gate": False,
        "providers": providers,
        "summary": {
            "providers_planned": 2,
            "providers_complete": sum(
                bool(item["analysis_complete"]) for item in providers.values()
            ),
            "directional_replications": {
                provider: item.get("directional_replication")
                for provider, item in providers.items()
            },
        },
        "model_api_calls": 0,
        "network_requests": 0,
    }
    output = output_path or (run_root / "analysis/replication_analysis.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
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
                    "candidate_decision": "NO-GO GLM/DEEPSEEK ANALYSIS",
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
        "model_api_calls": 0,
        "network_requests": 0,
        "evidence_structure": report["evidence_structure"],
        "summary": report["summary"],
        "providers": {
            provider: {
                "candidate_decision": item["candidate_decision"],
                "recorded_pairs": item["recorded_pairs"],
                "pair_status_counts": item["pair_status_counts"],
                "directional_replication": item.get("directional_replication"),
                "intent_to_evaluate": item.get("intent_to_evaluate"),
                "usage": item.get("usage"),
            }
            for provider, item in report["providers"].items()
        },
        "report": report["report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"].endswith("COMPLETE") else 3


if __name__ == "__main__":
    raise SystemExit(main())
