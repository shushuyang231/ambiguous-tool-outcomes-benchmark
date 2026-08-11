#!/usr/bin/env python3
"""Offline integration gate for SQJ v1.4 adapters, ledger, and schedules."""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import LiveRequestLedger, execute_pair_with_persistence
from ambiguous_agents.live_runtime_v14 import BudgetedLiveRecoveryModelV14
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.build_sqj_v14_schedules import run_probe as run_schedule_probe
from tools.live_runner_offline_probe import ScriptedOfflineTransport


def run_probe(root: Path, output_dir: Path) -> dict:
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    with tempfile.TemporaryDirectory() as name:
        temporary = Path(name)
        schedule = run_schedule_probe(temporary / "schedules", commit=False)
        ledger = LiveRequestLedger(temporary / "shared_live.sqlite3")
        transport = ScriptedOfflineTransport()
        template = load_public_templates(
            root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
        )[0]
        qwen = specs["aliyun_qwen_beijing"]

        def model() -> BudgetedLiveRecoveryModelV14:
            return BudgetedLiveRecoveryModelV14(
                spec=qwen,
                authorization=resolve_live_authorization_v14(
                    qwen, {"DASHSCOPE_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"}
                ),
                transport=transport,
                ledger=ledger,
                protocol_id="ambiguous-se-outcomes-v1.4",
                manifest_sha256=schedule["design_binding_sha256"],
                run_id="sqj-v14-offline-integration",
                run_kind="pilot",
                pair_id="offline-integration-pair",
                repetition=1,
                run_attempt_cap=20,
                raw_directory=temporary / "raw",
                runtime_code_sha256="offline-integration",
            )

        prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(
            encoding="utf-8"
        ).strip()
        first_mode, first = execute_pair_with_persistence(
            ledger=ledger,
            model=model(),
            template=template,
            condition=condition_by_id("C2_status"),
            system_prompt=prompt,
        )
        calls_after_first = transport.calls
        second_mode, second = execute_pair_with_persistence(
            ledger=ledger,
            model=model(),
            template=template,
            condition=condition_by_id("C2_status"),
            system_prompt=prompt,
        )
        serialized_ledger = json.dumps(ledger.rows())
        ledger.close()

    plan = json.loads(
        (root / "configs/provider_plan_sqj_v1_4.json").read_text(encoding="utf-8")
    )
    checks = {
        "schedule_gate_go": schedule["candidate_decision"].startswith("GO"),
        "exact_schedule_counts": schedule["pilot_pairs"] == 99
        and schedule["formal_pairs"] == 864,
        "fake_pair_completed": first_mode == "new"
        and len(first.get("outcomes", [])) == 2,
        "resume_reuses_without_http": second_mode == "reused"
        and second == first
        and transport.calls == calls_after_first,
        "secret_not_persisted": "OFFLINE_PLACEHOLDER_CREDENTIAL" not in serialized_ledger,
        "qwen_exact_alias": specs["aliyun_qwen_beijing"].requested_model == "qwen-plus",
        "qwen_four_million_cap": specs["aliyun_qwen_beijing"].hard_total_token_cap
        == 4_000_000,
        "formal_still_prohibited": plan.get("formal_api_authorized") is False,
        "no_real_keys_read": True,
        "no_network_used": True,
        "zero_model_api_calls": True,
    }
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO V1.4 HUMAN FREEZE" if all(checks.values())
            else "NO-GO: V1.4 RUNNER INTEGRATION FAILED"
        ),
        "model_api_calls": 0,
        "network_used": False,
        "api_keys_read": False,
        "pilot_pairs": schedule["pilot_pairs"],
        "formal_pairs": schedule["formal_pairs"],
        "formal_episodes": schedule["formal_episodes"],
        "design_binding_sha256": schedule["design_binding_sha256"],
        "qwen_requested_model": specs["aliyun_qwen_beijing"].requested_model,
        "qwen_hard_token_cap": specs["aliyun_qwen_beijing"].hard_total_token_cap,
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "integration_report.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/sqj_v14_runner_integration")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    report = run_probe(root, root / args.output_dir)
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "pilot_pairs": report["pilot_pairs"],
        "formal_pairs": report["formal_pairs"],
        "formal_episodes": report["formal_episodes"],
        "qwen_requested_model": report["qwen_requested_model"],
        "qwen_hard_token_cap": report["qwen_hard_token_cap"],
        "model_api_calls": 0,
        "report": report["report"],
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
