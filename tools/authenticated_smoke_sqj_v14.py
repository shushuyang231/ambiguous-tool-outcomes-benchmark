#!/usr/bin/env python3
"""Run the one frozen, non-confirmatory Qwen authenticated smoke for SQJ v1.4."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    HttpsJsonTransport,
    LiveRequestLedger,
    LiveRuntimeError,
    execute_pair_with_persistence,
    sha256_text,
)
from ambiguous_agents.live_runtime_v14 import BudgetedLiveRecoveryModelV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_APPROVE_SQJ_V1_4_QWEN_AUTHENTICATED_SMOKE_ONLY"
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
POLICY = Path("configs/authenticated_smoke_policy_sqj_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_smoke.json")


class SQJV14SmokeError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SQJV14SmokeError(f"Expected JSON object: {path}")
    return value


def audit_smoke_commitment(root: Path) -> dict[str, Any]:
    commitment_path = root / COMMITMENT
    commitment = _json(commitment_path)
    manifest_path = root / MANIFEST
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in commitment.get("committed_files", {}).items()
    }
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(manifest_path),
        "smoke_only_authorized": commitment.get("authenticated_smoke_authorized") is True
        and commitment.get("pilot_authorized") is False
        and commitment.get("formal_authorized") is False,
        "qwen_only": commitment.get("provider_id") == "aliyun_qwen_beijing"
        and commitment.get("requested_model") == "qwen-plus",
        "caps_exact": commitment.get("maximum_http_attempts") == 8
        and commitment.get("smoke_total_token_cap") == 40000,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/authenticated_smoke_sqj_v14.py",
        str(POLICY).replace("\\", "/"),
    ]
    if (root / COMMITMENT).is_file():
        paths.append(str(COMMITMENT).replace("\\", "/"))
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def run_smoke(
    *,
    root: Path,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_directory_override: Path | None = None,
    offline_test_mode: bool = False,
) -> dict[str, Any]:
    manifest_path = root / MANIFEST
    manifest = _json(manifest_path)
    freeze = audit_freeze(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise SQJV14SmokeError("Frozen v1.4 audit failed")
    if not offline_test_mode:
        commitment = audit_smoke_commitment(root)
        if not commitment["passed"]:
            raise SQJV14SmokeError("Smoke execution commitment audit failed")
    elif isinstance(transport, HttpsJsonTransport):
        raise SQJV14SmokeError("Offline test mode cannot use the live HTTPS transport")

    policy = _json(root / POLICY)
    if policy["manifest_sha256"] != sha256_file(manifest_path):
        raise SQJV14SmokeError("Smoke policy is not bound to the frozen manifest")
    if policy.get("pilot_authorized") or policy.get("formal_authorized"):
        raise SQJV14SmokeError("Smoke policy silently authorizes inference")
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    spec = specs[str(policy["provider_id"])]
    if spec.requested_model != policy["requested_model"] or spec.requested_model != "qwen-plus":
        raise SQJV14SmokeError("Qwen resource-plan model mismatch")
    smoke_spec = replace(
        spec, hard_total_token_cap=int(policy["smoke_total_token_cap"])
    )
    authorization = resolve_live_authorization_v14(smoke_spec, environ)
    templates = load_public_templates(
        root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
    )
    template = next(
        item for item in templates if item.template_id == policy["template_id"]
    )
    condition = condition_by_id(str(policy["condition_id"]))
    prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(
        encoding="utf-8"
    ).strip()
    bundle_sha, code_hashes = runtime_bundle_hash(root)
    live_root = (
        run_directory_override
        if run_directory_override is not None
        else root / "runs/sqj_v14"
    )
    report_directory = live_root / "authenticated_smoke" / smoke_spec.provider_id
    ledger = LiveRequestLedger(live_root / "live" / "live.sqlite3")
    run_id = f"authenticated-smoke-{manifest['protocol_id']}-{smoke_spec.provider_id}"
    model = BudgetedLiveRecoveryModelV14(
        spec=smoke_spec,
        authorization=authorization,
        transport=transport,
        ledger=ledger,
        protocol_id=str(manifest["protocol_id"]),
        manifest_sha256=sha256_file(manifest_path),
        run_id=run_id,
        run_kind="smoke",
        pair_id=f"{template.template_id}-{condition.condition_id}-r1",
        repetition=int(policy["repetition"]),
        run_attempt_cap=int(policy["maximum_http_attempts"]),
        raw_directory=report_directory / "raw",
        runtime_code_sha256=bundle_sha,
        maximum_attempts_per_logical_request=int(
            policy["maximum_attempts_per_logical_request"]
        ),
    )
    error_class = None
    error_text = None
    mode = "not_started"
    result: dict[str, Any] = {"outcomes": [], "shared_model_requests": 0}
    try:
        mode, result = execute_pair_with_persistence(
            ledger=ledger,
            model=model,
            template=template,
            condition=condition,
            system_prompt=prompt,
        )
    except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
        error_class = type(exc).__name__
        error_text = str(exc)

    attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
    pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
    ledger.close()
    completed = [row for row in attempts if row["status"] == "completed"]
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    identities_match = bool(completed) and all(
        row["returned_model_match"] == 1 and row["returned_model"] == "qwen-plus"
        for row in completed
    )
    wire_contract = bool(bodies) and all(
        body.get("model") == "qwen-plus"
        and body.get("enable_thinking") is False
        and body.get("stream") is False
        and not any(key in body for key in ("batch", "cache", "context_cache"))
        for body in bodies
    )
    pair_completed = len(pairs) == 1 and pairs[0]["status"] == "completed"
    passed = all((
        error_class is None,
        identities_match,
        wire_contract,
        pair_completed,
        bool(completed),
        all(row["parse_status"] == "ok" for row in completed),
        all(row["status"] != "ambiguous" for row in attempts),
        int(result.get("shared_model_requests", 0)) >= 2,
    ))
    input_tokens = sum(int(row["input_tokens"] or 0) for row in completed)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in completed)
    paygo_estimate = (
        input_tokens * float(policy["list_price_cny_per_million_input"])
        + output_tokens * float(policy["list_price_cny_per_million_output"])
    ) / 1_000_000
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": sha256_file(manifest_path),
        "run_id": run_id,
        "provider_id": smoke_spec.provider_id,
        "endpoint_url": smoke_spec.base_url,
        "requested_model": smoke_spec.requested_model,
        "returned_models": sorted({row["returned_model"] for row in completed}),
        "candidate_decision": (
            "WAIT FOR MANUAL QWEN RESOURCE-PACK BILLING CONFIRMATION"
            if passed
            else "NO-GO PROVIDER: AUTHENTICATED SMOKE FAILED"
        ),
        "confirmatory_evidence": False,
        "pilot_authorized": False,
        "formal_authorized": False,
        "resource_pack_deduction_verified": False,
        "pair_execution_mode": mode,
        "new_http_attempts_this_process": model.new_http_attempts,
        "stored_http_attempts": len(attempts),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "paygo_counterfactual_estimate_cny": round(paygo_estimate, 6),
        "billing_note": "Resource-plan deduction must be verified manually in Alibaba Cloud; automatic pay-as-you-go fallback is possible.",
        "checks": {
            "frozen_manifest_passed_before_network": True,
            "execution_commitment_passed_before_network": not offline_test_mode,
            "returned_model_is_exact_qwen_plus": identities_match,
            "nonthinking_realtime_uncached_wire_contract": wire_contract,
            "all_completed_responses_parse": bool(completed)
            and all(row["parse_status"] == "ok" for row in completed),
            "valid_multi_turn_tool_followup_observed": int(
                result.get("shared_model_requests", 0)
            ) >= 2,
            "no_ambiguous_attempt": all(
                row["status"] != "ambiguous" for row in attempts
            ),
            "one_pair_record_completed": pair_completed,
            "positive_beosr_not_required": True,
        },
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "error_class": error_class,
        "error_text": error_text,
        "api_key_persisted": False,
    }
    report_directory.mkdir(parents=True, exist_ok=True)
    report_path = report_directory / "smoke_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact Qwen smoke confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_smoke(root=root, transport=HttpsJsonTransport())
    except (OSError, ValueError, RuntimeError, ProviderAdapterError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "provider_id": report["provider_id"],
        "requested_model": report["requested_model"],
        "returned_models": report["returned_models"],
        "new_http_attempts_this_process": report["new_http_attempts_this_process"],
        "input_tokens": report["input_tokens"],
        "output_tokens": report["output_tokens"],
        "paygo_counterfactual_estimate_cny": report["paygo_counterfactual_estimate_cny"],
        "confirmatory_evidence": False,
        "pilot_authorized": False,
        "report": report["report"],
    }, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("WAIT") else 3


if __name__ == "__main__":
    raise SystemExit(main())
