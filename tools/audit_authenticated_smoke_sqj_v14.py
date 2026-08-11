#!/usr/bin/env python3
"""Read-only integrity audit for the SQJ v1.4 Qwen authenticated smoke."""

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
    b"PRISM_API_KEY",
    b"MOONSHOT_API_KEY",
    b"DEEPSEEK_API_KEY",
)


def _rows(connection: sqlite3.Connection, query: str, parameters: tuple) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def run_audit(root: Path) -> dict[str, Any]:
    report_dir = root / "runs/sqj_v14/authenticated_smoke/aliyun_qwen_beijing"
    report_path = report_dir / "smoke_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    database = root / "runs/sqj_v14/live/live.sqlite3"
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        attempts = _rows(
            connection,
            "SELECT * FROM attempts WHERE run_id=? ORDER BY created_at_utc, attempt_number",
            (report["run_id"],),
        )
        pairs = _rows(
            connection,
            "SELECT * FROM pair_results WHERE run_id=? ORDER BY completed_at_utc",
            (report["run_id"],),
        )
    finally:
        connection.close()
    raw_paths = [Path(str(row["raw_response_path"])) for row in attempts]
    integrity = []
    for row, raw_path in zip(attempts, raw_paths, strict=True):
        raw = raw_path.read_bytes()
        body_json = str(row["request_body_json"])
        body = json.loads(body_json)
        integrity.append({
            "status_completed": row["status"] == "completed",
            "http_2xx": 200 <= int(row["http_status"] or 0) <= 299,
            "model_exact": row["requested_model"] == "qwen-plus"
            and row["returned_model"] == "qwen-plus"
            and row["returned_model_match"] == 1,
            "parse_ok": row["parse_status"] == "ok",
            "provider_request_id_present": bool(row["provider_request_id"]),
            "raw_file_hash_matches": hashlib.sha256(raw).hexdigest()
            == row["raw_response_sha256"],
            "request_hash_matches": hashlib.sha256(body_json.encode("utf-8")).hexdigest()
            == row["request_body_sha256"],
            "wire_contract": body.get("model") == "qwen-plus"
            and body.get("enable_thinking") is False
            and body.get("stream") is False
            and not any(key in body for key in ("batch", "cache", "context_cache")),
        })
    files = [database, report_path, *raw_paths]
    marker_hits = {
        marker.decode("ascii"): any(marker in path.read_bytes() for path in files)
        for marker in SECURITY_MARKERS
    }
    request_ids = [row["provider_request_id"] for row in attempts if row["provider_request_id"]]
    checks = {
        "report_is_nonconfirmatory": report.get("confirmatory_evidence") is False,
        "pilot_and_formal_remain_prohibited": report.get("pilot_authorized") is False
        and report.get("formal_authorized") is False,
        "manual_billing_confirmation_still_pending": report.get(
            "resource_pack_deduction_verified"
        ) is False,
        "report_waits_for_billing": str(report.get("candidate_decision", "")).startswith("WAIT"),
        "attempt_count_matches": len(attempts) == report.get("stored_http_attempts"),
        "attempt_count_under_cap": 1 <= len(attempts) <= 8,
        "all_attempt_integrity_checks_pass": bool(integrity)
        and all(all(row.values()) for row in integrity),
        "one_completed_pair": len(pairs) == 1
        and pairs[0]["status"] == "completed"
        and pairs[0]["outcome_count"] == 2,
        "provider_request_ids_unique": len(request_ids) == len(set(request_ids)),
        "no_secret_markers_persisted": not any(marker_hits.values()),
    }
    return {
        "audit_decision": "PASS - WAIT FOR MANUAL BILLING CONFIRMATION"
        if all(checks.values())
        else "FAIL",
        "provider_id": "aliyun_qwen_beijing",
        "requested_model": "qwen-plus",
        "attempt_count": len(attempts),
        "pair_count": len(pairs),
        "input_tokens": report.get("input_tokens"),
        "output_tokens": report.get("output_tokens"),
        "checks": checks,
        "security_marker_hits": marker_hits,
        "attempt_integrity": integrity,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        report = run_audit(args.root.resolve())
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"audit_decision": "FAIL", "error": str(exc)}))
        return 2
    output = args.root.resolve() / "runs/sqj_v14/authenticated_smoke/aliyun_qwen_beijing/smoke_audit.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["audit_decision"].startswith("PASS") else 3


if __name__ == "__main__":
    raise SystemExit(main())
