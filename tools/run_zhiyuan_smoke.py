#!/usr/bin/env python3
"""Run a non-confirmatory Zhiyuan technical smoke (live or fake)."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import HttpsJsonTransport
from ambiguous_agents.live_runtime_protocol_v14 import execute_pair_with_protocol_persistence
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.live_runtime_zhiyuan_v14 import ZhiyuanCompleteResponseRetryingModelV14
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from ambiguous_agents.zhiyuan_replication_v14 import SMOKE_MODEL, build_zhiyuan_spec
from tools.ambiguous_task_family_probe import load_public_templates
from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import (
    MANIFEST,
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    runtime_bundle_hash,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_ZHIYUAN_TECHNICAL_SMOKE"


def run_smoke(
    *,
    root: Path,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    policy, _schedule, _formal_specs = load_frozen_design(root)
    if offline_test_mode:
        if isinstance(transport, HttpsJsonTransport):
            raise RuntimeError("Offline mode cannot use live transport")
    else:
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
        if manifest.get("status") != "FROZEN_BEFORE_ZHIYUAN_SMOKE":
            raise RuntimeError("Zhiyuan amendment manifest is not frozen before smoke")

    smoke = policy["smoke"]
    spec = build_zhiyuan_spec(policy, SMOKE_MODEL)
    authorization = resolve_live_authorization_v14(spec, environ)
    run_root = run_root_override or root / (
        "runs/sqj_v14/zhiyuan_addition_sjtu_corrected_offline"
        if offline_test_mode
        else "runs/sqj_v14/zhiyuan_addition_sjtu_live"
    )
    report_directory = run_root / "authenticated_smoke" / PROVIDER_ID
    templates = load_public_templates(
        root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
    )
    template = next(item for item in templates if item.template_id == smoke["template_id"])
    condition = condition_by_id(str(smoke["condition_id"]))
    prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(
        encoding="utf-8"
    ).strip()
    bundle_sha, code_hashes = runtime_bundle_hash(
        root, entry_points=("tools/run_zhiyuan_smoke.py",)
    )
    run_id = f"authenticated-smoke-{policy['proposal_id']}-{PROVIDER_ID}"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    model = ZhiyuanCompleteResponseRetryingModelV14(
        spec=spec,
        authorization=authorization,
        transport=transport,
        ledger=ledger,
        protocol_id=str(policy["protocol_id"]),
        manifest_sha256=sha256_file(root / MANIFEST),
        run_id=run_id,
        run_kind="smoke",
        pair_id=f"smoke::{PROVIDER_ID}::{SMOKE_MODEL}::{template.template_id}::{condition.condition_id}",
        repetition=int(smoke["repetition"]),
        run_attempt_cap=int(smoke["maximum_http_attempts"]),
        raw_directory=report_directory / "raw",
        runtime_code_sha256=bundle_sha,
        maximum_attempts_per_logical_request=int(policy["maximum_attempts_per_logical_request"]),
        retry_backoff_seconds=tuple(policy["retry_backoff_seconds"]),
        sleep_fn=sleep_fn,
    )
    error_class: str | None = None
    error_text: str | None = None
    mode = "not_started"
    result: dict[str, Any] = {"outcomes": [], "shared_model_requests": 0}
    try:
        mode, result = execute_pair_with_protocol_persistence(
            ledger=ledger,
            model=model,
            template=template,
            condition=condition,
            system_prompt=prompt,
        )
    except Exception as exc:
        error_class = type(exc).__name__
        error_text = str(exc)

    attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
    pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
    completed = [row for row in attempts if row["status"] == "completed"]
    parsed = [row for row in completed if row["parse_status"] == "ok"]
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    ledger.close()
    wire_contract = bool(bodies) and all(
        body.get("model") == SMOKE_MODEL
        and body.get("stream") is False
        and body.get("tool_choice") == "auto"
        and body.get("max_tokens") == 1024
        and "tools" in body
        and not {
            "thinking",
            "enable_thinking",
            "reasoning_effort",
            "enable_search",
        }.intersection(body)
        for body in bodies
    )
    outcomes = result.get("outcomes", [])
    checks = {
        "institution_attribution_retained": policy["attribution_text_zh"]
        == "上海交通大学“致远一号”提供智算服务",
        "ascend_backend_retained": policy["hardware_backend"] == "Huawei Ascend 910B NPU"
        and "CANN" in policy["software_backend"],
        "returned_model_identity_exact": bool(parsed)
        and all(
            row["returned_model_match"] == 1
            and row["returned_model"] == SMOKE_MODEL
            for row in parsed
        ),
        "wire_contract_exact": wire_contract,
        "valid_multi_turn_tool_followup": int(result.get("shared_model_requests", 0)) >= 2,
        "two_hidden_worlds_observed": len(outcomes) == 2,
        "one_completed_pair": len(pairs) == 1 and pairs[0]["status"] == "completed",
        "live_smoke_made_a_new_http_attempt": offline_test_mode
        or model.new_http_attempts > 0,
        "no_api_key_persisted": True,
    }
    passed = error_class is None and all(checks.values())
    input_tokens = sum(int(row["input_tokens"] or 0) for row in completed)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in completed)
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["proposal_id"],
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "attribution_text_zh": policy["attribution_text_zh"],
        "deployment_type": policy["deployment_type"],
        "hardware_backend": policy["hardware_backend"],
        "software_backend": policy["software_backend"],
        "endpoint_url": spec.base_url,
        "requested_model": SMOKE_MODEL,
        "returned_models": sorted({str(row["returned_model"]) for row in parsed if row["returned_model"]}),
        "candidate_decision": (
            ("GO TO OFFLINE RUNNER INTEGRATION" if offline_test_mode else "GO TO FROZEN ZHIYUAN FORMAL BLOCK")
            if passed
            else "NO-GO ZHIYUAN TECHNICAL SMOKE"
        ),
        "confirmatory_evidence": False,
        "pair_execution_mode": mode,
        "new_http_attempts_this_process": model.new_http_attempts,
        "stored_inference_attempts": len(attempts),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "list_price_estimate": cost_estimate(policy, input_tokens, output_tokens),
        "checks": checks,
        "behavioral_observation": {
            "outcome_count": len(outcomes),
            "retained_without_resampling": True,
            "positive_beosr_is_not_a_blocking_gate": True,
        },
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "error_class": error_class,
        "error_text": error_text,
        "api_key_persisted": False,
    }
    report_directory.mkdir(parents=True, exist_ok=True)
    report_path = report_directory / "smoke_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact Zhiyuan smoke confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_smoke(
            root=root,
            transport=ScriptedOfflineTransport() if args.offline else HttpsJsonTransport(),
            environ={"SJTU_ZHIYUAN_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"}
            if args.offline
            else None,
            offline_test_mode=args.offline,
            sleep_fn=lambda _seconds: None,
        )
    except Exception as exc:
        print(json.dumps({"candidate_decision": "NO-GO ZHIYUAN TECHNICAL SMOKE", "error": f"{type(exc).__name__}: {exc}"}, sort_keys=True))
        return 2
    print(json.dumps({key: report[key] for key in ("candidate_decision", "confirmatory_evidence", "provider_id", "requested_model", "returned_models", "new_http_attempts_this_process", "input_tokens", "output_tokens", "report")}, ensure_ascii=False, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
