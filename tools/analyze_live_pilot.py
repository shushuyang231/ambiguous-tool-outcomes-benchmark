#!/usr/bin/env python3
"""Analyze the recorded frozen pilot without making any model or network call."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ambiguous_agents.analysis import analyze_pilot
from ambiguous_agents.live_runtime import LiveRequestLedger
from tools.protocol_freeze_audit import audit_manifest, sha256_file
from tools.run_live_schedule import (
    load_committed_schedule,
    runtime_bundle_hash,
    smoke_report_passes,
)


def collect_smoke_checks(
    root: Path,
    protocol_id: str,
    providers: list[str],
    manifest_sha256: str,
) -> dict[str, bool]:
    return {
        provider: smoke_report_passes(
            root, protocol_id, provider, manifest_sha256
        )
        for provider in providers
    }


def run_analysis(root: Path, output_dir: Path) -> dict:
    manifest_path = root / "protocol/frozen_manifest.json"
    freeze = audit_manifest(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise RuntimeError("Frozen manifest audit failed")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sha = sha256_file(manifest_path)
    schedule, schedule_report = load_committed_schedule(root, "pilot")
    database = root / "runs/pilot/pilot.sqlite3"
    if not database.is_file():
        raise FileNotFoundError("No live pilot database exists")
    ledger = LiveRequestLedger(database)
    pair_rows = ledger.pair_rows()
    attempt_rows = ledger.rows()
    ledger.close()
    analysis = analyze_pilot(
        schedule_rows=schedule,
        pair_rows=pair_rows,
        attempt_rows=attempt_rows,
        bootstrap_draws=int(manifest["statistics"]["fixed_suite_bootstrap_draws"]),
        bootstrap_seed=str(manifest["seeds"]["analysis_bootstrap"]),
        expected_runtime_code_sha256=runtime_bundle_hash(root, "pilot")[0],
    )
    providers = manifest["providers"]["provider_ids"]
    smoke_checks = collect_smoke_checks(
        root, str(manifest["protocol_id"]), providers, manifest_sha
    )
    if not all(smoke_checks.values()):
        analysis["checks"]["all_provider_smokes_bound_to_manifest"] = False
        analysis["pilot_gate_decision"] = "NO-GO: PILOT GATE FAILED"
    else:
        analysis["checks"]["all_provider_smokes_bound_to_manifest"] = True
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": analysis["pilot_gate_decision"],
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": manifest_sha,
        "pilot_schedule_sha256": schedule_report["pilot_schedule_sha256"],
        "formal_model_api_calls": 0,
        "pilot_http_attempts": len(attempt_rows),
        "provider_smoke_checks": smoke_checks,
        "analysis": analysis,
        "analysis_code_sha256": sha256_file(root / "src/ambiguous_agents/analysis.py"),
        "analysis_runner_sha256": sha256_file(root / "tools/analyze_live_pilot.py"),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "pilot_gate_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/pilot_gate"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_analysis(root, args.output_dir)
    except (OSError, RuntimeError, ValueError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "pilot_pairs": report["analysis"]["recorded_pairs"],
                "pilot_outcomes": report["analysis"]["outcomes"],
                "pilot_http_attempts": report["pilot_http_attempts"],
                "transport_failure_rate": report["analysis"]["transport_failure_rate"],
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
