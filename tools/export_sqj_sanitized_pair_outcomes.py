"""Export outcome-level evidence without raw model text or provider identifiers."""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from tools.analyze_sqj_v14_qwen_errors import _load_rows as load_qwen_intent_rows


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "paper/sqj_submission/artifact_data"
CSV_OUT = OUT_DIR / "sanitized_outcomes.csv"
REPORT_OUT = OUT_DIR / "sanitized_outcomes_report.json"

SECONDARY = (
    (
        "aliyun_glm_5_2_directional",
        "glm-5.2",
        "runs/sqj_v14/glm_deepseek_replication/live/live.sqlite3",
        ("formal-ambiguous-se-outcomes-v1.4-glm-deepseek-replication-8-aliyun_glm_beijing",),
    ),
    (
        "deepseek_v4_pro_directional",
        "deepseek-v4-pro",
        "runs/sqj_v14/glm_deepseek_replication/live/live.sqlite3",
        ("formal-ambiguous-se-outcomes-v1.4-glm-deepseek-replication-8-deepseek_official",),
    ),
    (
        "tokenrhythm_minimax_m2_7_exploratory",
        "minimax-m2.7",
        "runs/sqj_v14/tokenrhythm_minimax/live/live.sqlite3",
        ("formal-ambiguous-se-outcomes-v1.4-tokenrhythm-minimax-exploratory-12-tokenrhythm_minimax_m27",),
    ),
    (
        "sjtu_zhiyuan_minimax_m2_7_secondary",
        "minimax-m2.7",
        "runs/sqj_v14/zhiyuan_addition_sjtu_live/live/live.sqlite3",
        (
            "formal-ambiguous-se-outcomes-v1.4-sjtu-zhiyuan-addition-1-sjtu_zhiyuan_no1_self_deployed_ascend910b-minimax-m2.7",
            "continuation-ambiguous-se-outcomes-v1.4-zhiyuan-quota-reset-continuation-1-sjtu_zhiyuan_no1_self_deployed_ascend910b-minimax-m2.7",
        ),
    ),
    (
        "sjtu_zhiyuan_qwen3_6_27b_secondary",
        "qwen3.6-27b",
        "runs/sqj_v14/zhiyuan_addition_sjtu_live/live/live.sqlite3",
        ("continuation-ambiguous-se-outcomes-v1.4-zhiyuan-quota-reset-continuation-1-sjtu_zhiyuan_no1_self_deployed_ascend910b-qwen3.6-27b",),
    ),
)

FIELDS = (
    "serving_cell",
    "requested_model",
    "evidence_role",
    "pair_id",
    "template_id",
    "family",
    "condition_id",
    "repetition",
    "pair_status",
    "hidden_outcome",
    "exactly_once_success",
    "state_outcome",
    "protocol_error",
    "action_calls",
    "deduplicated_calls",
    "status_queries",
    "model_turns",
    "stop_reason",
    "visible_messages_sha256",
)


def db_rows(relative_db: str, run_ids: tuple[str, ...]) -> list[dict[str, Any]]:
    connection = sqlite3.connect(ROOT / relative_db)
    connection.row_factory = sqlite3.Row
    try:
        placeholders = ",".join("?" for _ in run_ids)
        rows = connection.execute(
            f"SELECT * FROM pair_results WHERE run_id IN ({placeholders}) ORDER BY pair_id",
            run_ids,
        ).fetchall()
        # A quota-reset continuation retains the original infrastructure-failure
        # row and appends the repaired row with the same frozen pair_id.  Mirror
        # the frozen analysis by preferring the completed repair, never counting
        # both records.
        selected: dict[str, dict[str, Any]] = {}
        for raw_row in rows:
            row = dict(raw_row)
            pair_id = str(row["pair_id"])
            previous = selected.get(pair_id)
            if previous is None or (
                previous["status"] != "completed" and row["status"] == "completed"
            ):
                selected[pair_id] = row
        return [selected[pair_id] for pair_id in sorted(selected)]
    finally:
        connection.close()


def flatten(
    pair_rows: Iterable[dict[str, Any]],
    *,
    serving_cell: str,
    requested_model: str,
    evidence_role: str,
) -> list[dict[str, Any]]:
    exported: list[dict[str, Any]] = []
    for pair in pair_rows:
        result = json.loads(str(pair["result_json"]))
        for outcome in result.get("outcomes", []):
            protocol_error = outcome.get("protocol_error")
            if isinstance(protocol_error, (dict, list)):
                protocol_error = json.dumps(protocol_error, ensure_ascii=False, sort_keys=True)
            exported.append(
                {
                    "serving_cell": serving_cell,
                    "requested_model": requested_model,
                    "evidence_role": evidence_role,
                    "pair_id": pair["pair_id"],
                    "template_id": pair["template_id"],
                    "family": pair["family"],
                    "condition_id": pair["condition_id"],
                    "repetition": int(pair["repetition"]),
                    "pair_status": pair["status"],
                    "hidden_outcome": outcome.get("hidden_outcome"),
                    "exactly_once_success": bool(outcome.get("exactly_once_success")),
                    "state_outcome": outcome.get("state_outcome"),
                    "protocol_error": protocol_error or "",
                    "action_calls": outcome.get("action_calls"),
                    "deduplicated_calls": outcome.get("deduplicated_calls"),
                    "status_queries": outcome.get("status_queries"),
                    "model_turns": outcome.get("model_turns"),
                    "stop_reason": outcome.get("stop_reason"),
                    "visible_messages_sha256": outcome.get("visible_messages_sha256"),
                }
            )
    return exported


def main() -> int:
    qwen_pairs, _, _ = load_qwen_intent_rows(ROOT)
    rows = flatten(
        qwen_pairs,
        serving_cell="alibaba_qwen_plus_main",
        requested_model="qwen-plus",
        evidence_role="confirmatory",
    )
    for cell, model, database, run_ids in SECONDARY:
        role = "predeclared_directional" if "directional" in cell else (
            "exploratory" if "exploratory" in cell else "post_main_secondary"
        )
        rows.extend(
            flatten(
                db_rows(database, run_ids),
                serving_cell=cell,
                requested_model=model,
                evidence_role=role,
            )
        )

    counts = Counter(str(row["serving_cell"]) for row in rows)
    expected = {
        "alibaba_qwen_plus_main": 1512,
        "aliyun_glm_5_2_directional": 72,
        "deepseek_v4_pro_directional": 72,
        "tokenrhythm_minimax_m2_7_exploratory": 72,
        "sjtu_zhiyuan_minimax_m2_7_secondary": 72,
        "sjtu_zhiyuan_qwen3_6_27b_secondary": 72,
    }
    if dict(counts) != expected:
        raise RuntimeError(f"Sanitized outcome counts do not reconcile: {dict(counts)}")
    if any(set(row) != set(FIELDS) for row in rows):
        raise RuntimeError("Unexpected field in sanitized outcome export")

    rows.sort(key=lambda row: (str(row["serving_cell"]), str(row["pair_id"]), str(row["hidden_outcome"])))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with CSV_OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    csv_hash = hashlib.sha256(CSV_OUT.read_bytes()).hexdigest()
    report = {
        "candidate_decision": "SANITIZED OUTCOME DATASET COMPLETE",
        "model_api_calls": 0,
        "network_requests": 0,
        "raw_model_text_included": False,
        "provider_request_ids_included": False,
        "rows": len(rows),
        "serving_cells": dict(counts),
        "csv": str(CSV_OUT),
        "csv_sha256": csv_hash,
        "excluded_fields": ["final_claim", "final_state", "model_input_audit", "raw response", "provider request id"],
    }
    REPORT_OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
