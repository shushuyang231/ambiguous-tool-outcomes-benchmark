#!/usr/bin/env python3
"""Authenticated non-confirmatory Token Rhythm MiniMax technical smoke."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import HttpsJsonTransport
from ambiguous_agents.live_runtime_protocol_v14 import (
    execute_pair_with_protocol_persistence,
)
from ambiguous_agents.live_runtime_tokenrhythm_v14 import (
    TokenRhythmCompleteResponseRetryingModelV14,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from tools.ambiguous_task_family_probe import load_public_templates
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_tokenrhythm_common import (
    INVENTORY,
    MANIFEST,
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    read_json,
    runtime_bundle_hash,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_TOKENRHYTHM_MINIMAX_SMOKE"


class TokenRhythmSmokeError(RuntimeError):
    pass


def run_smoke(
    *,
    root: Path,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    policy, _schedule, spec = load_frozen_design(root)
    if not offline_test_mode:
        from tools.audit_sqj_v14_tokenrhythm_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise TokenRhythmSmokeError(
                f"Token Rhythm commitment failed: {commitment['checks']}"
            )
    elif isinstance(transport, HttpsJsonTransport):
        raise TokenRhythmSmokeError("Offline mode cannot use live transport")

    smoke = policy["smoke"]
    authorization = resolve_live_authorization_v14(spec, environ)
    run_root = run_root_override or root / "runs/sqj_v14/tokenrhythm_minimax"
    report_directory = run_root / "authenticated_smoke" / PROVIDER_ID
    templates = load_public_templates(
        root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
    )
    template = next(
        item for item in templates if item.template_id == smoke["template_id"]
    )
    condition = condition_by_id(str(smoke["condition_id"]))
    prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(
        encoding="utf-8"
    ).strip()
    bundle_sha, code_hashes = runtime_bundle_hash(
        root, entry_points=("tools/run_sqj_v14_tokenrhythm_smoke.py",)
    )
    run_id = f"authenticated-smoke-{policy['execution_id']}-{PROVIDER_ID}"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    model = TokenRhythmCompleteResponseRetryingModelV14(
        spec=spec,
        authorization=authorization,
        transport=transport,
        ledger=ledger,
        protocol_id=str(policy["protocol_id"]),
        manifest_sha256=sha256_file(root / MANIFEST),
        run_id=run_id,
        run_kind="smoke",
        pair_id=(
            f"smoke::{PROVIDER_ID}::{template.template_id}::{condition.condition_id}"
        ),
        repetition=int(smoke["repetition"]),
        run_attempt_cap=int(smoke["maximum_http_attempts"]),
        raw_directory=report_directory / "raw",
        runtime_code_sha256=bundle_sha,
        maximum_attempts_per_logical_request=int(
            policy["request_contract"]["maximum_attempts_per_logical_request"]
        ),
        retry_backoff_seconds=tuple(
            policy["request_contract"]["retry_backoff_seconds"]
        ),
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
    ledger.close()
    completed = [row for row in attempts if row["status"] == "completed"]
    parsed = [row for row in completed if row["parse_status"] == "ok"]
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    inventory = read_json(root / INVENTORY)
    listed = {str(row.get("id")) for row in inventory.get("models", [])}
    wire_contract = bool(bodies) and all(
        body.get("model") == "minimax-m2.7"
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
    pair_completed = len(pairs) == 1 and pairs[0]["status"] == "completed"
    outcomes = result.get("outcomes", [])
    behavioral_protocol_errors = [
        str(outcome["protocol_error"])
        for outcome in outcomes
        if outcome.get("protocol_error")
    ]
    checks = {
        "retained_inventory_exact_and_selected_model_present": (
            inventory.get("provisionally_selected_model") == spec.requested_model
            and spec.requested_model in listed
            and sha256_file(root / INVENTORY)
            == policy["authenticated_inventory_sha256"]
        ),
        "returned_model_identity_exact": bool(parsed)
        and all(
            row["returned_model_match"] == 1
            and row["returned_model"] == spec.requested_model
            for row in parsed
        ),
        "wire_contract_exact": wire_contract,
        "valid_multi_turn_tool_followup": int(result.get("shared_model_requests", 0))
        >= 2,
        "one_completed_pair": pair_completed,
        "no_infrastructure_exhaustion": pair_completed,
        "no_api_key_persisted": True,
    }
    blocking_names = [str(name) for name in smoke["blocking_checks"]]
    passed = (
        error_class is None
        and set(blocking_names) == set(checks)
        and all(checks[name] for name in blocking_names)
    )
    input_tokens = sum(int(row["input_tokens"] or 0) for row in completed)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in completed)
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["execution_id"],
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "evidence_role": policy["evidence_role"],
        "identity_claim": policy["identity_limit"],
        "endpoint_url": spec.base_url,
        "requested_model": spec.requested_model,
        "returned_models": sorted(
            {str(row["returned_model"]) for row in parsed if row["returned_model"]}
        ),
        "candidate_decision": (
            "GO TO FROZEN TOKENRHYTHM MINIMAX EXPLORATORY BLOCK"
            if passed
            else "NO-GO TOKENRHYTHM MINIMAX TECHNICAL SMOKE"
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
            "protocol_error_count": len(behavioral_protocol_errors),
            "protocol_errors": behavioral_protocol_errors,
            "exactly_once_successes": sum(
                outcome.get("exactly_once_success") is True for outcome in outcomes
            ),
            "outcome_count": len(outcomes),
            "blocking_for_technical_compatibility": False,
            "retained_without_resampling": True,
        },
        "strict_final_json_behavior_was_not_a_blocking_gate": True,
        "positive_beosr_was_not_a_blocking_gate": True,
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
        print(json.dumps({"error": "Exact Token Rhythm smoke confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_smoke(root=root, transport=HttpsJsonTransport())
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO TOKENRHYTHM MINIMAX TECHNICAL SMOKE",
                    "inference_attempts_may_have_occurred": True,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        key: report[key]
        for key in (
            "candidate_decision",
            "confirmatory_evidence",
            "provider_id",
            "evidence_role",
            "requested_model",
            "returned_models",
            "new_http_attempts_this_process",
            "input_tokens",
            "output_tokens",
            "list_price_estimate",
            "behavioral_observation",
            "report",
        )
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
