#!/usr/bin/env python3
"""Offline validity and budget analysis for the frozen Qwen pilot."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _rows(connection: sqlite3.Connection, query: str, params: tuple) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, params).fetchall()]


def run_analysis(root: Path) -> dict[str, Any]:
    policy = json.loads(
        (root / "configs/pilot_policy_sqj_v1_4_qwen.json").read_text(encoding="utf-8")
    )
    database = root / "runs/sqj_v14/live/live.sqlite3"
    run_id = "pilot-ambiguous-se-outcomes-v1.4-aliyun_qwen_beijing"
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        attempts = _rows(
            connection,
            "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number",
            (run_id,),
        )
        pairs = _rows(
            connection,
            "SELECT * FROM pair_results WHERE run_id=? ORDER BY completed_at_utc",
            (run_id,),
        )
        all_qwen = _rows(
            connection,
            "SELECT * FROM attempts WHERE provider_id=? AND status='completed'",
            ("aliyun_qwen_beijing",),
        )
    finally:
        connection.close()
    completed_pairs = [row for row in pairs if row["status"] == "completed"]
    condition_pair_counts = Counter(row["condition_id"] for row in completed_pairs)
    token_by_pair: dict[str, int] = defaultdict(int)
    condition_by_pair: dict[str, str] = {}
    for row in attempts:
        token_by_pair[row["pair_id"]] += int(row["total_tokens"] or 0)
        condition_by_pair[row["pair_id"]] = row["condition_id"]
    condition_tokens: dict[str, list[int]] = defaultdict(list)
    for pair_id, tokens in token_by_pair.items():
        condition_tokens[condition_by_pair[pair_id]].append(tokens)
    formal_condition_pairs = {
        "C0_standard": 27,
        "C1_prompt_only": 243,
        "C2_status": 243,
        "C3_idempotency": 243,
    }
    projected_formal_tokens = 0.0
    projection_available = all(
        condition_tokens.get(condition) for condition in formal_condition_pairs
    )
    if projection_available:
        projected_formal_tokens = sum(
            (sum(condition_tokens[condition]) / len(condition_tokens[condition])) * count
            for condition, count in formal_condition_pairs.items()
        )
    beosr_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in completed_pairs:
        beosr_counts[row["condition_id"]][0] += int(row["exactly_once_successes"])
        beosr_counts[row["condition_id"]][1] += int(row["outcome_count"])
    descriptive_beosr = {
        condition: successes / outcomes if outcomes else None
        for condition, (successes, outcomes) in beosr_counts.items()
    }
    infrastructure = sum(row["status"] == "infrastructure_failure" for row in pairs)
    provider_blocks = sum(row["status"] == "provider_blocked" for row in pairs)
    ambiguous = sum(row["status"] == "ambiguous" for row in attempts)
    completed_attempts = [row for row in attempts if row["status"] == "completed"]
    request_ids = [row["provider_request_id"] for row in completed_attempts]
    aggregate_qwen_tokens = sum(int(row["total_tokens"] or 0) for row in all_qwen)
    complete = len(pairs) == int(policy["scheduled_pairs"])
    failure_rate = infrastructure / len(pairs) if pairs else None
    checks = {
        "all_63_pairs_present": complete,
        "all_pairs_completed": complete and len(completed_pairs) == len(pairs),
        "no_provider_block": provider_blocks == 0,
        "no_ambiguous_attempt": ambiguous == 0,
        "transport_failure_rate_within_limit": failure_rate is not None
        and failure_rate <= float(policy["transport_failure_rate_stop"]),
        "all_responses_parse_and_identity_match": bool(completed_attempts)
        and all(
            row["parse_status"] == "ok"
            and row["returned_model"] == "qwen-plus"
            and row["returned_model_match"] == 1
            for row in completed_attempts
        ),
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "pilot_http_cap_respected": len(attempts) <= int(policy["pilot_http_attempt_cap"]),
        "pilot_token_cap_respected": aggregate_qwen_tokens
        <= int(policy["pilot_aggregate_qwen_token_cap_including_smoke"]),
        "formal_projection_available": projection_available,
        "formal_projection_with_15_percent_margin_fits_four_million": projection_available
        and aggregate_qwen_tokens + projected_formal_tokens * 1.15 <= 4_000_000,
        "positive_pilot_effect_not_required": True,
        "formal_still_prohibited": policy["formal_authorized"] is False,
    }
    if not complete:
        decision = "PILOT INCOMPLETE - CONTINUE FROZEN PREFIX"
    elif all(checks.values()):
        decision = "GO TO FORMAL EXECUTION-LAYER DESIGN"
    else:
        decision = "NO-GO: QWEN PILOT VALIDITY OR BUDGET GATE FAILED"
    report = {
        "schema_version": 1,
        "candidate_decision": decision,
        "provider_id": "aliyun_qwen_beijing",
        "requested_model": "qwen-plus",
        "confirmatory_evidence": False,
        "formal_authorized": False,
        "scheduled_pairs": int(policy["scheduled_pairs"]),
        "recorded_pairs": len(pairs),
        "completed_pairs": len(completed_pairs),
        "condition_pair_counts": dict(condition_pair_counts),
        "http_attempts": len(attempts),
        "infrastructure_failure_pairs": infrastructure,
        "provider_block_pairs": provider_blocks,
        "ambiguous_attempts": ambiguous,
        "transport_failure_rate": failure_rate,
        "aggregate_qwen_tokens_including_smoke": aggregate_qwen_tokens,
        "projected_formal_qwen_tokens": round(projected_formal_tokens),
        "projected_total_with_15_percent_margin": round(
            aggregate_qwen_tokens + projected_formal_tokens * 1.15
        ),
        "descriptive_pilot_beosr_not_a_stopping_rule": descriptive_beosr,
        "checks": checks,
    }
    output = root / "runs/sqj_v14/pilot/qwen_pilot_analysis.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"probe_complete": False, "error": str(exc)}))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if not report["candidate_decision"].startswith("NO-GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
