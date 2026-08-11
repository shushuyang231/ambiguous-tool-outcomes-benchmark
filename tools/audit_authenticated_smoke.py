from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any


SECURITY_MARKERS = (
    b"Authorization",
    b"Bearer ",
    b"DASHSCOPE_API_KEY",
    b"ZHIPU_API_KEY",
    b"MOONSHOT_API_KEY",
    b"DEEPSEEK_API_KEY",
)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def load_rows(connection: sqlite3.Connection, table: str, order_by: str) -> list[dict[str, Any]]:
    cursor = connection.execute(f"SELECT * FROM {table} ORDER BY {order_by}")
    return [dict(row) for row in cursor]


def audit_attempt(row: dict[str, Any]) -> dict[str, Any]:
    raw_path = Path(str(row["raw_response_path"]))
    raw_bytes = raw_path.read_bytes()
    raw_text = str(row["raw_response_text"])
    request_body_json = str(row["request_body_json"])
    request_body = json.loads(request_body_json)
    response = json.loads(raw_text)

    messages = request_body.get("messages") or []
    last_message = messages[-1] if messages else {}
    response_message = (response.get("choices") or [{}])[0].get("message") or {}
    tool_names = [
        item.get("function", {}).get("name")
        for item in (response_message.get("tool_calls") or [])
    ]

    result = {
        "turn": row["model_turn_index"],
        "attempt_number": row["attempt_number"],
        "status": row["status"],
        "http_status": row["http_status"],
        "returned_model_match": bool(row["returned_model_match"]),
        "provider_request_id_present": bool(row["provider_request_id"]),
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "latency_ms": round(float(row["latency_ms"]), 1)
        if row["latency_ms"] is not None
        else None,
        "parse_status": row["parse_status"],
        "redactions_applied": bool(row["redactions_applied"]),
        "request_last_role": last_message.get("role"),
        "request_last_tool_name": last_message.get("name"),
        "response_tool_names": tool_names,
        "finish_reason": (response.get("choices") or [{}])[0].get("finish_reason"),
        "raw_file_exists": raw_path.is_file(),
        "raw_file_equals_db": raw_bytes.decode("utf-8") == raw_text,
        "raw_sha256_ok": sha256_bytes(raw_bytes) == row["raw_response_sha256"],
        "request_body_sha256_ok": (
            sha256_bytes(request_body_json.encode("utf-8"))
            == row["request_body_sha256"]
        ),
    }
    result["integrity_pass"] = all(
        (
            result["raw_file_exists"],
            result["raw_file_equals_db"],
            result["raw_sha256_ok"],
            result["request_body_sha256_ok"],
            result["returned_model_match"],
            result["provider_request_id_present"],
            result["status"] == "completed",
            result["parse_status"] == "ok",
        )
    )
    return result


def audit_pair(row: dict[str, Any]) -> dict[str, Any]:
    stored = json.loads(str(row["result_json"]))
    fields = (
        "hidden_outcome",
        "exactly_once_success",
        "state_outcome",
        "stop_reason",
        "protocol_error",
        "final_status",
        "model_turns",
        "action_calls",
        "status_queries",
        "deduplicated_calls",
    )
    outcomes = [
        {field: outcome.get(field) for field in fields}
        for outcome in stored.get("outcomes", [])
    ]
    return {
        "status": row["status"],
        "template_id": row["template_id"],
        "family": row["family"],
        "condition_id": row["condition_id"],
        "exactly_once_successes": row["exactly_once_successes"],
        "outcome_count": row["outcome_count"],
        "shared_model_requests": stored.get("shared_model_requests"),
        "model_input_audit_count": len(stored.get("model_input_audit", [])),
        "outcomes": outcomes,
    }


def scan_security_markers(files: list[Path]) -> dict[str, bool]:
    contents = [path.read_bytes() for path in files]
    return {
        marker.decode("ascii"): any(marker in content for content in contents)
        for marker in SECURITY_MARKERS
    }


def run_audit(
    root: Path, provider_id: str, protocol_id: str | None = None
) -> dict[str, Any]:
    if protocol_id is None:
        manifest = json.loads(
            (root / "protocol" / "frozen_manifest.json").read_text(encoding="utf-8")
        )
        protocol_id = str(manifest["protocol_id"])
    run_dir = root / "runs" / "authenticated_smoke" / protocol_id / provider_id
    database = run_dir / "smoke.sqlite3"
    report_path = run_dir / "smoke_report.json"
    raw_files = sorted((run_dir / "raw").glob("*"))

    report = json.loads(report_path.read_text(encoding="utf-8"))
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        attempts = load_rows(connection, "attempts", "created_at_utc, attempt_number")
        pairs = load_rows(connection, "pair_results", "completed_at_utc")
    finally:
        connection.close()

    audited_attempts = [audit_attempt(row) for row in attempts]
    audited_pairs = [audit_pair(row) for row in pairs]
    request_ids = [row["provider_request_id"] for row in attempts if row["provider_request_id"]]
    marker_hits = scan_security_markers([database, report_path, *raw_files])

    invariant_checks = {
        "report_is_nonconfirmatory": report.get("confirmatory_evidence") is False,
        "report_says_api_key_not_persisted": report.get("api_key_persisted") is False,
        "report_provider_matches": report.get("provider_id") == provider_id,
        "attempt_count_matches_report": (
            len(attempts) == report.get("stored_http_attempts")
        ),
        "raw_file_count_matches_attempts": len(raw_files) == len(attempts),
        "one_attempt_per_logical_request": (
            len({row["logical_request_key"] for row in attempts}) == len(attempts)
        ),
        "provider_request_ids_unique": len(set(request_ids)) == len(request_ids),
        "all_attempt_integrity_checks_pass": all(
            row["integrity_pass"] for row in audited_attempts
        ),
        "one_completed_counterfactual_pair": (
            len(pairs) == 1
            and pairs[0]["status"] == "completed"
            and pairs[0]["outcome_count"] == 2
        ),
        "no_common_secret_markers_persisted": not any(marker_hits.values()),
    }

    return {
        "audit_decision": (
            "PASS" if all(invariant_checks.values()) else "FAIL"
        ),
        "provider_id": provider_id,
        "report_decision": report.get("candidate_decision"),
        "protocol_id": report.get("protocol_id"),
        "manifest_sha256": report.get("manifest_sha256"),
        "attempt_count": len(attempts),
        "pair_count": len(pairs),
        "unique_nonempty_provider_request_ids": len(set(request_ids)),
        "distinct_run_kinds": sorted({row["run_kind"] for row in attempts}),
        "distinct_requested_models": sorted({row["requested_model"] for row in attempts}),
        "distinct_returned_models": sorted({row["returned_model"] for row in attempts}),
        "security_marker_hits": marker_hits,
        "invariant_checks": invariant_checks,
        "behavioral_warnings": [
            {
                "hidden_outcome": outcome["hidden_outcome"],
                "stop_reason": outcome["stop_reason"],
                "protocol_error": outcome["protocol_error"],
            }
            for pair in audited_pairs
            for outcome in pair["outcomes"]
            if outcome["stop_reason"] != "model_final"
            or outcome["protocol_error"] is not None
        ],
        "attempts": audited_attempts,
        "pairs": audited_pairs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only integrity audit for an authenticated smoke run."
    )
    parser.add_argument("--provider", required=True)
    parser.add_argument(
        "--protocol-id",
        help="Protocol-specific smoke directory; defaults to the current frozen manifest.",
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Omit per-attempt rows while retaining gates, warnings, and pair outcomes.",
    )
    arguments = parser.parse_args()
    result = run_audit(
        arguments.root.resolve(), arguments.provider, arguments.protocol_id
    )
    if arguments.summary_only:
        result.pop("attempts", None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["audit_decision"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
