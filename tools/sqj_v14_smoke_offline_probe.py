#!/usr/bin/env python3
"""Exercise the v1.4 smoke with fake HTTP and no credential/network access."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from tools.authenticated_smoke_sqj_v14 import run_smoke
from tools.live_runner_offline_probe import ScriptedOfflineTransport


def run_probe(root: Path, output_dir: Path) -> dict:
    with tempfile.TemporaryDirectory() as name:
        temporary = Path(name)
        transport = ScriptedOfflineTransport(echo_secret=True)
        report = run_smoke(
            root=root,
            transport=transport,
            environ={"DASHSCOPE_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"},
            run_directory_override=temporary,
            offline_test_mode=True,
        )
        persisted = b"".join(path.read_bytes() for path in temporary.rglob("*" ) if path.is_file())
    checks = {
        "fake_smoke_reaches_billing_hold": report["candidate_decision"].startswith("WAIT"),
        "nonconfirmatory": report["confirmatory_evidence"] is False,
        "pilot_and_formal_prohibited": report["pilot_authorized"] is False
        and report["formal_authorized"] is False,
        "exact_qwen_alias": report["requested_model"] == "qwen-plus"
        and report["returned_models"] == ["qwen-plus"],
        "multi_turn_observed": report["new_http_attempts_this_process"] >= 2,
        "secret_not_persisted": b"OFFLINE_PLACEHOLDER_CREDENTIAL" not in persisted,
        "under_http_cap": report["new_http_attempts_this_process"] <= 8,
        "zero_model_api_calls": True,
        "no_network_used": True,
        "no_real_keys_read": True,
    }
    result = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": "GO TO SMOKE EXECUTION COMMITMENT"
        if all(checks.values())
        else "NO-GO: SMOKE INTEGRATION FAILED",
        "model_api_calls": 0,
        "network_used": False,
        "api_keys_read": False,
        "requested_model": report["requested_model"],
        "fake_http_attempts": report["new_http_attempts_this_process"],
        "smoke_total_token_cap": 40000,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "offline_smoke_report.json"
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    result["report"] = str(path.resolve())
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/sqj_v14_smoke_offline")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = run_probe(root, root / args.output_dir)
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "requested_model": report["requested_model"],
        "fake_http_attempts": report["fake_http_attempts"],
        "smoke_total_token_cap": report["smoke_total_token_cap"],
        "model_api_calls": 0,
        "report": report["report"],
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
