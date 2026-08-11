#!/usr/bin/env python3
"""Run the next immutable Qwen pilot prefix for SQJ v1.4."""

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


CONFIRMATION = "I_APPROVE_NEXT_FROZEN_SQJ_V1_4_QWEN_PILOT_PREFIX"
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/pilot_schedule.jsonl")
POLICY = Path("configs/pilot_policy_sqj_v1_4_qwen.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_qwen_pilot.json")


class SQJV14PilotError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SQJV14PilotError(f"Expected object: {path}")
    return value


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def audit_pilot_commitment(root: Path) -> dict[str, Any]:
    commitment = _json(root / COMMITMENT)
    files = commitment.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file()
        and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": commitment.get("status") == "frozen",
        "parent_manifest_matches": commitment.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST),
        "qwen_pilot_only": commitment.get("qwen_pilot_authorized") is True
        and commitment.get("other_provider_pilots_authorized") is False
        and commitment.get("formal_authorized") is False,
        "counts_and_caps_exact": commitment.get("scheduled_pairs") == 63
        and commitment.get("pilot_http_attempt_cap") == 220
        and commitment.get("pilot_qwen_token_cap") == 600000,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/run_sqj_v14_qwen_pilot.py",
        str(POLICY).replace("\\", "/"),
    ]
    if (root / COMMITMENT).is_file():
        paths.append(str(COMMITMENT).replace("\\", "/"))
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def execute_next_prefix(
    *,
    root: Path,
    max_pairs: int,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
) -> dict[str, Any]:
    manifest_path = root / MANIFEST
    manifest = _json(manifest_path)
    freeze = audit_freeze(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise SQJV14PilotError("Frozen parent audit failed")
    if not offline_test_mode:
        commitment = audit_pilot_commitment(root)
        if not commitment["passed"]:
            raise SQJV14PilotError("Pilot execution commitment audit failed")
    elif isinstance(transport, HttpsJsonTransport):
        raise SQJV14PilotError("Offline pilot mode cannot use live HTTPS")
    policy = _json(root / POLICY)
    if max_pairs <= 0 or max_pairs > int(policy["maximum_chunk_pairs"]):
        raise SQJV14PilotError(
            f"max_pairs must be between 1 and {policy['maximum_chunk_pairs']}"
        )
    if policy["parent_manifest_sha256"] != sha256_file(manifest_path):
        raise SQJV14PilotError("Pilot policy manifest binding mismatch")
    schedule_path = root / SCHEDULE
    if policy["pilot_schedule_sha256"] != sha256_file(schedule_path):
        raise SQJV14PilotError("Pilot schedule hash mismatch")
    billing_path = root / str(policy["required_billing_attestation"])
    billing = _json(billing_path)
    if not str(billing.get("candidate_decision", "")).startswith("RESOURCE PACK CONFIRMED"):
        raise SQJV14PilotError("Passing resource-pack attestation is missing")
    schedule = [
        row for row in _rows(schedule_path)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    if len(schedule) != int(policy["scheduled_pairs"]):
        raise SQJV14PilotError("Qwen pilot schedule count mismatch")
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    original_spec = specs[str(policy["provider_id"])]
    spec = replace(
        original_spec,
        hard_total_token_cap=int(
            policy["pilot_aggregate_qwen_token_cap_including_smoke"]
        ),
    )
    authorization = resolve_live_authorization_v14(spec, environ)
    templates = {
        item.template_id: item for item in load_public_templates(
            root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
        )
    }
    run_root = run_root_override if run_root_override is not None else root / "runs/sqj_v14"
    ledger = LiveRequestLedger(run_root / "live/live.sqlite3")
    run_id = f"pilot-{manifest['protocol_id']}-{spec.provider_id}"
    existing_pairs = {
        row["pair_id"] for row in ledger.pair_rows()
        if row["run_id"] == run_id and row["provider_id"] == spec.provider_id
    }
    bundle_sha, code_hashes = runtime_bundle_hash(root)
    processed = 0
    stopped_error_class = None
    stopped_error_text = None
    for row in schedule:
        if row["pair_id"] in existing_pairs:
            continue
        if processed >= max_pairs:
            break
        template = templates.get(row["template_id"])
        if template is None:
            raise SQJV14PilotError(f"Unknown development template: {row['template_id']}")
        prompt = (root / row["prompt_path"]).read_text(encoding="utf-8").strip()
        if sha256_text(prompt) != row["prompt_sha256"]:
            raise SQJV14PilotError(f"Prompt hash mismatch: {row['pair_id']}")
        model = BudgetedLiveRecoveryModelV14(
            spec=spec,
            authorization=authorization,
            transport=transport,
            ledger=ledger,
            protocol_id=str(manifest["protocol_id"]),
            manifest_sha256=sha256_file(manifest_path),
            run_id=run_id,
            run_kind="pilot",
            pair_id=row["pair_id"],
            repetition=int(row["repetition"]),
            run_attempt_cap=int(policy["pilot_http_attempt_cap"]),
            raw_directory=run_root / "pilot/raw" / spec.provider_id,
            runtime_code_sha256=bundle_sha,
            maximum_attempts_per_logical_request=3,
        )
        try:
            execute_pair_with_persistence(
                ledger=ledger,
                model=model,
                template=template,
                condition=condition_by_id(row["condition_id"]),
                system_prompt=prompt,
            )
        except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
            stopped_error_class = type(exc).__name__
            stopped_error_text = str(exc)
            break
        processed += 1
        existing_pairs.add(row["pair_id"])

    attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
    pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
    all_qwen_attempts = [
        row for row in ledger.rows()
        if row["provider_id"] == spec.provider_id and row["status"] == "completed"
    ]
    ledger.close()
    completed_pairs = sum(row["status"] == "completed" for row in pairs)
    infrastructure_pairs = sum(row["status"] == "infrastructure_failure" for row in pairs)
    blocked_pairs = sum(row["status"] == "provider_blocked" for row in pairs)
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": (
            "QWEN PILOT BLOCK COMPLETE - GO TO OFFLINE PILOT ANALYSIS"
            if completed_pairs == len(schedule) and infrastructure_pairs == 0 and blocked_pairs == 0
            else "CONTINUE NEXT FROZEN QWEN PILOT PREFIX"
            if stopped_error_class is None
            else "STOP AND REVIEW QWEN PILOT"
        ),
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": sha256_file(manifest_path),
        "provider_id": spec.provider_id,
        "requested_model": spec.requested_model,
        "confirmatory_evidence": False,
        "formal_authorized": False,
        "scheduled_pairs": len(schedule),
        "newly_completed_pairs_this_process": processed,
        "completed_pairs": completed_pairs,
        "infrastructure_failure_pairs": infrastructure_pairs,
        "provider_block_pairs": blocked_pairs,
        "remaining_pairs": len(schedule) - len(pairs),
        "pilot_http_attempts": len(attempts),
        "pilot_input_tokens": sum(int(row["input_tokens"] or 0) for row in attempts),
        "pilot_output_tokens": sum(int(row["output_tokens"] or 0) for row in attempts),
        "aggregate_qwen_tokens_including_smoke": sum(
            int(row["total_tokens"] or 0) for row in all_qwen_attempts
        ),
        "returned_models": sorted({
            row["returned_model"] for row in attempts if row["returned_model"]
        }),
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
    }
    output = run_root / "pilot" / "progress_aliyun_qwen_beijing.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pairs", type=int, default=9)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact next-prefix confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = execute_next_prefix(
            root=root,
            max_pairs=args.max_pairs,
            transport=HttpsJsonTransport(),
        )
    except (OSError, ValueError, RuntimeError, ProviderAdapterError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps({key: report[key] for key in (
        "candidate_decision", "provider_id", "requested_model",
        "newly_completed_pairs_this_process", "completed_pairs", "scheduled_pairs",
        "remaining_pairs", "pilot_http_attempts", "pilot_input_tokens",
        "pilot_output_tokens", "aggregate_qwen_tokens_including_smoke",
        "returned_models", "stopped_error_class", "formal_authorized", "report"
    )}, sort_keys=True))
    return 0 if report["stopped_error_class"] is None else 3


if __name__ == "__main__":
    raise SystemExit(main())
