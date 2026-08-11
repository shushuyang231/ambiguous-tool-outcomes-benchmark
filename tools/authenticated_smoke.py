#!/usr/bin/env python3
"""Run one explicitly authorized, non-confirmatory authenticated provider smoke."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    HttpsJsonTransport,
    LiveRecoveryModel,
    LiveRequestLedger,
    LiveRuntimeError,
    execute_pair_with_persistence,
    sha256_text,
)
from ambiguous_agents.provider_adapters import (
    ProviderAdapterError,
    load_provider_specs,
    resolve_live_authorization,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.execution_commitment_audit import audit_execution_commitment
from tools.protocol_freeze_audit import audit_manifest, sha256_file


CONFIRMATION = "I_APPROVE_AUTHENTICATED_SMOKE_ONLY"


def load_policy(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise ValueError("Unsupported authenticated-smoke policy")
    return value


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "tools/authenticated_smoke.py",
        "configs/authenticated_smoke_policy.json",
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def run_smoke(
    *,
    root: Path,
    provider_id: str,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_directory_override: Path | None = None,
) -> dict[str, Any]:
    manifest_path = root / "protocol/frozen_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    freeze = audit_manifest(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise RuntimeError("Frozen protocol audit failed; live smoke is prohibited")
    execution = audit_execution_commitment(
        root, root / "protocol/execution_commitment.json"
    )
    if not execution["candidate_decision"].startswith("EXECUTION"):
        raise RuntimeError("Execution commitment audit failed; live smoke is prohibited")
    policy_path = root / "configs/authenticated_smoke_policy.json"
    policy = load_policy(policy_path)
    if policy["protocol_id"] != manifest["protocol_id"]:
        raise RuntimeError("Smoke policy and frozen protocol IDs differ")
    if provider_id not in policy["providers"]:
        raise ValueError(f"Provider {provider_id} is not approved for smoke")

    specs = load_provider_specs(root / "configs/provider_plan.json")
    spec = specs[provider_id]
    authorization = resolve_live_authorization(spec, environ)
    templates = load_public_templates(
        root / "data/public/ambiguous_outcomes/templates.jsonl"
    )
    template = next(
        item for item in templates if item.template_id == policy["template_id"]
    )
    condition = condition_by_id(str(policy["condition_id"]))
    prompt = (
        root / "prompts/ambiguous_outcomes/system_reliability.txt"
    ).read_text(encoding="utf-8").strip()
    bundle_sha, code_hashes = runtime_bundle_hash(root)
    run_id = f"authenticated-smoke-{manifest['protocol_id']}-{provider_id}"
    run_directory = (
        run_directory_override
        if run_directory_override is not None
        else root
        / "runs/authenticated_smoke"
        / str(manifest["protocol_id"])
        / provider_id
    )
    ledger = LiveRequestLedger(run_directory / "smoke.sqlite3")
    model = LiveRecoveryModel(
        spec=spec,
        authorization=authorization,
        transport=transport,
        ledger=ledger,
        protocol_id=str(manifest["protocol_id"]),
        manifest_sha256=sha256_file(manifest_path),
        run_id=run_id,
        run_kind="smoke",
        pair_id=f"{template.template_id}-{condition.condition_id}-r1",
        repetition=int(policy["repetition"]),
        run_attempt_cap=int(policy["maximum_http_attempts_per_provider"]),
        raw_directory=run_directory / "raw",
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

    rows = ledger.rows()
    pair_rows = ledger.pair_rows()
    ledger.close()
    completed = [row for row in rows if row["status"] == "completed"]
    identities_match = bool(completed) and all(
        row["returned_model_match"] == 1 for row in completed
    )
    parses_valid = bool(completed) and all(row["parse_status"] == "ok" for row in completed)
    valid_tool_followup = int(result.get("shared_model_requests", 0)) >= 2
    kimi_reasoning_replayed = True
    if provider_id == "aliyun_kimi_beijing":
        later_bodies = [
            json.loads(row["request_body_json"])
            for row in rows
            if row["model_turn_index"] > 1
        ]
        kimi_reasoning_replayed = bool(later_bodies) and any(
            any(
                isinstance(message.get("reasoning_content"), str)
                and bool(message["reasoning_content"])
                for message in body["messages"]
            )
            for body in later_bodies
        )
    no_ambiguous = all(row["status"] != "ambiguous" for row in rows)
    pair_completed = bool(pair_rows) and pair_rows[-1]["status"] == "completed"
    passed = all(
        [
            error_class is None,
            identities_match,
            parses_valid,
            valid_tool_followup,
            kimi_reasoning_replayed,
            no_ambiguous,
            pair_completed,
        ]
    )
    input_tokens = sum(int(row["input_tokens"] or 0) for row in completed)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in completed)
    provider_plan = json.loads(
        (root / "configs/provider_plan.json").read_text(encoding="utf-8")
    )
    provider_row = next(
        item for item in provider_plan["providers"] if item["provider_id"] == provider_id
    )
    pricing = provider_row["pricing"]
    estimated_cost = (
        input_tokens * float(pricing["input_per_million"])
        + output_tokens * float(pricing["output_per_million"])
    ) / 1_000_000
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": sha256_file(manifest_path),
        "run_id": run_id,
        "provider_id": provider_id,
        "endpoint_url": spec.base_url,
        "requested_model": spec.requested_model,
        "returned_models": sorted(
            {str(row["returned_model"]) for row in completed if row["returned_model"]}
        ),
        "evidence_role": policy["evidence_role"],
        "candidate_decision": (
            "GO TO FROZEN PILOT FOR THIS PROVIDER"
            if passed
            else "NO-GO PROVIDER: AUTHENTICATED SMOKE FAILED"
        ),
        "pair_execution_mode": mode,
        "new_http_attempts_this_process": model.new_http_attempts,
        "stored_http_attempts": len(rows),
        "status_counts": {
            status: sum(row["status"] == status for row in rows)
            for status in ("pending", "completed", "failed", "ambiguous")
        },
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_cost": {
            "currency": pricing["currency"],
            "amount": round(estimated_cost, 6),
            "billing_note": "estimate from reported tokens and dated list price; provider billing is authoritative",
        },
        "checks": {
            "frozen_manifest_passed_before_network": True,
            "returned_model_identity_matches": identities_match,
            "all_completed_responses_parse": parses_valid,
            "valid_multi_turn_tool_followup_observed": valid_tool_followup,
            "kimi_reasoning_content_replayed": kimi_reasoning_replayed,
            "no_ambiguous_attempt": no_ambiguous,
            "pair_record_completed": pair_completed,
            "positive_beosr_not_required_for_smoke": True,
        },
        "pair_beosr_descriptive_only": (
            sum(bool(item.get("exactly_once_success")) for item in result.get("outcomes", []))
            / len(result["outcomes"])
            if result.get("outcomes")
            else None
        ),
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "error_class": error_class,
        "error_text": error_text,
        "api_key_persisted": False,
        "confirmatory_evidence": False,
    }
    run_directory.mkdir(parents=True, exist_ok=True)
    report_path = run_directory / "smoke_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(report_path.resolve())
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--confirm", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact live-smoke confirmation phrase is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = run_smoke(
            root=root,
            provider_id=args.provider,
            transport=HttpsJsonTransport(),
        )
    except (OSError, ValueError, RuntimeError, ProviderAdapterError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "provider_id": report["provider_id"],
                "requested_model": report["requested_model"],
                "returned_models": report["returned_models"],
                "new_http_attempts_this_process": report["new_http_attempts_this_process"],
                "input_tokens": report["input_tokens"],
                "output_tokens": report["output_tokens"],
                "estimated_cost": report["estimated_cost"],
                "confirmatory_evidence": False,
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
