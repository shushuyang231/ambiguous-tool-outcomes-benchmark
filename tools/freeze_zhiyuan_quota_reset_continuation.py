#!/usr/bin/env python3
"""Freeze the narrow, outcome-blind Zhiyuan quota-reset continuation offline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.zhiyuan_replication_v14 import PROVIDER_ID
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import (
    FORMAL_MODELS,
    MANIFEST as PARENT_MANIFEST,
    load_frozen_design,
    provider_schedule,
)
from tools.ambiguous_outcome_probe import canonical_sha256


ROOT = Path(__file__).resolve().parents[1]
POLICY = Path("configs/zhiyuan_quota_reset_continuation_v1_4.json")
FROZEN = Path("protocol/frozen_manifest_zhiyuan_quota_reset_continuation_v1_4.json")


class ContinuationFreezeError(RuntimeError):
    pass


def _read_json(root: Path, relative: str | Path) -> dict[str, Any]:
    value = json.loads((root / relative).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ContinuationFreezeError(f"Expected JSON object: {relative}")
    return value


def _source_ids(parent_policy: Mapping[str, Any], repair_model: str) -> tuple[str, str]:
    prefix = f"formal-{parent_policy['proposal_id']}-{PROVIDER_ID}"
    return f"{prefix}-{repair_model}", f"{prefix}-qwen3.6-27b"


def source_boundary(
    *,
    ledger: InferenceRetryLedgerV14,
    source_run_id: str,
    source_qwen_run_id: str,
    source_pair_id: str | None = None,
) -> dict[str, Any]:
    attempts = [
        dict(row)
        for row in ledger.rows()
        if str(row["run_id"]) == source_run_id
        and str(row["provider_id"]) == PROVIDER_ID
    ]
    pairs = [
        dict(row)
        for row in ledger.pair_rows()
        if str(row["run_id"]) == source_run_id
        and str(row["provider_id"]) == PROVIDER_ID
    ]
    qwen_pairs = [
        dict(row)
        for row in ledger.pair_rows()
        if str(row["run_id"]) == source_qwen_run_id
        and str(row["provider_id"]) == PROVIDER_ID
    ]
    statuses: dict[str, int] = {}
    for row in pairs:
        status = str(row["status"])
        statuses[status] = statuses.get(status, 0) + 1
    failures = [
        row
        for row in pairs
        if row["status"] == "infrastructure_failure"
    ]
    if source_pair_id is not None:
        failures = [row for row in failures if str(row["pair_id"]) == source_pair_id]
    attempt_digest = [
        {
            key: row.get(key)
            for key in (
                "attempt_key",
                "logical_request_key",
                "pair_id",
                "condition_id",
                "attempt_number",
                "status",
                "retryable",
                "http_status",
                "returned_model",
                "returned_model_match",
                "request_body_sha256",
                "raw_response_sha256",
                "parse_status",
                "error_class",
                "error_text",
            )
        }
        for row in attempts
    ]
    attempt_digest.sort(key=lambda row: (str(row["pair_id"]), int(row["attempt_number"])))
    pair_digest = [
        {
            key: row.get(key)
            for key in (
                "pair_id",
                "template_id",
                "family",
                "condition_id",
                "repetition",
                "status",
                "error_class",
                "error_text",
            )
        }
        for row in pairs
    ]
    pair_digest.sort(key=lambda row: str(row["pair_id"]))
    return {
        "source_run_id": source_run_id,
        "source_qwen_run_id": source_qwen_run_id,
        "attempt_count": len(attempts),
        "pair_count": len(pairs),
        "pair_status_counts": dict(sorted(statuses.items())),
        "qwen_pair_count": len(qwen_pairs),
        "failure_pair_ids": sorted(str(row["pair_id"]) for row in failures),
        "failure_pair_rows": [
            {
                key: row.get(key)
                for key in (
                    "pair_id",
                    "template_id",
                    "family",
                    "condition_id",
                    "repetition",
                    "status",
                    "error_class",
                    "error_text",
                )
            }
            for row in failures
        ],
        "attempt_digest": attempt_digest,
        "pair_digest": pair_digest,
        "boundary_sha256": canonical_sha256(
            {
                "attempt_digest": attempt_digest,
                "pair_digest": pair_digest,
                "qwen_pair_count": len(qwen_pairs),
            }
        ),
    }


def validate_source(
    root: Path = ROOT,
) -> dict[str, Any]:
    proposal = _read_json(root, POLICY)
    parent_policy, schedule, _ = load_frozen_design(root)
    repair_model = str(proposal["repair_model"])
    if tuple(proposal["formal_models"]) != FORMAL_MODELS:
        raise ContinuationFreezeError("Continuation model list differs from parent Zhiyuan models")
    source_run_id, source_qwen_run_id = _source_ids(parent_policy, repair_model)
    source_progress_path = root / str(proposal["parent_formal_progress"])
    source_progress = _read_json(root, proposal["parent_formal_progress"])
    if source_progress.get("candidate_decision") != "STOP AND REVIEW ZHIYUAN FORMAL PREFIX":
        raise ContinuationFreezeError("The retained source prefix is not the expected stopped run")
    if source_progress.get("api_key_persisted") is not False:
        raise ContinuationFreezeError("Source progress does not prove API-key non-persistence")
    ledger = InferenceRetryLedgerV14(root / str(proposal["parent_ledger"]))
    try:
        boundary = source_boundary(
            ledger=ledger,
            source_run_id=source_run_id,
            source_qwen_run_id=source_qwen_run_id,
        )
    finally:
        ledger.close()
    expected_repair = provider_schedule(schedule, repair_model)
    expected_ids = {str(row["pair_id"]) for row in expected_repair}
    checks = {
        "source_progress_exists": source_progress_path.is_file(),
        "source_provider_exact": parent_policy.get("provider_id") == PROVIDER_ID,
        "source_pair_count_36": boundary["pair_count"] == 36,
        "source_completed_pairs_35": boundary["pair_status_counts"].get("completed") == 35,
        "source_infrastructure_failure_count_1": boundary["pair_status_counts"].get("infrastructure_failure") == 1,
        "source_provider_block_count_0": boundary["pair_status_counts"].get("provider_blocked", 0) == 0,
        "source_qwen_pairs_0": boundary["qwen_pair_count"] == 0,
        "failure_pair_is_in_schedule": len(boundary["failure_pair_ids"]) == 1
        and boundary["failure_pair_ids"][0] in expected_ids,
        "failure_class_exact": len(boundary["failure_pair_rows"]) == 1
        and boundary["failure_pair_rows"][0]["error_class"]
        == proposal["source_pair_rule"]["required_source_error_class"],
        "failure_text_contains_429": len(boundary["failure_pair_rows"]) == 1
        and proposal["source_pair_rule"]["required_source_error_text_contains"]
        in str(boundary["failure_pair_rows"][0]["error_text"]),
        "exactly_one_source_failure": len(boundary["failure_pair_ids"]) == 1,
    }
    if not all(checks.values()):
        raise ContinuationFreezeError(f"Source boundary checks failed: {checks}")
    return {
        "proposal": proposal,
        "parent_policy": parent_policy,
        "parent_schedule": schedule,
        "source_progress_sha256": sha256_file(source_progress_path),
        "source_boundary": boundary,
        "checks": checks,
    }


def freeze(root: Path = ROOT) -> dict[str, Any]:
    value = validate_source(root)
    proposal = value["proposal"]
    parent_policy = value["parent_policy"]
    boundary = value["source_boundary"]
    source_run_id, source_qwen_run_id = _source_ids(parent_policy, proposal["repair_model"])
    repair_run_id = f"continuation-{proposal['amendment_id']}-{PROVIDER_ID}-{proposal['repair_model']}"
    qwen_run_id = f"continuation-{proposal['amendment_id']}-{PROVIDER_ID}-{proposal['qwen_model']}"
    manifest = {
        "schema_version": 1,
        "status": "FROZEN_BEFORE_ZHIYUAN_QUOTA_RESET_CONTINUATION",
        "protocol_id": parent_policy["protocol_id"],
        "amendment_id": proposal["amendment_id"],
        "provider_id": PROVIDER_ID,
        "parent_manifest": proposal["parent_manifest"],
        "parent_manifest_sha256": sha256_file(root / proposal["parent_manifest"]),
        "proposal_policy": str(POLICY).replace("\\", "/"),
        "proposal_policy_sha256": sha256_file(root / POLICY),
        "parent_formal_progress": proposal["parent_formal_progress"],
        "parent_formal_progress_sha256": value["source_progress_sha256"],
        "parent_ledger": proposal["parent_ledger"],
        "source_run_id": source_run_id,
        "source_qwen_run_id": source_qwen_run_id,
        "source_boundary_sha256": boundary["boundary_sha256"],
        "source_failure_pair_id": boundary["failure_pair_ids"][0],
        "repair_run_id": repair_run_id,
        "qwen_run_id": qwen_run_id,
        "repair_model": proposal["repair_model"],
        "qwen_model": proposal["qwen_model"],
        "source_completed_pairs_carried_forward": 35,
        "repair_pairs_authorized": 1,
        "qwen_pairs_authorized": 36,
        "outcome_based_selection": False,
        "completed_source_pairs_are_never_resampled": True,
        "qwen_is_started_only_after_repair_success": True,
        "formal_api_authorized": False,
        "model_api_calls_at_freeze": 0,
        "network_requests_at_freeze": 0,
    }
    output = root / FROZEN
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest["manifest"] = str(output.resolve())
    manifest["manifest_sha256"] = sha256_file(output)
    return manifest


def main() -> int:
    try:
        report = freeze()
    except (OSError, ValueError, KeyError, ContinuationFreezeError) as exc:
        print(json.dumps({
            "candidate_decision": "NO-GO QUOTA-RESET CONTINUATION FREEZE",
            "model_api_calls": 0,
            "network_requests": 0,
            "error": str(exc),
        }, ensure_ascii=False, sort_keys=True))
        return 3
    print(json.dumps({
        "candidate_decision": "FROZEN - GO TO OFFLINE QUOTA-RESET CONTINUATION AUDIT",
        "model_api_calls": 0,
        "network_requests": 0,
        "source_failure_pair_id": report["source_failure_pair_id"],
        "source_boundary_sha256": report["source_boundary_sha256"],
        "manifest": report["manifest"],
        "manifest_sha256": report["manifest_sha256"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
