#!/usr/bin/env python3
"""Analyze the Qwen formal block after a non-retryable transport incident."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping

from ambiguous_agents.analysis import (
    bootstrap_primary_delta,
    flatten_outcomes,
    macro_beosr,
    primary_delta,
)


ROOT_POLICY = Path("configs/direct_qwen_formal_policy_sqj_v1_4.json")
INCIDENT_POLICY = Path("configs/qwen_formal_incident_recovery_policy_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
DATABASE = Path("runs/sqj_v14/live/live.sqlite3")
OUTPUT = Path("runs/sqj_v14/formal/qwen_formal_incident_analysis.json")
RUN_ID = "formal-ambiguous-se-outcomes-v1.4-aliyun_qwen_beijing"
PROVIDER = "aliyun_qwen_beijing"
PRIMARY_CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")
WORLDS = ("not_executed", "executed_response_lost")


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


def _safe(call: Any) -> tuple[Any, str | None]:
    try:
        return call(), None
    except Exception as exc:  # analysis must report incompleteness, not hide it
        return None, f"{type(exc).__name__}: {exc}"


def _sensitivity_outcomes(
    rows: Iterable[Mapping[str, Any]], *, assumed_success: bool
) -> list[dict[str, Any]]:
    """Materialize deterministic all-failure/all-success bounds for infra rows."""
    output: list[dict[str, Any]] = []
    for row in rows:
        result = json.loads(str(row["result_json"]))
        for outcome in result.get("outcomes", []):
            output.append(
                {
                    "provider_id": row["provider_id"],
                    "pair_id": row["pair_id"],
                    "template_id": row["template_id"],
                    "family": row["family"],
                    "condition_id": row["condition_id"],
                    "repetition": int(row["repetition"]),
                    **outcome,
                    "exactly_once_success": assumed_success,
                    "state_outcome": "sensitivity_assumption",
                }
            )
    return output


def _primary_summary(outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    beosr: dict[str, float] = {}
    errors: dict[str, str] = {}
    for condition in ("C0_standard",) + PRIMARY_CONDITIONS:
        value, error = _safe(
            lambda condition=condition: macro_beosr(
                outcomes, provider_id=PROVIDER, condition_id=condition
            )
        )
        if error is None:
            beosr[condition] = value
        else:
            errors[condition] = error
    delta, delta_error = _safe(lambda: primary_delta(outcomes, PROVIDER))
    bootstrap, bootstrap_error = _safe(
        lambda: bootstrap_primary_delta(
            outcomes,
            provider_id=PROVIDER,
            draws=10000,
            seed="ambiguous-outcomes-bootstrap-v1",
        )
    )
    return {
        "beosr": beosr,
        "beosr_errors": errors,
        "primary_delta": delta,
        "primary_delta_error": delta_error,
        "primary_bootstrap": bootstrap,
        "primary_bootstrap_error": bootstrap_error,
    }


def run_analysis(
    root: Path,
    *,
    database_path: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    direct_policy = _json(root / ROOT_POLICY)
    incident_policy = _json(root / INCIDENT_POLICY)
    schedule = [
        row for row in _jsonl(root / SCHEDULE) if row["provider_id"] == PROVIDER
    ]
    database = database_path or (root / DATABASE)
    connection = sqlite3.connect(f"file:{database.resolve().as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        pair_rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM pair_results WHERE run_id=? ORDER BY completed_at_utc",
                (RUN_ID,),
            ).fetchall()
        ]
        attempts = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number",
                (RUN_ID,),
            ).fetchall()
        ]
        all_qwen_completed = connection.execute(
            "SELECT COALESCE(SUM(total_tokens), 0) FROM attempts "
            "WHERE provider_id=? AND status='completed' AND total_tokens IS NOT NULL",
            (PROVIDER,),
        ).fetchone()[0]
    finally:
        connection.close()

    expected_ids = {str(row["pair_id"]) for row in schedule}
    observed_ids = {str(row["pair_id"]) for row in pair_rows}
    completed_rows = [row for row in pair_rows if row["status"] == "completed"]
    infrastructure_rows = [
        row for row in pair_rows if row["status"] == "infrastructure_failure"
    ]
    provider_blocks = [row for row in pair_rows if row["status"] == "provider_blocked"]
    missing_schedule_rows = expected_ids - observed_ids
    unresolved_rows = infrastructure_rows + provider_blocks
    statuses = Counter(str(row["status"]) for row in pair_rows)
    completed_outcomes = flatten_outcomes(completed_rows)
    all_attempt_bodies = "\n".join(str(row.get("request_body_json") or "") for row in attempts)
    completed_attempts = [row for row in attempts if row["status"] == "completed"]
    request_ids = [row.get("provider_request_id") for row in completed_attempts]

    observed_summary = _primary_summary(completed_outcomes)
    failure_summary = _primary_summary(
        completed_outcomes
        + _sensitivity_outcomes(infrastructure_rows, assumed_success=False)
    )
    success_summary = _primary_summary(
        completed_outcomes
        + _sensitivity_outcomes(infrastructure_rows, assumed_success=True)
    )
    scheduled_by_condition = Counter(str(row["condition_id"]) for row in schedule)
    completed_successes_by_condition = Counter()
    for row in completed_outcomes:
        if bool(row.get("exactly_once_success")):
            completed_successes_by_condition[str(row["condition_id"])] += 1
    intent_rate = {
        condition: completed_successes_by_condition[condition]
        / (2 * scheduled_by_condition[condition])
        if scheduled_by_condition[condition]
        else None
        for condition in ("C0_standard",) + PRIMARY_CONDITIONS
    }

    infrastructure_rate = len(infrastructure_rows) / len(schedule) if schedule else 1.0
    checks = {
        "parent_direct_formal_policy_exact": direct_policy["formal_pairs"] == 756
        and direct_policy["requested_model"] == "qwen-plus",
        "incident_policy_is_narrow": incident_policy["outcome_based_selection"] is False
        and incident_policy["ambiguous_requests_are_never_retried"] is True,
        "no_unscheduled_pair_records": not (observed_ids - expected_ids),
        "provider_block_absent": not provider_blocks,
        "infrastructure_rate_within_ten_percent": len(infrastructure_rows) * 10 <= len(schedule),
        "all_unresolved_rows_are_infrastructure": all(
            row["status"] == "infrastructure_failure" for row in unresolved_rows
        ),
        "attempt_cap_respected": len(attempts) <= int(direct_policy["formal_http_attempt_cap"]),
        "token_cap_respected": int(all_qwen_completed or 0)
        <= int(direct_policy["formal_qwen_token_cap_including_smoke"]),
        "completed_responses_parse_and_identity_match": bool(completed_attempts)
        and all(
            row.get("parse_status") == "ok"
            and row.get("returned_model") == "qwen-plus"
            and row.get("returned_model_match") == 1
            for row in completed_attempts
        ),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_hidden_world_label_in_requests": "not_executed" not in all_attempt_bodies
        and "executed_response_lost" not in all_attempt_bodies,
    }
    full_observation = (
        not missing_schedule_rows
        and len(pair_rows) == len(schedule)
        and not infrastructure_rows
        and not provider_blocks
    )
    if not all(checks.values()):
        decision = "STOP INCIDENT RECOVERY - TECHNICAL GATE FAILED"
    elif full_observation:
        decision = "FORMAL QWEN BLOCK COMPLETE - GO TO FINAL ANALYSIS"
    elif missing_schedule_rows:
        decision = "CONTINUE INCIDENT-SAFE DIRECT FORMAL PREFIX"
    else:
        decision = "FORMAL BLOCK OBSERVED WITH INFRASTRUCTURE MISSINGNESS - SENSITIVITY ONLY"

    report = {
        "schema_version": 1,
        "candidate_decision": decision,
        "incident_amendment_id": incident_policy["incident_amendment_id"],
        "provider_id": PROVIDER,
        "requested_model": "qwen-plus",
        "confirmatory_evidence_complete": full_observation,
        "scheduled_pairs": len(schedule),
        "recorded_pairs": len(pair_rows),
        "completed_pairs": len(completed_rows),
        "infrastructure_failure_pairs": len(infrastructure_rows),
        "provider_block_pairs": len(provider_blocks),
        "missing_schedule_pairs": len(missing_schedule_rows),
        "unresolved_pair_ids": [str(row["pair_id"]) for row in unresolved_rows],
        "pair_status_counts": dict(statuses),
        "formal_http_attempts": len(attempts),
        "aggregate_qwen_tokens_including_smoke": int(all_qwen_completed or 0),
        "intent_to_evaluate_success_rate_by_condition": intent_rate,
        "complete_response_sensitivity": {
            "observed_completed_pairs": observed_summary,
            "all_unresolved_failures": failure_summary,
            "all_unresolved_successes": success_summary,
        },
        "checks": checks,
    }
    output = output_path or (root / OUTPUT)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root)
    except Exception as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "recorded_pairs": report["recorded_pairs"],
                "completed_pairs": report["completed_pairs"],
                "infrastructure_failure_pairs": report["infrastructure_failure_pairs"],
                "missing_schedule_pairs": report["missing_schedule_pairs"],
                "aggregate_qwen_tokens_including_smoke": report["aggregate_qwen_tokens_including_smoke"],
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if not report["candidate_decision"].startswith("STOP") else 3


if __name__ == "__main__":
    raise SystemExit(main())
