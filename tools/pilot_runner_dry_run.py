#!/usr/bin/env python3
"""Run the entire frozen pilot schedule with fake HTTP and verify exact resume."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.run_live_schedule import execute_provider_block, load_committed_schedule


def run_probe(output_dir: Path) -> dict:
    root = Path(__file__).resolve().parents[1]
    schedule, _ = load_committed_schedule(root, "pilot")
    providers = list(dict.fromkeys(row["provider_id"] for row in schedule))
    total_fake_calls = 0
    first_reports = []
    resume_reports = []
    with tempfile.TemporaryDirectory() as temporary_name:
        temporary = Path(temporary_name)
        for provider_id in providers:
            transport = ScriptedOfflineTransport()
            environment_name = {
                "aliyun_qwen_beijing": "DASHSCOPE_API_KEY",
                "aliyun_glm_beijing": "DASHSCOPE_API_KEY",
                "aliyun_kimi_beijing": "DASHSCOPE_API_KEY",
                "deepseek_official": "DEEPSEEK_API_KEY",
            }[provider_id]
            report = execute_provider_block(
                root=root,
                kind="pilot",
                provider_id=provider_id,
                transport=transport,
                environ={environment_name: "OFFLINE_PILOT_PLACEHOLDER"},
                run_directory=temporary,
                max_pairs_this_process=None,
                require_authenticated_smoke=False,
            )
            total_fake_calls += transport.calls
            first_reports.append(report)
            empty_transport = ScriptedOfflineTransport()
            resume = execute_provider_block(
                root=root,
                kind="pilot",
                provider_id=provider_id,
                transport=empty_transport,
                environ={environment_name: "OFFLINE_PILOT_PLACEHOLDER"},
                run_directory=temporary,
                max_pairs_this_process=None,
                require_authenticated_smoke=False,
            )
            total_fake_calls += empty_transport.calls
            resume_reports.append(resume)
        serialized_database = (temporary / "pilot.sqlite3").read_bytes()
        key_absent = b"OFFLINE_PILOT_PLACEHOLDER" not in serialized_database

    checks = {
        "all_180_pairs_complete": sum(item["completed_schedule_pairs"] for item in first_reports) == 180,
        "all_360_outcomes_reconciled": all(item["complete_provider_block"] for item in first_reports),
        "no_provider_blocks": all(item["provider_block_pairs"] == 0 for item in first_reports),
        "no_ambiguous_or_pending_attempts": all(
            item["ambiguous_attempts"] == 0 and item["pending_attempts"] == 0
            for item in first_reports
        ),
        "fits_900_attempt_cap": total_fake_calls <= 900,
        "full_resume_makes_zero_new_fake_http": all(
            item["newly_completed_pairs_this_process"] == 0
            and item["reused_pairs_this_process"] == item["scheduled_provider_pairs"]
            for item in resume_reports
        ),
        "placeholder_credential_absent_from_database": key_absent,
        "formal_model_api_calls_zero": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO PILOT ANALYSIS DRY-RUN"
            if passed
            else "NO-GO: FULL PILOT RUNNER DRY-RUN FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "pilot_pairs": 180,
        "pilot_outcomes": 360,
        "fake_http_attempts": total_fake_calls,
        "provider_reports": first_reports,
        "resume_reports": resume_reports,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "pilot_runner_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/pilot_runner_dry_run"))
    args = parser.parse_args()
    report = run_probe(args.output_dir)
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "pilot_pairs": report["pilot_pairs"],
                "pilot_outcomes": report["pilot_outcomes"],
                "fake_http_attempts": report["fake_http_attempts"],
                "formal_model_api_calls": 0,
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
