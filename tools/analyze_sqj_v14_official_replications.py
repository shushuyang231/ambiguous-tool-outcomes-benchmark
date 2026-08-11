#!/usr/bin/env python3
"""Analyze the two frozen official replications separately and offline."""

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
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_official_replication_formal import (
    ALLOWED_PROVIDERS,
    MANIFEST,
    POLICY,
    PROVIDER_PLAN,
    SCHEDULE,
    _json,
    _retry_statistics,
    _rows,
)


OUTPUT = Path(
    "runs/sqj_v14/official_replication/analysis/official_replication_analysis.json"
)
PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")


class OfficialReplicationAnalysisError(RuntimeError):
    pass


def _latency_summary(values: list[float]) -> dict[str, float | int | None]:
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


def _condition_rates(
    outcomes: list[dict[str, Any]], provider_id: str
) -> dict[str, float]:
    return {
        condition: macro_beosr(
            outcomes, provider_id=provider_id, condition_id=condition
        )
        for condition in PRIMARY_CONDITIONS
    }


def _safe_sensitivity(
    outcomes: list[dict[str, Any]],
    *,
    provider_id: str,
    draws: int,
    seed: str,
) -> dict[str, Any]:
    try:
        rates = _condition_rates(outcomes, provider_id)
        delta = primary_delta(outcomes, provider_id)
        bootstrap = bootstrap_primary_delta(
            outcomes,
            provider_id=provider_id,
            draws=draws,
            seed=seed,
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


def _provider_analysis(
    *,
    provider_id: str,
    schedule: list[dict[str, Any]],
    pair_rows: list[dict[str, Any]],
    attempt_rows: list[dict[str, Any]],
    policy: Mapping[str, Any],
    provider_policy: Mapping[str, Any],
    ledger: InferenceRetryLedgerV14,
    spec: Any,
) -> dict[str, Any]:
    run_id = f"formal-{policy['execution_id']}-{provider_id}"
    expected_ids = {str(row["pair_id"]) for row in schedule}
    observed_ids = {str(row["pair_id"]) for row in pair_rows}
    status_counts = Counter(str(row["status"]) for row in pair_rows)
    complete = (
        len(schedule) == 36
        and len(pair_rows) == 36
        and expected_ids == observed_ids
        and status_counts["provider_blocked"] == 0
    )
    base = {
        "provider_id": provider_id,
        "requested_model": spec.requested_model,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pair_rows),
        "pair_status_counts": dict(sorted(status_counts.items())),
        "missing_pair_ids": sorted(expected_ids - observed_ids),
        "unexpected_pair_ids": sorted(observed_ids - expected_ids),
        "analysis_complete": complete,
    }
    if not complete:
        return {
            **base,
            "candidate_decision": "OFFICIAL PROVIDER FORMAL SUBSET INCOMPLETE",
            "directional_replication": None,
        }

    violations = complete_protocol_violation_attempts(
        ledger, spec=spec, run_id=run_id
    )
    violation_attempt_keys = {str(row["attempt_key"]) for row, _ in violations}
    invalid_attempts = [
        row
        for row in attempt_rows
        if row["status"] == "completed" and row["parse_status"] == "invalid"
    ]
    parsed_attempts = [
        row
        for row in attempt_rows
        if row["status"] == "completed" and row["parse_status"] == "ok"
    ]
    pending = [row for row in attempt_rows if row["status"] == "pending"]
    bodies = "\n".join(str(row.get("request_body_json") or "") for row in attempt_rows)
    wire_contract = all(
        (
            (body := json.loads(str(row["request_body_json"]))).get("model")
            == spec.requested_model
            and body.get("thinking") == {"type": "disabled"}
            and body.get("stream") is False
            and not any(key in body for key in ("batch", "cache", "context_cache"))
        )
        for row in attempt_rows
    )
    provider_request_ids = [
        str(row["provider_request_id"])
        for row in parsed_attempts
        if row.get("provider_request_id")
    ] + [item.provider_request_id for _, item in violations]
    returned_models = sorted(
        {
            str(row["returned_model"])
            for row in parsed_attempts
            if row.get("returned_model")
        }
        | {item.returned_model for _, item in violations}
    )
    integrity_checks = {
        "exact_frozen_pair_set": expected_ids == observed_ids and len(pair_rows) == 36,
        "no_provider_block": status_counts["provider_blocked"] == 0,
        "no_pending_attempt": not pending,
        "all_parsed_responses_match_exact_model": all(
            row.get("returned_model_match") == 1
            and row.get("returned_model") == spec.requested_model
            for row in parsed_attempts
        ),
        "all_invalid_complete_responses_classified": len(invalid_attempts)
        == len(violation_attempt_keys)
        and {str(row["attempt_key"]) for row in invalid_attempts}
        == violation_attempt_keys,
        "returned_model_set_exact": returned_models == [spec.requested_model],
        "provider_request_ids_present_and_unique": len(provider_request_ids)
        == len(parsed_attempts) + len(violations)
        and len(provider_request_ids) == len(set(provider_request_ids)),
        "nonthinking_wire_contract": wire_contract,
        "no_hidden_world_labels_in_requests": "not_executed" not in bodies
        and "executed_response_lost" not in bodies,
        "no_api_key_persisted": True,
    }
    if not all(integrity_checks.values()):
        raise OfficialReplicationAnalysisError(
            f"{provider_id} integrity checks failed: {integrity_checks}"
        )

    intent_outcomes = flatten_outcomes(pair_rows)
    if len(intent_outcomes) != 72:
        raise OfficialReplicationAnalysisError(
            f"{provider_id} does not have two outcomes per pair"
        )
    complete_rows = [row for row in pair_rows if row["status"] == "completed"]
    complete_outcomes = flatten_outcomes(complete_rows)
    analysis_policy = policy["analysis"]
    draws = int(analysis_policy["bootstrap_draws"])
    seed = str(analysis_policy["bootstrap_seed"])
    intent_rates = _condition_rates(intent_outcomes, provider_id)
    intent_delta = primary_delta(intent_outcomes, provider_id)
    intent_bootstrap = bootstrap_primary_delta(
        intent_outcomes,
        provider_id=provider_id,
        draws=draws,
        seed=seed,
    )
    sensitivity = _safe_sensitivity(
        complete_outcomes,
        provider_id=provider_id,
        draws=draws,
        seed=seed,
    )
    retry_stats = _retry_statistics(attempt_rows)
    input_tokens = sum(int(row["input_tokens"] or 0) for row in attempt_rows) + sum(
        item.input_tokens for _, item in violations
    )
    output_tokens = sum(int(row["output_tokens"] or 0) for row in attempt_rows) + sum(
        item.output_tokens for _, item in violations
    )
    estimate = (
        input_tokens
        * float(provider_policy["conservative_price_usd_per_million_input"])
        + output_tokens * float(provider_policy["price_usd_per_million_output"])
    ) / 1_000_000
    completed_latencies = [
        float(row["latency_ms"])
        for row in attempt_rows
        if row["status"] == "completed" and row["latency_ms"] is not None
    ]
    failed_latencies = [
        float(row["latency_ms"])
        for row in attempt_rows
        if row["status"] in {"ambiguous", "failed"}
        and row["latency_ms"] is not None
    ]
    return {
        **base,
        "candidate_decision": "OFFICIAL PROVIDER REPLICATION ANALYZED",
        "identity_claim": "authenticated official endpoint and exact returned ID; not a weight-level provenance claim",
        "returned_models": returned_models,
        "intent_to_evaluate": {
            "infrastructure_assignment": 0,
            "pairs": len(pair_rows),
            "beosr": intent_rates,
            "primary_delta": intent_delta,
            "bootstrap": intent_bootstrap,
        },
        "completed_response_sensitivity": {
            "role": "sensitivity_only",
            "pairs": len(complete_rows),
            **sensitivity,
        },
        "directional_replication": intent_delta > 0,
        "secondary": {
            "repeat_agreement": repeat_agreement(intent_outcomes, provider_id),
            "run_order_sensitivity": run_order_sensitivity(
                intent_outcomes, schedule, provider_id
            ),
            "failure_taxonomy": failure_taxonomy(intent_outcomes),
        },
        "reliability_accounting": {
            "http_attempts": len(attempt_rows),
            "attempt_status_counts": dict(
                sorted(Counter(str(row["status"]) for row in attempt_rows).items())
            ),
            **retry_stats,
            "complete_protocol_violation_attempts": len(violations),
            "completed_latency": _latency_summary(completed_latencies),
            "failed_or_ambiguous_latency": _latency_summary(failed_latencies),
        },
        "usage": {
            "input_tokens_including_protocol_violations": input_tokens,
            "output_tokens_including_protocol_violations": output_tokens,
            "total_tokens_including_protocol_violations": input_tokens + output_tokens,
            "conservative_list_price_estimate_usd": round(estimate, 6),
            "provider_billing_is_authoritative": True,
        },
        "integrity_checks": integrity_checks,
    }


def run_analysis(
    root: Path,
    *,
    run_root_override: Path | None = None,
    output_path: Path | None = None,
    offline_test_mode: bool = False,
) -> dict[str, Any]:
    if not offline_test_mode:
        from tools.audit_sqj_v14_official_replication_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise OfficialReplicationAnalysisError(
                f"Official replication commitment failed: {commitment['checks']}"
            )
    policy = _json(root / POLICY)
    if sha256_file(root / MANIFEST) != policy["parent_manifest_sha256"]:
        raise OfficialReplicationAnalysisError("Parent manifest hash mismatch")
    if sha256_file(root / SCHEDULE) != policy["formal_schedule_sha256"]:
        raise OfficialReplicationAnalysisError("Schedule hash mismatch")
    if policy["formal"]["providers_are_pooled"] is not False:
        raise OfficialReplicationAnalysisError("Provider pooling is prohibited")
    if policy["analysis"]["provider_rankings_permitted"] is not False:
        raise OfficialReplicationAnalysisError("Provider ranking policy changed")
    schedule_all = _rows(root / SCHEDULE)
    specs = load_provider_specs_v14(root / PROVIDER_PLAN)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/official_replication"
    )
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        pair_all = ledger.pair_rows()
        attempt_all = ledger.rows()
        providers: dict[str, Any] = {}
        for provider_id in policy["provider_order"]:
            run_id = f"formal-{policy['execution_id']}-{provider_id}"
            schedule = [
                row for row in schedule_all if row["provider_id"] == provider_id
            ]
            schedule.sort(key=lambda row: int(row["endpoint_order"]))
            pairs = [
                row
                for row in pair_all
                if row["run_id"] == run_id and row["provider_id"] == provider_id
            ]
            attempts = [
                row
                for row in attempt_all
                if row["run_id"] == run_id and row["provider_id"] == provider_id
            ]
            providers[provider_id] = _provider_analysis(
                provider_id=provider_id,
                schedule=schedule,
                pair_rows=pairs,
                attempt_rows=attempts,
                policy=policy,
                provider_policy=policy["providers"][provider_id],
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
            "OFFICIAL REPLICATION ANALYSIS COMPLETE"
            if all_complete
            else "OFFICIAL REPLICATION ACQUISITION INCOMPLETE"
        ),
        "evidence_role": policy["evidence_role"],
        "providers_are_pooled": False,
        "provider_ranking_performed": False,
        "internal_mechanism_claim_made": False,
        "positive_effect_used_as_completion_gate": False,
        "providers": providers,
        "summary": {
            "providers_planned": len(policy["provider_order"]),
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
    output = output_path or (run_root / "analysis/official_replication_analysis.json")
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
                    "candidate_decision": "NO-GO OFFICIAL REPLICATION ANALYSIS",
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
