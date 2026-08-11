#!/usr/bin/env python3
"""Analyze the carried-forward plus transport-retry Qwen formal dataset."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from ambiguous_agents.analysis import (
    bootstrap_primary_delta,
    flatten_outcomes,
    macro_beosr,
    primary_delta,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    source_boundary_snapshot,
    verify_source_boundary,
)


POLICY = Path("configs/qwen_formal_transport_retry_policy_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
DATABASE = Path("runs/sqj_v14/live/live.sqlite3")
OUTPUT = Path("runs/sqj_v14/formal_retry/qwen_formal_retry_analysis.json")


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _rows(
    connection: sqlite3.Connection, query: str, params: tuple[Any, ...]
) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def run_analysis(
    root: Path,
    *,
    database_path: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    policy = _json(root / POLICY)
    schedule = [
        row
        for row in _jsonl(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    expected_ids = {str(row["pair_id"]) for row in schedule}
    database = database_path or (root / DATABASE)

    boundary_ledger = InferenceRetryLedgerV14(database)
    try:
        boundary = source_boundary_snapshot(
            boundary_ledger, str(policy["source_run_id"])
        )
        verify_source_boundary(boundary, policy)
    finally:
        boundary_ledger.close()

    connection = sqlite3.connect(f"file:{database.resolve().as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        source_pairs = _rows(
            connection,
            "SELECT * FROM pair_results WHERE run_id=? ORDER BY pair_id",
            (policy["source_run_id"],),
        )
        new_pairs = _rows(
            connection,
            "SELECT * FROM pair_results WHERE run_id=? ORDER BY pair_id",
            (policy["new_run_id"],),
        )
        source_attempts = _rows(
            connection,
            "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number",
            (policy["source_run_id"],),
        )
        new_attempts = _rows(
            connection,
            "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number",
            (policy["new_run_id"],),
        )
        aggregate_qwen_tokens = int(
            connection.execute(
                "SELECT COALESCE(SUM(total_tokens), 0) FROM attempts "
                "WHERE provider_id=? AND status='completed' AND total_tokens IS NOT NULL",
                (policy["provider_id"],),
            ).fetchone()[0]
            or 0
        )
    finally:
        connection.close()

    carried = [row for row in source_pairs if row["status"] == "completed"]
    source_excluded = [row for row in source_pairs if row["status"] != "completed"]
    new_completed = [row for row in new_pairs if row["status"] == "completed"]
    new_infrastructure = [
        row for row in new_pairs if row["status"] == "infrastructure_failure"
    ]
    new_provider_blocks = [
        row for row in new_pairs if row["status"] == "provider_blocked"
    ]
    carried_ids = {str(row["pair_id"]) for row in carried}
    new_completed_ids = {str(row["pair_id"]) for row in new_completed}
    combined_ids = carried_ids | new_completed_ids
    duplicate_ids = carried_ids & {str(row["pair_id"]) for row in new_pairs}
    all_new_recorded_ids = {str(row["pair_id"]) for row in new_pairs}
    unscheduled_ids = (carried_ids | all_new_recorded_ids) - expected_ids
    missing_ids = expected_ids - combined_ids

    by_logical: dict[str, list[dict[str, Any]]] = {}
    for row in new_attempts:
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

    all_attempts = source_attempts + new_attempts
    completed_attempts = [row for row in all_attempts if row["status"] == "completed"]
    request_ids = [
        str(row["provider_request_id"])
        for row in completed_attempts
        if row["provider_request_id"]
    ]
    request_bodies = "\n".join(
        str(row.get("request_body_json") or "") for row in all_attempts
    )
    full_observation = (
        len(combined_ids) == len(schedule)
        and not missing_ids
        and not new_infrastructure
        and not new_provider_blocks
    )
    checks = {
        "source_boundary_exact": boundary["pair_boundary_sha256"]
        == policy["source_pair_boundary"]["canonical_sha256"]
        and boundary["attempt_boundary_sha256"]
        == policy["source_attempt_boundary"]["canonical_sha256"],
        "carried_count_exact": len(carried)
        == policy["source_pair_boundary"]["completed_pairs_carried_forward"],
        "source_infrastructure_excluded": len(source_excluded)
        == policy["source_pair_boundary"][
            "infrastructure_failures_excluded_and_rescheduled"
        ],
        "no_pair_overlap_between_carried_and_new": not duplicate_ids,
        "no_unscheduled_pair_records": not unscheduled_ids,
        "provider_block_absent": not new_provider_blocks,
        "new_run_attempt_cap_respected": len(new_attempts)
        <= int(policy["formal_http_attempt_cap_for_new_run"]),
        "aggregate_token_cap_respected": aggregate_qwen_tokens
        <= int(policy["formal_qwen_token_cap_including_all_sqj_v1_4_runs"]),
        "completed_responses_parse_and_identity_match": bool(completed_attempts)
        and all(
            row["parse_status"] == "ok"
            and row["returned_model"] == "qwen-plus"
            and row["returned_model_match"] == 1
            for row in completed_attempts
        ),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_hidden_world_label_in_requests": "not_executed" not in request_bodies
        and "executed_response_lost" not in request_bodies,
    }

    rates: dict[str, float] = {}
    delta = None
    bootstrap = None
    if full_observation and all(checks.values()):
        outcomes = flatten_outcomes(carried + new_completed)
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
        decision = "STOP TRANSPORT-RETRY ANALYSIS - TECHNICAL GATE FAILED"
    elif full_observation:
        decision = "AMENDED QWEN FORMAL BLOCK COMPLETE - GO TO FINAL ANALYSIS"
    elif new_provider_blocks:
        decision = "STOP TRANSPORT-RETRY ANALYSIS - PROVIDER BLOCK"
    elif not (expected_ids - (carried_ids | all_new_recorded_ids)) and new_infrastructure:
        decision = "FORMAL HAS EXHAUSTED INFRASTRUCTURE PAIRS - REPAIR REQUIRED"
    else:
        decision = "CONTINUE AMENDED QWEN FORMAL PREFIX"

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
        "new_run_recorded_pairs": len(new_pairs),
        "new_run_completed_pairs": len(new_completed),
        "combined_completed_pairs": len(combined_ids),
        "new_run_infrastructure_failure_pairs": len(new_infrastructure),
        "new_run_provider_block_pairs": len(new_provider_blocks),
        "missing_combined_pairs": len(missing_ids),
        "new_run_http_attempts": len(new_attempts),
        "first_attempt_failures_new_run": int(first_attempt_failures),
        "ambiguous_attempts_new_run": ambiguous_attempts,
        "retry_salvaged_logical_requests_new_run": int(retry_salvaged),
        "aggregate_qwen_tokens_including_smoke_and_old_run": aggregate_qwen_tokens,
        "new_run_attempt_status_counts": dict(
            Counter(str(row["status"]) for row in new_attempts)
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
        "new_run_completed_pairs",
        "combined_completed_pairs",
        "new_run_infrastructure_failure_pairs",
        "missing_combined_pairs",
        "new_run_http_attempts",
        "first_attempt_failures_new_run",
        "ambiguous_attempts_new_run",
        "retry_salvaged_logical_requests_new_run",
        "aggregate_qwen_tokens_including_smoke_and_old_run",
        "primary_delta",
        "primary_bootstrap",
        "report",
    )
    print(json.dumps({key: report[key] for key in visible}, sort_keys=True))
    return 0 if not report["candidate_decision"].startswith("STOP") else 3


if __name__ == "__main__":
    raise SystemExit(main())
