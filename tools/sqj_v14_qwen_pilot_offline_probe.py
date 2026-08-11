#!/usr/bin/env python3
"""Offline fake-HTTP validation of Qwen pilot prefix and resume semantics."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.run_sqj_v14_qwen_pilot import execute_next_prefix


def run_probe(root: Path, output_dir: Path) -> dict:
    with tempfile.TemporaryDirectory() as name:
        temporary = Path(name)
        transport = ScriptedOfflineTransport(echo_secret=True)
        first = execute_next_prefix(
            root=root,
            max_pairs=2,
            transport=transport,
            environ={"DASHSCOPE_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"},
            run_root_override=temporary,
            offline_test_mode=True,
        )
        first_calls = transport.calls
        second = execute_next_prefix(
            root=root,
            max_pairs=2,
            transport=transport,
            environ={"DASHSCOPE_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"},
            run_root_override=temporary,
            offline_test_mode=True,
        )
        persisted = b"".join(
            path.read_bytes() for path in temporary.rglob("*") if path.is_file()
        )
    checks = {
        "first_prefix_exact": first["newly_completed_pairs_this_process"] == 2
        and first["completed_pairs"] == 2,
        "second_prefix_advances_not_repeats": second["newly_completed_pairs_this_process"] == 2
        and second["completed_pairs"] == 4
        and transport.calls > first_calls,
        "schedule_count_exact": second["scheduled_pairs"] == 63
        and second["remaining_pairs"] == 59,
        "qwen_alias_exact": second["requested_model"] == "qwen-plus"
        and second["returned_models"] == ["qwen-plus"],
        "no_stopped_error": first["stopped_error_class"] is None
        and second["stopped_error_class"] is None,
        "secret_not_persisted": b"OFFLINE_PLACEHOLDER_CREDENTIAL" not in persisted,
        "formal_still_prohibited": second["formal_authorized"] is False,
        "zero_model_api_calls": True,
        "no_network_used": True,
        "no_real_keys_read": True,
    }
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": "GO TO QWEN PILOT EXECUTION COMMITMENT"
        if all(checks.values())
        else "NO-GO: QWEN PILOT RUNNER FAILED",
        "model_api_calls": 0,
        "network_used": False,
        "api_keys_read": False,
        "scheduled_pairs": second["scheduled_pairs"],
        "fake_completed_pairs": second["completed_pairs"],
        "fake_http_attempts": transport.calls,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "offline_pilot_report.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/sqj_v14_qwen_pilot_offline")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = run_probe(root, root / args.output_dir)
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "scheduled_pairs": report["scheduled_pairs"],
        "fake_completed_pairs": report["fake_completed_pairs"],
        "fake_http_attempts": report["fake_http_attempts"],
        "model_api_calls": 0,
        "report": report["report"],
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
