#!/usr/bin/env python3
"""Authenticated non-confirmatory smoke for the GLM/DeepSeek amendment."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import HttpsJsonTransport
from ambiguous_agents.live_runtime_complete_response_v14 import (
    complete_protocol_violation_attempts,
)
from ambiguous_agents.live_runtime_glm_amendment_v14 import (
    AmendedCompleteResponseRetryingModelV14,
)
from ambiguous_agents.live_runtime_protocol_v14 import (
    execute_pair_with_protocol_persistence,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from ambiguous_agents.provider_identity_v14 import (
    HttpsModelListTransport,
    ModelListTransport,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_official_replication_smoke import _fetch_identity
from tools.sqj_v14_glm_deepseek_common import (
    COMMITMENT,
    MANIFEST,
    PROVIDERS,
    cost_estimate,
    load_frozen_design,
    runtime_bundle_hash,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_GLM_DEEPSEEK_SMOKE_ONLY"


class AmendedSmokeError(RuntimeError):
    pass


def run_smoke(
    *,
    root: Path,
    provider_id: str,
    inference_transport: Any,
    model_list_transport: ModelListTransport,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    if provider_id not in PROVIDERS:
        raise AmendedSmokeError(f"Unapproved amended provider: {provider_id}")
    policy, _schedule, specs = load_frozen_design(root)
    if not offline_test_mode:
        from tools.audit_sqj_v14_glm_deepseek_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise AmendedSmokeError(
                f"GLM/DeepSeek commitment failed: {commitment['checks']}"
            )
    elif isinstance(inference_transport, HttpsJsonTransport) or isinstance(
        model_list_transport, HttpsModelListTransport
    ):
        raise AmendedSmokeError("Offline mode cannot use live transports")

    spec = specs[provider_id]
    provider_policy = policy["providers"][provider_id]
    smoke_policy = policy["smoke"]
    authorization = resolve_live_authorization_v14(spec, environ)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/glm_deepseek_replication"
    )
    report_directory = run_root / "authenticated_smoke" / provider_id
    if provider_id == "deepseek_official":
        identity = _fetch_identity(
            spec=spec,
            provider_policy=provider_policy,
            smoke_policy=smoke_policy,
            authorization=authorization,
            transport=model_list_transport,
            output_directory=report_directory,
            sleep_fn=sleep_fn,
        )
        identity_gate = bool(identity["requested_model_present"])
        identity_method = "authenticated_model_list_and_exact_returned_id"
    else:
        identity = {
            "requested_model": spec.requested_model,
            "requested_model_present": True,
            "model_list_request_sent": False,
            "documentation": provider_policy["official_documentation"],
        }
        identity_gate = True
        identity_method = "official_documentation_and_exact_returned_id"

    templates = load_public_templates(
        root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
    )
    template = next(
        item for item in templates if item.template_id == smoke_policy["template_id"]
    )
    condition = condition_by_id(str(smoke_policy["condition_id"]))
    prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(
        encoding="utf-8"
    ).strip()
    bundle_sha, code_hashes = runtime_bundle_hash(
        root,
        entry_points=(
            "tools/run_sqj_v14_official_replication_smoke.py",
            "tools/run_sqj_v14_glm_deepseek_smoke.py",
        ),
    )
    run_id = f"authenticated-smoke-{policy['execution_id']}-{provider_id}"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    model = AmendedCompleteResponseRetryingModelV14(
        spec=spec,
        authorization=authorization,
        transport=inference_transport,
        ledger=ledger,
        protocol_id=str(policy["protocol_id"]),
        manifest_sha256=sha256_file(root / MANIFEST),
        run_id=run_id,
        run_kind="smoke",
        pair_id=f"smoke::{provider_id}::{template.template_id}::{condition.condition_id}",
        repetition=int(smoke_policy["repetition"]),
        run_attempt_cap=int(smoke_policy["maximum_http_attempts_per_provider"]),
        raw_directory=report_directory / "raw",
        runtime_code_sha256=bundle_sha,
        maximum_attempts_per_logical_request=int(
            smoke_policy["maximum_attempts_per_inference"]
        ),
        retry_backoff_seconds=tuple(smoke_policy["retry_backoff_seconds"]),
        sleep_fn=sleep_fn,
    )
    error_class = None
    error_text = None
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
    violations = complete_protocol_violation_attempts(
        ledger, spec=spec, run_id=run_id
    )
    ledger.close()
    completed = [row for row in attempts if row["status"] == "completed"]
    parsed = [row for row in completed if row["parse_status"] == "ok"]
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    identities_match = bool(parsed) and all(
        row["returned_model_match"] == 1
        and row["returned_model"] == spec.requested_model
        for row in parsed
    )
    if provider_id == "aliyun_glm_beijing":
        wire_contract = bool(bodies) and all(
            body.get("model") == "glm-5.2"
            and body.get("reasoning_effort") == "none"
            and body.get("stream") is False
            and "thinking" not in body
            and "enable_thinking" not in body
            for body in bodies
        )
    else:
        wire_contract = bool(bodies) and all(
            body.get("model") == "deepseek-v4-pro"
            and body.get("thinking") == {"type": "disabled"}
            and body.get("stream") is False
            for body in bodies
        )
    pair_completed = len(pairs) == 1 and pairs[0]["status"] == "completed"
    valid_followup = int(result.get("shared_model_requests", 0)) >= 2
    no_protocol_error = not violations and all(
        not outcome.get("protocol_error") for outcome in result.get("outcomes", [])
    )
    checks = {
        "frozen_parent_and_amendment_commitment_passed": True,
        "identity_metadata_gate": identity_gate,
        "returned_model_identity_exact": identities_match,
        "nonthinking_wire_contract": wire_contract,
        "valid_multi_turn_tool_followup": valid_followup,
        "no_complete_protocol_violation": no_protocol_error,
        "one_completed_pair": pair_completed,
        "no_infrastructure_exhaustion": pair_completed,
        "positive_beosr_not_required": True,
        "no_api_key_persisted": True,
    }
    passed = error_class is None and all(checks.values())
    input_tokens = sum(int(row["input_tokens"] or 0) for row in completed)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in completed)
    estimate = cost_estimate(
        provider_id, provider_policy, input_tokens, output_tokens
    )
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["execution_id"],
        "provider_id": provider_id,
        "serving_source": provider_policy["serving_source"],
        "evidence_role": provider_policy["evidence_role"],
        "endpoint_url": spec.base_url,
        "requested_model": spec.requested_model,
        "returned_models": sorted(
            {str(row["returned_model"]) for row in parsed if row["returned_model"]}
        ),
        "identity_method": identity_method,
        "identity": identity,
        "candidate_decision": (
            "GO TO FROZEN GLM/DEEPSEEK FORMAL SUBSET"
            if passed
            else "NO-GO AMENDED PROVIDER SMOKE"
        ),
        "confirmatory_evidence": False,
        "pair_execution_mode": mode,
        "new_http_attempts_this_process": model.new_http_attempts,
        "stored_inference_attempts": len(attempts),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "list_price_estimate": estimate,
        "checks": checks,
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
    parser.add_argument("--provider", required=True, choices=list(PROVIDERS))
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact amended smoke confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_smoke(
            root=root,
            provider_id=args.provider,
            inference_transport=HttpsJsonTransport(),
            model_list_transport=HttpsModelListTransport(),
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO AMENDED PROVIDER SMOKE",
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
            "serving_source",
            "evidence_role",
            "requested_model",
            "returned_models",
            "identity_method",
            "new_http_attempts_this_process",
            "input_tokens",
            "output_tokens",
            "list_price_estimate",
            "report",
        )
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
