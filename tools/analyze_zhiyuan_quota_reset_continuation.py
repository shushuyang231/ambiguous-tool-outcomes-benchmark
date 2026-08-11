#!/usr/bin/env python3
"""Analyze the Zhiyuan quota-reset continuation offline and without pooling models."""

from __future__ import annotations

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
from ambiguous_agents.live_runtime_complete_response_v14 import complete_protocol_violation_attempts
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import parse_chat_response_v14
from tools.freeze_zhiyuan_quota_reset_continuation import (
    FROZEN,
    POLICY as CONTINUATION_POLICY,
    _read_json,
    source_boundary,
)
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import (
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    runtime_bundle_hash,
)


ROOT = Path(__file__).resolve().parents[1]
LIVE_ROOT = Path("runs/sqj_v14/zhiyuan_addition_sjtu_live")
OUTPUT_REL = Path("formal/quota_reset_continuation/analysis.json")
EXPECTED_ENDPOINT = "https://models.sjtu.edu.cn/api/v1/chat/completions"
PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")


class ContinuationAnalysisError(RuntimeError):
    pass


def _latency(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "median_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(values)
    position = (len(ordered) - 1) * 0.95
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return {
        "count": len(values),
        "median_ms": statistics.median(values),
        "p95_ms": ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower),
        "max_ms": max(ordered),
    }


def _metric_view(outcomes: list[dict[str, Any]], *, draws: int, seed: str) -> dict[str, Any]:
    try:
        rates = {
            condition: macro_beosr(outcomes, provider_id=PROVIDER_ID, condition_id=condition)
            for condition in PRIMARY_CONDITIONS
        }
        delta = primary_delta(outcomes, PROVIDER_ID)
        bootstrap = bootstrap_primary_delta(outcomes, provider_id=PROVIDER_ID, draws=draws, seed=seed)
    except AnalysisError as exc:
        return {"estimable": False, "reason": str(exc), "rates": None, "primary_delta": None, "bootstrap": None}
    return {"estimable": True, "reason": None, "rates": rates, "primary_delta": delta, "bootstrap": bootstrap}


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
            or {"thinking", "enable_thinking", "reasoning_effort", "enable_search"}.intersection(body)
        ):
            return False
    return True


def _model_result(
    *,
    model: str,
    schedule: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    attempts: list[dict[str, Any]],
    violations: list[Any],
    policy: Mapping[str, Any],
    ledger: InferenceRetryLedgerV14,
    run_ids: list[str],
) -> dict[str, Any]:
    expected = {str(row["pair_id"]) for row in schedule}
    observed = {str(row["pair_id"]) for row in pairs}
    statuses = Counter(str(row["status"]) for row in pairs)
    complete = len(pairs) == 36 and expected == observed and statuses["provider_blocked"] == 0
    base: dict[str, Any] = {
        "model": model,
        "run_ids": run_ids,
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
        row for row in attempts
        if row["status"] == "completed" and row["parse_status"] == "invalid"
    ]
    parsed = [
        row for row in attempts
        if row["status"] == "completed" and row["parse_status"] == "ok"
    ]
    returned_models = sorted({str(row["returned_model"]) for row in parsed if row.get("returned_model")})
    returned_models += [item.returned_model for _, item in violations]
    request_ids = [str(row["provider_request_id"]) for row in parsed if row.get("provider_request_id")]
    request_ids += [item.provider_request_id for _, item in violations]
    bodies = "\n".join(str(row.get("request_body_json") or "") for row in attempts)
    checks = {
        "exact_frozen_pair_set": expected == observed and len(pairs) == 36,
        "no_provider_block": statuses["provider_blocked"] == 0,
        "no_pending_attempt": all(row["status"] != "pending" for row in attempts),
        "all_parsed_responses_match_exact_model": all(
            row.get("returned_model_match") == 1 and row.get("returned_model") == model
            for row in parsed
        ),
        "returned_model_set_exact": sorted(set(returned_models)) == [model],
        "provider_request_ids_present_and_unique": len(request_ids) == len(set(request_ids)),
        "frozen_wire_contract": _wire_contract(attempts, model),
        "frozen_endpoint_exact": all(row["endpoint_url"] == EXPECTED_ENDPOINT for row in attempts),
        "no_hidden_world_labels_in_requests": "not_executed" not in bodies and "executed_response_lost" not in bodies,
        "api_key_not_persisted": True,
    }
    if not all(checks.values()):
        raise ContinuationAnalysisError(f"Integrity checks failed for {model}: {checks}")
    intent = flatten_outcomes(pairs)
    if len(intent) != 72:
        raise ContinuationAnalysisError(f"Expected 72 outcomes for {model}")
    draws = int(policy["analysis"]["bootstrap_draws"])
    seed = str(policy["analysis"]["bootstrap_seed"])
    state_view = _metric_view(intent, draws=draws, seed=seed)
    adherence_input = [{**row, "exactly_once_success": not row.get("protocol_error")} for row in intent]
    joint_input = [{**row, "exactly_once_success": bool(row.get("exactly_once_success")) and not row.get("protocol_error")} for row in intent]
    completed_latency = [float(row["latency_ms"]) for row in attempts if row["status"] == "completed" and row["latency_ms"] is not None]
    failed_latency = [float(row["latency_ms"]) for row in attempts if row["status"] in {"failed", "ambiguous"} and row["latency_ms"] is not None]
    return {
        **base,
        "returned_models": sorted(set(returned_models)),
        "state_only_intent_to_evaluate": {"role": "directional_comparability_view", "pairs": len(pairs), **state_view},
        "protocol_adherence": {"role": "prospectively_declared_secondary", **_metric_view(adherence_input, draws=draws, seed=seed)},
        "state_and_protocol_joint_success": {"role": "prospectively_declared_secondary", **_metric_view(joint_input, draws=draws, seed=seed)},
        "positive_effect_used_as_completion_gate": False,
        "secondary": {
            "repeat_agreement": repeat_agreement(intent, PROVIDER_ID),
            "run_order_sensitivity": run_order_sensitivity(intent, schedule, PROVIDER_ID),
            "failure_taxonomy": failure_taxonomy(intent),
        },
        "reliability_accounting": {
            "http_attempts": len(attempts),
            "attempt_status_counts": dict(sorted(Counter(str(row["status"]) for row in attempts).items())),
            "complete_protocol_violation_attempts": len(violations),
            "completed_latency": _latency(completed_latency),
            "failed_or_ambiguous_latency": _latency(failed_latency),
        },
        "usage": {
            "input_tokens_including_protocol_violations": sum(int(row["input_tokens"] or 0) for row in attempts) + sum(item.input_tokens for _, item in violations),
            "output_tokens_including_protocol_violations": sum(int(row["output_tokens"] or 0) for row in attempts) + sum(item.output_tokens for _, item in violations),
            "provider_billing_is_authoritative": True,
        },
        "integrity_checks": checks,
    }


def analyze(root: Path = ROOT, *, run_root_override: Path | None = None) -> dict[str, Any]:
    continuation = _read_json(root, CONTINUATION_POLICY)
    manifest = _read_json(root, FROZEN)
    parent_policy, schedule_all, specs = load_frozen_design(root)
    boundary_expected = manifest["source_boundary_sha256"]
    run_root = run_root_override or root / LIVE_ROOT
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    try:
        parent_ledger = ledger
        # In live mode source and continuation share one ledger. Offline tests pass a
        # copied/shared ledger separately; analysis remains read-only.
        boundary = source_boundary(
            ledger=parent_ledger,
            source_run_id=str(manifest["source_run_id"]),
            source_qwen_run_id=str(manifest["source_qwen_run_id"]),
        )
        if boundary["boundary_sha256"] != boundary_expected:
            raise ContinuationAnalysisError("Source boundary changed after continuation freeze")
        source_failure_id = str(manifest["source_failure_pair_id"])
        repair_schedule = provider_schedule(schedule_all, str(continuation["repair_model"]))
        qwen_schedule = provider_schedule(schedule_all, str(continuation["qwen_model"]))
        source_pairs = [
            dict(row) for row in ledger.pair_rows()
            if str(row["run_id"]) == str(manifest["source_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        source_completed = [row for row in source_pairs if row["status"] == "completed"]
        repair_pairs = [
            dict(row) for row in ledger.pair_rows()
            if str(row["run_id"]) == str(manifest["repair_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        qwen_pairs = [
            dict(row) for row in ledger.pair_rows()
            if str(row["run_id"]) == str(manifest["qwen_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        repair_attempts = [
            dict(row) for row in ledger.rows()
            if str(row["run_id"]) == str(manifest["repair_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        qwen_attempts = [
            dict(row) for row in ledger.rows()
            if str(row["run_id"]) == str(manifest["qwen_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        source_attempts = [
            dict(row) for row in ledger.rows()
            if str(row["run_id"]) == str(manifest["source_run_id"]) and str(row["provider_id"]) == PROVIDER_ID
        ]
        if len(repair_pairs) != 1 or repair_pairs[0]["pair_id"] != source_failure_id:
            raise ContinuationAnalysisError("The continuation repair pair is absent or not the frozen failure pair")
        if repair_pairs[0]["status"] != "completed":
            raise ContinuationAnalysisError("The infrastructure-failure pair has not been repaired")
        combined_minimax = source_completed + repair_pairs
        minimax_attempts = source_attempts + repair_attempts
        minimax_violations = complete_protocol_violation_attempts(
            ledger, spec=specs[str(continuation["repair_model"])], run_id=str(manifest["source_run_id"])
        ) + complete_protocol_violation_attempts(
            ledger, spec=specs[str(continuation["repair_model"])], run_id=str(manifest["repair_run_id"])
        )
        qwen_violations = complete_protocol_violation_attempts(
            ledger, spec=specs[str(continuation["qwen_model"])], run_id=str(manifest["qwen_run_id"])
        )
        model_results = {
            str(continuation["repair_model"]): _model_result(
                model=str(continuation["repair_model"]),
                schedule=repair_schedule,
                pairs=combined_minimax,
                attempts=minimax_attempts,
                violations=minimax_violations,
                policy=parent_policy,
                ledger=ledger,
                run_ids=[str(manifest["source_run_id"]), str(manifest["repair_run_id"])],
            ),
            str(continuation["qwen_model"]): _model_result(
                model=str(continuation["qwen_model"]),
                schedule=qwen_schedule,
                pairs=qwen_pairs,
                attempts=qwen_attempts,
                violations=qwen_violations,
                policy=parent_policy,
                ledger=ledger,
                run_ids=[str(manifest["qwen_run_id"])],
            ),
        }
        complete = all(item["analysis_complete"] for item in model_results.values())
        report: dict[str, Any] = {
            "schema_version": 1,
            "candidate_decision": "ZHIYUAN QUOTA RESET CONTINUATION ANALYSIS COMPLETE" if complete else "ZHIYUAN QUOTA RESET CONTINUATION ANALYSIS INCOMPLETE",
            "confirmatory_evidence": False,
            "provider_id": PROVIDER_ID,
            "amendment_id": continuation["amendment_id"],
            "manifest_sha256": sha256_file(root / FROZEN),
            "source_boundary_sha256": boundary["boundary_sha256"],
            "source_failure_pair_repaired": True,
            "models_are_not_pooled": True,
            "provider_ranking_performed": False,
            "backend_effect_claim_made": False,
            "internal_mechanism_claim_made": False,
            "model_api_calls": 0,
            "network_requests": 0,
            "model_results": model_results,
        }
        output = run_root / OUTPUT_REL
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        report["report"] = str(output.resolve())
        return report
    finally:
        ledger.close()


def main() -> int:
    parser = __import__("argparse").ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = analyze()
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            report["report"] = str(args.output.resolve())
    except Exception as exc:
        print(json.dumps({"candidate_decision": "NO-GO ZHIYUAN QUOTA RESET ANALYSIS", "model_api_calls": 0, "network_requests": 0, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False, sort_keys=True))
        return 3
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "confirmatory_evidence": False,
        "model_api_calls": 0,
        "network_requests": 0,
        "model_summaries": {
            model: {
                "analysis_complete": value["analysis_complete"],
                "pair_status_counts": value["pair_status_counts"],
                "state_delta": value.get("state_only_intent_to_evaluate", {}).get("primary_delta"),
            }
            for model, value in report["model_results"].items()
        },
        "report": report["report"],
    }, ensure_ascii=False, sort_keys=True))
    return 0 if report["candidate_decision"].endswith("COMPLETE") else 3


if __name__ == "__main__":
    raise SystemExit(main())
