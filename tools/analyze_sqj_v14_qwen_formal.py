#!/usr/bin/env python3
"""Analyze direct-Qwen formal results without model or network calls."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from ambiguous_agents.analysis import bootstrap_primary_delta, flatten_outcomes, macro_beosr, primary_delta


def _rows(connection: sqlite3.Connection, query: str, params: tuple) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def run_analysis(root: Path) -> dict[str, Any]:
    policy = json.loads((root / "configs/direct_qwen_formal_policy_sqj_v1_4.json").read_text(encoding="utf-8"))
    schedule = [
        json.loads(line) for line in (root / "protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    schedule = [row for row in schedule if row["provider_id"] == policy["provider_id"]]
    run_id = "formal-ambiguous-se-outcomes-v1.4-aliyun_qwen_beijing"
    database = root / "runs/sqj_v14/live/live.sqlite3"
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        pairs = _rows(connection, "SELECT * FROM pair_results WHERE run_id=? ORDER BY completed_at_utc", (run_id,))
        attempts = _rows(connection, "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number", (run_id,))
    finally:
        connection.close()
    outcomes = flatten_outcomes(pairs)
    completed = [row for row in pairs if row["status"] == "completed"]
    statuses = Counter(row["status"] for row in pairs)
    complete = len(pairs) == int(policy["formal_pairs"]) and len(completed) == len(pairs)
    attempts_completed = [row for row in attempts if row["status"] == "completed"]
    request_ids = [row["provider_request_id"] for row in attempts_completed if row["provider_request_id"]]
    bodies = "\n".join(str(row["request_body_json"]) for row in attempts)
    checks = {
        "all_qwen_formal_pairs_present": len(pairs) == int(policy["formal_pairs"]),
        "all_pairs_completed": complete,
        "no_infrastructure_failure": statuses["infrastructure_failure"] == 0,
        "no_provider_block": statuses["provider_blocked"] == 0,
        "no_ambiguous_attempt": all(row["status"] != "ambiguous" for row in attempts),
        "attempt_cap_respected": len(attempts) <= int(policy["formal_http_attempt_cap"]),
        "token_cap_respected": sum(int(row["total_tokens"] or 0) for row in attempts if row["status"] == "completed") <= int(policy["formal_qwen_token_cap_including_smoke"]),
        "all_completed_parse_and_identity_match": bool(attempts_completed) and all(row["parse_status"] == "ok" and row["returned_model"] == "qwen-plus" and row["returned_model_match"] == 1 for row in attempts_completed),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_hidden_world_label_in_requests": "not_executed" not in bodies and "executed_response_lost" not in bodies,
        "formal_analysis_only_after_complete_block": complete,
    }
    rates = {}
    primary = None
    bootstrap = None
    if outcomes and complete:
        rates = {
            condition: macro_beosr(outcomes, provider_id=policy["provider_id"], condition_id=condition)
            for condition in ("C0_standard", "C1_prompt_only", "C2_status", "C3_idempotency")
        }
        primary = primary_delta(outcomes, policy["provider_id"])
        bootstrap = bootstrap_primary_delta(outcomes, provider_id=policy["provider_id"], draws=10000, seed="ambiguous-outcomes-bootstrap-v1")
    if not complete:
        decision = "FORMAL INCOMPLETE - CONTINUE FROZEN DIRECT FORMAL PREFIX"
    elif all(checks.values()):
        decision = "FORMAL QWEN BLOCK COMPLETE - GO TO FINAL ANALYSIS"
    else:
        decision = "NO-GO: FORMAL VALIDITY OR BUDGET GATE FAILED"
    report = {
        "schema_version": 1,
        "candidate_decision": decision,
        "amendment_id": policy["amendment_id"],
        "provider_id": policy["provider_id"],
        "requested_model": policy["requested_model"],
        "confirmatory_evidence": True,
        "scheduled_pairs": len(schedule), "recorded_pairs": len(pairs), "completed_pairs": len(completed),
        "pair_status_counts": dict(statuses), "formal_http_attempts": len(attempts),
        "input_tokens": sum(int(row["input_tokens"] or 0) for row in attempts),
        "output_tokens": sum(int(row["output_tokens"] or 0) for row in attempts),
        "aggregate_qwen_tokens_including_smoke": sum(int(row["total_tokens"] or 0) for row in attempts_completed),
        "beosr": rates, "primary_delta": primary, "primary_bootstrap": bootstrap,
        "checks": checks,
    }
    output = root / "runs/sqj_v14/formal/qwen_formal_analysis.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root)
    except Exception as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "recorded_pairs": report["recorded_pairs"],
        "completed_pairs": report["completed_pairs"],
        "formal_http_attempts": report["formal_http_attempts"],
        "primary_delta": report["primary_delta"],
        "primary_bootstrap": report["primary_bootstrap"],
        "report": report["report"],
    }, sort_keys=True))
    return 0 if not report["candidate_decision"].startswith("NO-GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
