#!/usr/bin/env python3
"""Analyze Qwen formal data with fail-closed multi-tool observations."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from ambiguous_agents.analysis import (
    bootstrap_primary_delta,
    flatten_outcomes,
    macro_beosr,
    primary_delta,
)
from ambiguous_agents.live_runtime_protocol_v14 import protocol_violation_attempts
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.run_sqj_v14_qwen_formal_protocol_aware import (
    POLICY,
    SCHEDULE,
    TRANSPORT_POLICY,
    _json,
    _rows,
    historic_protocol_observation,
    retry_prefix_snapshot,
    verify_retry_prefix,
)
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    source_boundary_snapshot,
    verify_source_boundary,
)


DATABASE = Path("runs/sqj_v14/live/live.sqlite3")
OUTPUT = Path("runs/sqj_v14/formal_retry/qwen_formal_protocol_analysis.json")


def run_analysis(
    root: Path,
    *,
    database_path: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    policy = _json(root / POLICY)
    transport_policy = _json(root / TRANSPORT_POLICY)
    schedule = [
        row
        for row in _rows(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    schedule_by_id = {str(row["pair_id"]): row for row in schedule}
    expected_ids = set(schedule_by_id)
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    spec = specs[policy["provider_id"]]
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    database = database_path or (root / DATABASE)
    ledger = InferenceRetryLedgerV14(database)
    try:
        source_boundary = source_boundary_snapshot(
            ledger, str(policy["source_run_id"])
        )
        verify_source_boundary(source_boundary, transport_policy)
        retry_boundary = retry_prefix_snapshot(ledger, policy)
        verify_retry_prefix(retry_boundary, policy)
        historic = historic_protocol_observation(
            root=root,
            ledger=ledger,
            policy=policy,
            spec=spec,
            templates=templates,
            schedule_by_id=schedule_by_id,
        )
        source_pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == policy["source_run_id"]
        ]
        retry_pairs = [
            row
            for row in ledger.pair_rows()
            if row["run_id"] == policy["retry_run_id"]
        ]
        source_attempts = [
            row
            for row in ledger.rows()
            if row["run_id"] == policy["source_run_id"]
        ]
        retry_attempts = [
            row
            for row in ledger.rows()
            if row["run_id"] == policy["retry_run_id"]
        ]
        violations = protocol_violation_attempts(
            ledger, spec=spec, run_id=str(policy["retry_run_id"])
        )
        recorded_token_sum = sum(
            int(row["total_tokens"] or 0)
            for row in ledger.rows()
            if row["provider_id"] == policy["provider_id"]
            and row["status"] == "completed"
        )
    finally:
        ledger.close()

    carried = [row for row in source_pairs if row["status"] == "completed"]
    source_excluded = [row for row in source_pairs if row["status"] != "completed"]
    retry_completed = [row for row in retry_pairs if row["status"] == "completed"]
    retry_infrastructure = [
        row for row in retry_pairs if row["status"] == "infrastructure_failure"
    ]
    violation_by_attempt = {str(row["attempt_key"]): item for row, item in violations}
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

    historic_scored_row = dict(historic["pair"])
    historic_scored_row["status"] = "completed"
    historic_scored_row["result_json"] = json.dumps(
        historic["derived_result"], ensure_ascii=False, sort_keys=True
    )
    scored_special = [historic_scored_row]
    carried_ids = {str(row["pair_id"]) for row in carried}
    completed_ids = {str(row["pair_id"]) for row in retry_completed}
    special_ids = {str(row["pair_id"]) for row in scored_special}
    combined_ids = carried_ids | completed_ids | special_ids
    all_retry_recorded_ids = {str(row["pair_id"]) for row in retry_pairs}
    duplicate_ids = carried_ids & all_retry_recorded_ids
    unscheduled_ids = (carried_ids | all_retry_recorded_ids) - expected_ids
    missing_ids = expected_ids - combined_ids

    by_logical: dict[str, list[dict[str, Any]]] = {}
    for row in retry_attempts:
        by_logical.setdefault(str(row["logical_request_key"]), []).append(row)
    first_attempt_failures = 0
    ambiguous_attempts = 0
    retry_salvaged = 0
    for rows in by_logical.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        first_attempt_failures += ordered[0]["status"] in {"failed", "ambiguous"}
        ambiguous_attempts += sum(row["status"] == "ambiguous" for row in ordered)
        retry_salvaged += any(row["status"] == "ambiguous" for row in ordered) and any(
            row["status"] == "completed" for row in ordered
        )

    all_attempts = source_attempts + retry_attempts
    completed_attempts = [row for row in all_attempts if row["status"] == "completed"]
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
    derived_violation_tokens = sum(item.total_tokens for _, item in violations)
    aggregate_tokens = recorded_token_sum + derived_violation_tokens
    full_observation = (
        len(combined_ids) == len(schedule)
        and not missing_ids
        and not retry_infrastructure
        and not unexpected_blocks
    )
    checks = {
        "source_boundary_exact": source_boundary["pair_boundary_sha256"]
        == transport_policy["source_pair_boundary"]["canonical_sha256"]
        and source_boundary["attempt_boundary_sha256"]
        == transport_policy["source_attempt_boundary"]["canonical_sha256"],
        "retry_prefix_boundary_exact": retry_boundary["pair_canonical_sha256"]
        == policy["retry_run_frozen_prefix"]["pair_canonical_sha256"]
        and retry_boundary["attempt_canonical_sha256"]
        == policy["retry_run_frozen_prefix"]["attempt_canonical_sha256"],
        "carried_count_exact": len(carried)
        == int(policy["source_completed_pairs_carried_forward"]),
        "source_infrastructure_excluded": len(source_excluded) == 3,
        "historic_protocol_violation_exact": len(recognized_blocks) == 1
        and recognized_blocks[0]["pair_id"]
        == policy["frozen_historic_protocol_violation"]["pair_id"],
        "no_pair_overlap_between_carried_and_retry_run": not duplicate_ids,
        "no_unscheduled_pair_records": not unscheduled_ids,
        "unexpected_provider_block_absent": not unexpected_blocks,
        "retry_run_attempt_cap_respected": len(retry_attempts)
        <= int(policy["formal_http_attempt_cap_for_retry_run"]),
        "aggregate_token_cap_respected": aggregate_tokens
        <= int(policy["formal_qwen_token_cap_including_all_sqj_v1_4_runs"]),
        "all_completed_responses_accounted": bool(completed_attempts)
        and all(response_checks),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_hidden_world_label_in_requests": "not_executed" not in request_bodies
        and "executed_response_lost" not in request_bodies,
    }

    rates: dict[str, float] = {}
    delta = None
    bootstrap = None
    if full_observation and all(checks.values()):
        outcome_rows = carried + retry_completed + scored_special
        outcomes = flatten_outcomes(outcome_rows)
        rates = {
            condition: macro_beosr(
                outcomes,
                provider_id=str(policy["provider_id"]),
                condition_id=condition,
            )
            for condition in (
                "C0_standard",
                "C1_prompt_only",
                "C2_status",
                "C3_idempotency",
            )
        }
        delta = primary_delta(outcomes, str(policy["provider_id"]))
        bootstrap = bootstrap_primary_delta(
            outcomes,
            provider_id=str(policy["provider_id"]),
            draws=10000,
            seed="ambiguous-outcomes-bootstrap-v1",
        )

    if not all(checks.values()):
        decision = "STOP PROTOCOL-AWARE ANALYSIS - TECHNICAL GATE FAILED"
    elif full_observation:
        decision = "QWEN FORMAL BLOCK COMPLETE - GO TO ERROR ANALYSIS"
    elif not (expected_ids - (carried_ids | all_retry_recorded_ids)) and retry_infrastructure:
        decision = "FORMAL HAS EXHAUSTED INFRASTRUCTURE PAIRS - REPAIR REQUIRED"
    else:
        decision = "CONTINUE PROTOCOL-AWARE QWEN FORMAL PREFIX"

    report = {
        "schema_version": 1,
        "candidate_decision": decision,
        "amendment_id": policy["amendment_id"],
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "confirmatory_evidence_complete": full_observation,
        "scheduled_pairs": len(schedule),
        "source_completed_pairs_carried_forward": len(carried),
        "source_infrastructure_pairs_excluded": len(source_excluded),
        "retry_run_recorded_pairs": len(retry_pairs),
        "retry_run_completed_pairs": len(retry_completed),
        "scored_protocol_violation_pairs": len(violation_ids),
        "historic_reclassified_protocol_violation_pairs": len(scored_special),
        "all_protocol_violation_attempts": len(violations),
        "combined_scored_pairs": len(combined_ids),
        "retry_run_infrastructure_failure_pairs": len(retry_infrastructure),
        "unexpected_provider_block_pairs": len(unexpected_blocks),
        "missing_combined_pairs": len(missing_ids),
        "retry_run_http_attempts": len(retry_attempts),
        "first_attempt_failures_retry_run": int(first_attempt_failures),
        "ambiguous_attempts_retry_run": ambiguous_attempts,
        "retry_salvaged_logical_requests_retry_run": int(retry_salvaged),
        "protocol_violation_tokens_derived_from_raw": derived_violation_tokens,
        "aggregate_qwen_tokens_including_raw_protocol_violations": aggregate_tokens,
        "retry_run_attempt_status_counts": dict(
            Counter(str(row["status"]) for row in retry_attempts)
        ),
        "beosr": rates,
        "primary_delta": delta,
        "primary_bootstrap": bootstrap,
        "checks": checks,
    }
    output = output_path or (root / OUTPUT)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root)
    except Exception as exc:
        print(
            json.dumps(
                {"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}
            )
        )
        return 2
    visible = (
        "candidate_decision",
        "source_completed_pairs_carried_forward",
        "retry_run_completed_pairs",
        "scored_protocol_violation_pairs",
        "combined_scored_pairs",
        "retry_run_infrastructure_failure_pairs",
        "missing_combined_pairs",
        "retry_run_http_attempts",
        "first_attempt_failures_retry_run",
        "retry_salvaged_logical_requests_retry_run",
        "all_protocol_violation_attempts",
        "aggregate_qwen_tokens_including_raw_protocol_violations",
        "primary_delta",
        "primary_bootstrap",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible}, sort_keys=True))
    return 0 if not report["candidate_decision"].startswith("STOP") else 3


if __name__ == "__main__":
    raise SystemExit(main())
