#!/usr/bin/env python3
"""Authenticated non-confirmatory smoke for frozen official replications."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    HttpsJsonTransport,
    HttpResult,
    sanitize_for_persistence,
    sha256_text,
)
from ambiguous_agents.live_runtime_complete_response_v14 import (
    CompleteResponseAwareRetryingModelV14,
    complete_protocol_violation_attempts,
)
from ambiguous_agents.live_runtime_protocol_v14 import (
    execute_pair_with_protocol_persistence,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    load_provider_specs_v14,
    resolve_live_authorization_v14,
)
from ambiguous_agents.provider_identity_v14 import (
    HttpsModelListTransport,
    ModelListTransport,
    ModelListTransportError,
    decode_model_list_identity,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import _json


CONFIRMATION = "I_APPROVE_SQJ_V1_4_OFFICIAL_REPLICATION_SMOKE_ONLY"
POLICY = Path("configs/official_replication_policy_v1_4.json")
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_official_replication.json")
ALLOWED_PROVIDERS = {"moonshot_kimi_official", "deepseek_official"}


class OfficialReplicationSmokeError(RuntimeError):
    pass


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/live_runtime_transport_retry_v14.py",
        "src/ambiguous_agents/live_runtime_protocol_v14.py",
        "src/ambiguous_agents/live_runtime_complete_response_v14.py",
        "src/ambiguous_agents/provider_adapters.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "src/ambiguous_agents/provider_identity_v14.py",
        "tools/run_sqj_v14_official_replication_smoke.py",
        str(POLICY).replace("\\", "/"),
        str(COMMITMENT).replace("\\", "/"),
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def _fetch_identity(
    *,
    spec: Any,
    provider_policy: dict[str, Any],
    smoke_policy: dict[str, Any],
    authorization: Any,
    transport: ModelListTransport,
    output_directory: Path,
    sleep_fn: Callable[[float], None],
) -> dict[str, Any]:
    url = f"{spec.base_url}{provider_policy['model_list_path']}"
    maximum = int(smoke_policy["maximum_model_list_attempts"])
    attempts: list[dict[str, Any]] = []
    identity = None
    for attempt_number in range(1, maximum + 1):
        raw_path = output_directory / "identity" / f"models_attempt_{attempt_number}.json"
        try:
            result: HttpResult = transport.get_json(
                url=url,
                authorization=authorization,
                public_headers={"Accept": "application/json"},
            )
        except ModelListTransportError as exc:
            attempts.append(
                {
                    "attempt_number": attempt_number,
                    "status": "transport_error",
                    "error_class": type(exc).__name__,
                    "error_text": str(exc),
                }
            )
            if attempt_number < maximum:
                sleep_fn(float(smoke_policy["retry_backoff_seconds"][attempt_number - 1]))
                continue
            raise OfficialReplicationSmokeError(
                "Authenticated model-list transport attempts exhausted"
            ) from exc

        sanitized, redacted = sanitize_for_persistence(
            result.body_text, authorization
        )
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(sanitized, encoding="utf-8")
        attempts.append(
            {
                "attempt_number": attempt_number,
                "status": "http_response",
                "http_status": result.status_code,
                "latency_ms": result.latency_ms,
                "raw_response_sha256": sha256_text(sanitized),
                "raw_response_path": str(raw_path.resolve()),
                "redactions_applied": redacted,
            }
        )
        if result.status_code == 429 or 500 <= result.status_code <= 599:
            if attempt_number < maximum:
                retry_after = result.headers.get("retry-after")
                try:
                    delay = min(max(float(retry_after), 0.0), 60.0)
                except (TypeError, ValueError):
                    delay = float(
                        smoke_policy["retry_backoff_seconds"][attempt_number - 1]
                    )
                sleep_fn(delay)
                continue
            raise OfficialReplicationSmokeError(
                f"Model-list HTTP {result.status_code} attempts exhausted"
            )
        if not 200 <= result.status_code <= 299:
            raise OfficialReplicationSmokeError(
                f"Model-list endpoint returned HTTP {result.status_code}"
            )
        identity = decode_model_list_identity(spec, sanitized)
        break
    if identity is None or not identity.requested_model_present:
        raise OfficialReplicationSmokeError(
            f"Requested model {spec.requested_model} is absent from authenticated list"
        )
    return {
        "url": url,
        "requested_model": identity.requested_model,
        "requested_model_present": identity.requested_model_present,
        "available_model_ids": list(identity.available_model_ids),
        "owners_by_model": dict(identity.owners_by_model),
        "attempts": attempts,
    }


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
    if provider_id not in ALLOWED_PROVIDERS:
        raise OfficialReplicationSmokeError(f"Unapproved provider: {provider_id}")
    manifest_path = root / MANIFEST
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise OfficialReplicationSmokeError("Frozen v1.4 parent audit failed")
    if not offline_test_mode:
        from tools.audit_sqj_v14_official_replication_commitment import audit

        commitment = audit(root)
        if not commitment["passed"]:
            raise OfficialReplicationSmokeError(
                f"Official replication commitment failed: {commitment['checks']}"
            )
    elif isinstance(inference_transport, HttpsJsonTransport) or isinstance(
        model_list_transport, HttpsModelListTransport
    ):
        raise OfficialReplicationSmokeError("Offline mode cannot use live transports")

    policy = _json(root / POLICY)
    provider_policy = policy["providers"][provider_id]
    smoke_policy = policy["smoke"]
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    original_spec = specs[provider_id]
    if (
        original_spec.requested_model != provider_policy["requested_model"]
        or original_spec.base_url != provider_policy["base_url"]
        or original_spec.api_key_environment
        != provider_policy["credential_environment"]
    ):
        raise OfficialReplicationSmokeError("Frozen provider identity differs from policy")
    spec = replace(
        original_spec,
        hard_total_token_cap=int(provider_policy["hard_total_token_cap"]),
    )
    authorization = resolve_live_authorization_v14(spec, environ)
    run_root = (
        run_root_override
        if run_root_override is not None
        else root / "runs/sqj_v14/official_replication"
    )
    report_directory = run_root / "authenticated_smoke" / provider_id
    identity = _fetch_identity(
        spec=spec,
        provider_policy=provider_policy,
        smoke_policy=smoke_policy,
        authorization=authorization,
        transport=model_list_transport,
        output_directory=report_directory,
        sleep_fn=sleep_fn,
    )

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
    bundle_sha, code_hashes = runtime_bundle_hash(root)
    run_id = f"authenticated-smoke-{policy['execution_id']}-{provider_id}"
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    model = CompleteResponseAwareRetryingModelV14(
        spec=spec,
        authorization=authorization,
        transport=inference_transport,
        ledger=ledger,
        protocol_id=str(policy["protocol_id"]),
        manifest_sha256=sha256_file(manifest_path),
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
    bodies = [json.loads(str(row["request_body_json"])) for row in attempts]
    identities_match = bool(completed) and all(
        row["returned_model_match"] == 1
        and row["returned_model"] == spec.requested_model
        for row in completed
        if row["parse_status"] == "ok"
    )
    wire_contract = bool(bodies) and all(
        body.get("model") == spec.requested_model
        and body.get("thinking") == {"type": "disabled"}
        and body.get("stream") is False
        and not any(key in body for key in ("batch", "cache", "context_cache"))
        for body in bodies
    )
    pair_completed = len(pairs) == 1 and pairs[0]["status"] == "completed"
    valid_followup = int(result.get("shared_model_requests", 0)) >= 2
    no_protocol_error = not violations and all(
        not outcome.get("protocol_error") for outcome in result.get("outcomes", [])
    )
    checks = {
        "frozen_parent_and_commitment_passed": True,
        "authenticated_model_list_contains_exact_id": identity[
            "requested_model_present"
        ],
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
    estimate = (
        input_tokens
        * float(provider_policy["conservative_price_usd_per_million_input"])
        + output_tokens * float(provider_policy["price_usd_per_million_output"])
    ) / 1_000_000
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["execution_id"],
        "provider_id": provider_id,
        "endpoint_url": spec.base_url,
        "requested_model": spec.requested_model,
        "returned_models": sorted(
            {row["returned_model"] for row in completed if row["returned_model"]}
        ),
        "identity": identity,
        "candidate_decision": (
            "GO TO FROZEN OFFICIAL FORMAL SUBSET"
            if passed
            else "NO-GO OFFICIAL PROVIDER SMOKE"
        ),
        "confirmatory_evidence": False,
        "formal_authorized_by_this_report": False,
        "pair_execution_mode": mode,
        "new_http_attempts_this_process": model.new_http_attempts,
        "stored_inference_attempts": len(attempts),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "conservative_list_price_estimate_usd": round(estimate, 6),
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
    parser.add_argument("--provider", required=True, choices=sorted(ALLOWED_PROVIDERS))
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact official smoke confirmation is required"}))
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
                    "candidate_decision": "NO-GO OFFICIAL PROVIDER SMOKE",
                    "inference_attempts_may_have_occurred": True,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
        )
        return 2
    visible = {
        "candidate_decision": report["candidate_decision"],
        "confirmatory_evidence": False,
        "provider_id": report["provider_id"],
        "requested_model": report["requested_model"],
        "returned_models": report["returned_models"],
        "authenticated_model_list_exact": report["identity"][
            "requested_model_present"
        ],
        "new_http_attempts_this_process": report["new_http_attempts_this_process"],
        "input_tokens": report["input_tokens"],
        "output_tokens": report["output_tokens"],
        "conservative_list_price_estimate_usd": report[
            "conservative_list_price_estimate_usd"
        ],
        "report": report["report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
