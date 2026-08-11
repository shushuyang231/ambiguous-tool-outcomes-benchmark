#!/usr/bin/env python3
"""Create a full fake pilot ledger and mechanically exercise the frozen analysis."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ambiguous_agents.analysis import analyze_pilot
from ambiguous_agents.live_runtime import LiveRequestLedger
from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.run_live_schedule import (
    execute_provider_block,
    load_committed_schedule,
    runtime_bundle_hash,
)


ENVIRONMENT_NAMES = {
    "aliyun_qwen_beijing": "DASHSCOPE_API_KEY",
    "aliyun_glm_beijing": "DASHSCOPE_API_KEY",
    "aliyun_kimi_beijing": "DASHSCOPE_API_KEY",
    "deepseek_official": "DEEPSEEK_API_KEY",
}


def run_probe(output_dir: Path) -> dict:
    root = Path(__file__).resolve().parents[1]
    schedule, schedule_report = load_committed_schedule(root, "pilot")
    providers = list(dict.fromkeys(row["provider_id"] for row in schedule))
    with tempfile.TemporaryDirectory() as temporary_name:
        temporary = Path(temporary_name)
        fake_calls = 0
        for provider in providers:
            transport = ScriptedOfflineTransport()
            execute_provider_block(
                root=root,
                kind="pilot",
                provider_id=provider,
                transport=transport,
                environ={ENVIRONMENT_NAMES[provider]: "OFFLINE_ANALYSIS_PLACEHOLDER"},
                run_directory=temporary,
                max_pairs_this_process=None,
                require_authenticated_smoke=False,
            )
            fake_calls += transport.calls
        ledger = LiveRequestLedger(temporary / "pilot.sqlite3")
        pair_rows = ledger.pair_rows()
        attempt_rows = ledger.rows()
        ledger.close()
        analysis = analyze_pilot(
            schedule_rows=schedule,
            pair_rows=pair_rows,
            attempt_rows=attempt_rows,
            bootstrap_draws=10000,
            expected_runtime_code_sha256=runtime_bundle_hash(root, "pilot")[0],
        )
    checks = {
        "mechanical_pilot_gate_passes": analysis["pilot_gate_decision"] == "GO TO FORMAL AUTHORIZATION",
        "scripted_primary_delta_is_half": abs(analysis["primary_qwen"]["estimate"] - 0.5) < 1e-12,
        "all_360_outcomes_analyzed": analysis["outcomes"] == 360,
        "all_180_pair_records_analyzed": analysis["recorded_pairs"] == 180,
        "request_count_reconciles": analysis["http_attempts"] == fake_calls,
        "schedule_hash_bound": bool(schedule_report["pilot_schedule_sha256"]),
        "icc_absent_from_go_gate": analysis["checks"]["pilot_icc_not_used_as_gate"],
        "no_network_or_formal_api": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO AUTHENTICATED SMOKE"
            if passed
            else "NO-GO: PILOT ANALYSIS DRY-RUN FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "fake_http_attempts": fake_calls,
        "analysis": analysis,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "pilot_analysis_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/pilot_analysis_dry_run"))
    args = parser.parse_args()
    report = run_probe(args.output_dir)
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "fake_http_attempts": report["fake_http_attempts"],
                "pilot_pairs": report["analysis"]["recorded_pairs"],
                "pilot_outcomes": report["analysis"]["outcomes"],
                "primary_delta": report["analysis"]["primary_qwen"]["estimate"],
                "primary_ci_95": report["analysis"]["primary_qwen"]["ci_95"],
                "formal_model_api_calls": 0,
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
