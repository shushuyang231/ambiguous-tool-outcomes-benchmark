#!/usr/bin/env python3
"""Run the next immutable direct-Qwen formal prefix after amendment commitment."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import HttpsJsonTransport, LiveRequestLedger, LiveRuntimeError, execute_pair_with_persistence, sha256_text
from ambiguous_agents.live_runtime_v14 import BudgetedLiveRecoveryModelV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14, resolve_live_authorization_v14
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_APPROVE_NEXT_DIRECT_SQJ_V1_4_QWEN_FORMAL_PREFIX"
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
POLICY = Path("configs/direct_qwen_formal_policy_sqj_v1_4.json")
COMMITMENT = Path("protocol/execution_commitment_sqj_v1_4_direct_qwen_formal.json")


class DirectFormalError(RuntimeError):
    pass


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise DirectFormalError(f"Expected JSON object: {path}")
    return value


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def audit_commitment(root: Path) -> dict[str, Any]:
    value = _json(root / COMMITMENT)
    files = value.get("committed_files") or {}
    file_checks = {
        relative: (root / relative).is_file() and sha256_file(root / relative) == expected
        for relative, expected in files.items()
    }
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_manifest_matches": value.get("parent_manifest_sha256") == sha256_file(root / MANIFEST),
        "direct_formal_only": value.get("direct_qwen_formal_authorized") is True
        and value.get("pilot_prerequisite_removed") is True
        and value.get("other_provider_formal_authorized") is False,
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "counts_and_caps_exact": value.get("formal_pairs") == 756
        and value.get("formal_http_attempt_cap") == 3800
        and value.get("formal_qwen_token_cap") == 4000000,
        "all_committed_hashes_match": bool(file_checks) and all(file_checks.values()),
    }
    return {"passed": all(checks.values()), "checks": checks, "file_checks": file_checks}


def runtime_bundle_hash(root: Path) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "tools/run_sqj_v14_qwen_formal.py",
        str(POLICY).replace("\\", "/"),
        "protocol/gates/phase30_direct_qwen_formal_amendment.md",
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def execute_next_prefix(
    *, root: Path, max_pairs: int, transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None, offline_test_mode: bool = False,
) -> dict[str, Any]:
    manifest_path = root / MANIFEST
    manifest = _json(manifest_path)
    if not audit_freeze(root, manifest_path)["candidate_decision"].startswith("FROZEN"):
        raise DirectFormalError("Frozen parent audit failed")
    if not offline_test_mode:
        commitment = audit_commitment(root)
        if not commitment["passed"]:
            raise DirectFormalError("Direct-formal commitment audit failed")
    elif isinstance(transport, HttpsJsonTransport):
        raise DirectFormalError("Offline formal mode cannot use live HTTPS")
    policy = _json(root / POLICY)
    if max_pairs <= 0 or max_pairs > int(policy["maximum_chunk_pairs"]):
        raise DirectFormalError(f"max_pairs must be between 1 and {policy['maximum_chunk_pairs']}")
    if policy["parent_manifest_sha256"] != sha256_file(manifest_path):
        raise DirectFormalError("Formal policy is not bound to the frozen manifest")
    schedule_path = root / SCHEDULE
    if policy["formal_schedule_sha256"] != sha256_file(schedule_path):
        raise DirectFormalError("Formal schedule hash mismatch")
    billing = _json(root / policy["required_billing_attestation"])
    if not str(billing.get("candidate_decision", "")).startswith("RESOURCE PACK CONFIRMED"):
        raise DirectFormalError("Resource-pack billing attestation is missing")
    schedule = [row for row in _rows(schedule_path) if row["provider_id"] == policy["provider_id"]]
    schedule.sort(key=lambda row: int(row["endpoint_order"]))
    if len(schedule) != int(policy["formal_pairs"]):
        raise DirectFormalError("Qwen formal schedule count mismatch")
    specs = load_provider_specs_v14(root / "configs/provider_plan_sqj_v1_4.json")
    spec = replace(specs[policy["provider_id"]], hard_total_token_cap=int(policy["formal_qwen_token_cap_including_smoke"]))
    authorization = resolve_live_authorization_v14(spec, environ)
    # The formal schedule is built from the public confirmatory catalog (81
    # generated templates), not the nine development-only templates used by
    # the discarded pilot layer.  Keeping this distinction explicit prevents
    # a formal row from being silently treated as an unknown task.
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    run_root = run_root_override if run_root_override is not None else root / "runs/sqj_v14"
    ledger = LiveRequestLedger(run_root / "live/live.sqlite3")
    run_id = f"formal-{manifest['protocol_id']}-{spec.provider_id}"
    existing = {row["pair_id"] for row in ledger.pair_rows() if row["run_id"] == run_id and row["provider_id"] == spec.provider_id}
    bundle_sha, code_hashes = runtime_bundle_hash(root)
    processed = 0
    stopped_error_class = None
    stopped_error_text = None
    for row in schedule:
        if row["pair_id"] in existing:
            continue
        if processed >= max_pairs:
            break
        template = templates.get(row["template_id"])
        if template is None:
            raise DirectFormalError(f"Unknown development template: {row['template_id']}")
        prompt = (root / row["prompt_path"]).read_text(encoding="utf-8").strip()
        if sha256_text(prompt) != row["prompt_sha256"]:
            raise DirectFormalError(f"Prompt hash mismatch: {row['pair_id']}")
        model = BudgetedLiveRecoveryModelV14(
            spec=spec, authorization=authorization, transport=transport, ledger=ledger,
            protocol_id=str(manifest["protocol_id"]), manifest_sha256=sha256_file(manifest_path),
            run_id=run_id, run_kind="formal", pair_id=row["pair_id"], repetition=int(row["repetition"]),
            run_attempt_cap=int(policy["formal_http_attempt_cap"]),
            raw_directory=run_root / "formal/raw" / spec.provider_id,
            runtime_code_sha256=bundle_sha, maximum_attempts_per_logical_request=3,
        )
        try:
            execute_pair_with_persistence(
                ledger=ledger, model=model, template=template,
                condition=condition_by_id(row["condition_id"]), system_prompt=prompt,
            )
        except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
            stopped_error_class = type(exc).__name__
            stopped_error_text = str(exc)
            break
        processed += 1
        existing.add(row["pair_id"])
    attempts = [row for row in ledger.rows() if row["run_id"] == run_id]
    pairs = [row for row in ledger.pair_rows() if row["run_id"] == run_id]
    qwen_completed = [row for row in ledger.rows() if row["provider_id"] == spec.provider_id and row["status"] == "completed"]
    ledger.close()
    completed_pairs = sum(row["status"] == "completed" for row in pairs)
    infrastructure_pairs = sum(row["status"] == "infrastructure_failure" for row in pairs)
    provider_blocks = sum(row["status"] == "provider_blocked" for row in pairs)
    report = {
        "schema_version": 1, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": "DIRECT QWEN FORMAL BLOCK COMPLETE" if completed_pairs == len(schedule) and infrastructure_pairs == 0 and provider_blocks == 0 else "CONTINUE DIRECT QWEN FORMAL PREFIX" if stopped_error_class is None else "STOP AND REVIEW DIRECT QWEN FORMAL RUN",
        "protocol_id": manifest["protocol_id"], "amendment_id": policy["amendment_id"],
        "manifest_sha256": sha256_file(manifest_path), "provider_id": spec.provider_id,
        "requested_model": spec.requested_model, "confirmatory_evidence": True,
        "formal_authorized": True, "scheduled_pairs": len(schedule),
        "newly_completed_pairs_this_process": processed, "completed_pairs": completed_pairs,
        "infrastructure_failure_pairs": infrastructure_pairs, "provider_block_pairs": provider_blocks,
        "remaining_pairs": len(schedule) - len(pairs), "formal_http_attempts": len(attempts),
        "formal_input_tokens": sum(int(row["input_tokens"] or 0) for row in attempts),
        "formal_output_tokens": sum(int(row["output_tokens"] or 0) for row in attempts),
        "aggregate_qwen_tokens_including_smoke": sum(int(row["total_tokens"] or 0) for row in qwen_completed),
        "returned_models": sorted({row["returned_model"] for row in attempts if row["returned_model"]}),
        "stopped_error_class": stopped_error_class, "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha, "code_file_hashes": code_hashes,
    }
    output = run_root / "formal" / "progress_aliyun_qwen_beijing.json"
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
        print(json.dumps({"error": "Exact direct-formal prefix confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = execute_next_prefix(root=root, max_pairs=args.max_pairs, transport=HttpsJsonTransport())
    except (OSError, ValueError, RuntimeError, ProviderAdapterError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    print(json.dumps({key: report[key] for key in (
        "candidate_decision", "amendment_id", "provider_id", "requested_model",
        "newly_completed_pairs_this_process", "completed_pairs", "scheduled_pairs",
        "remaining_pairs", "formal_http_attempts", "formal_input_tokens",
        "formal_output_tokens", "aggregate_qwen_tokens_including_smoke",
        "returned_models", "stopped_error_class", "formal_authorized", "report"
    )}, sort_keys=True))
    return 0 if report["stopped_error_class"] is None else 3


if __name__ == "__main__":
    raise SystemExit(main())
