#!/usr/bin/env python3
"""Audit the frozen Zhiyuan quota-reset continuation without network use."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.zhiyuan_replication_v14 import PROVIDER_ID
from tools.freeze_zhiyuan_quota_reset_continuation import (
    FROZEN,
    POLICY,
    ContinuationFreezeError,
    _read_json,
    _source_ids,
    source_boundary,
)
from tools.protocol_freeze_audit import sha256_file


ROOT = Path(__file__).resolve().parents[1]


def audit(root: Path = ROOT) -> dict[str, Any]:
    policy = _read_json(root, POLICY)
    manifest = _read_json(root, FROZEN)
    parent_policy = _read_json(root, policy["parent_policy"])
    source_run_id, source_qwen_run_id = _source_ids(parent_policy, str(policy["repair_model"]))
    ledger = InferenceRetryLedgerV14(root / str(policy["parent_ledger"]))
    try:
        boundary = source_boundary(
            ledger=ledger,
            source_run_id=source_run_id,
            source_qwen_run_id=source_qwen_run_id,
        )
        continuation_attempts = [
            dict(row)
            for row in ledger.rows()
            if str(row["run_id"]) in {str(manifest["repair_run_id"]), str(manifest["qwen_run_id"])}
            and str(row["provider_id"]) == PROVIDER_ID
        ]
        continuation_pairs = [
            dict(row)
            for row in ledger.pair_rows()
            if str(row["run_id"]) in {str(manifest["repair_run_id"]), str(manifest["qwen_run_id"])}
            and str(row["provider_id"]) == PROVIDER_ID
        ]
    finally:
        ledger.close()
    checks = {
        "manifest_status_exact": manifest.get("status")
        == "FROZEN_BEFORE_ZHIYUAN_QUOTA_RESET_CONTINUATION",
        "provider_exact": manifest.get("provider_id") == PROVIDER_ID,
        "policy_hash_exact": manifest.get("proposal_policy_sha256") == sha256_file(root / POLICY),
        "parent_manifest_hash_exact": manifest.get("parent_manifest_sha256")
        == sha256_file(root / policy["parent_manifest"]),
        "parent_progress_hash_exact": manifest.get("parent_formal_progress_sha256")
        == sha256_file(root / policy["parent_formal_progress"]),
        "source_run_id_exact": manifest.get("source_run_id") == source_run_id,
        "source_qwen_run_id_exact": manifest.get("source_qwen_run_id") == source_qwen_run_id,
        "source_boundary_exact": manifest.get("source_boundary_sha256") == boundary["boundary_sha256"],
        "source_failure_pair_exact": boundary["failure_pair_ids"] == [manifest.get("source_failure_pair_id")],
        "source_completed_pairs_exact": boundary["pair_status_counts"].get("completed") == 35,
        "source_qwen_empty": boundary["qwen_pair_count"] == 0,
        "outcome_selection_disabled": manifest.get("outcome_based_selection") is False,
        "completed_source_pairs_not_replayed": all(
            str(row["pair_id"]) == str(manifest["source_failure_pair_id"])
            for row in continuation_pairs
            if str(row["run_id"]) == str(manifest["repair_run_id"])
        ),
        "continuation_attempts_do_not_use_unknown_models": all(
            str(row["requested_model"]) in {str(manifest["repair_model"]), str(manifest["qwen_model"])}
            for row in continuation_attempts
        ),
        "formal_not_authorized_at_freeze": manifest.get("formal_api_authorized") is False,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "source_boundary": {
            key: value
            for key, value in boundary.items()
            if key not in {"attempt_digest", "pair_digest"}
        },
        "continuation_attempts": len(continuation_attempts),
        "continuation_pairs": len(continuation_pairs),
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError, ContinuationFreezeError) as exc:
        print(json.dumps({
            "candidate_decision": "NO-GO QUOTA-RESET CONTINUATION AUDIT",
            "model_api_calls": 0,
            "network_requests": 0,
            "error": str(exc),
        }, ensure_ascii=False, sort_keys=True))
        return 3
    decision = (
        "QUOTA-RESET CONTINUATION AUDIT PASSED - GO TO HUMAN FREEZE"
        if report["passed"]
        else "NO-GO QUOTA-RESET CONTINUATION AUDIT"
    )
    print(json.dumps({
        "candidate_decision": decision,
        "model_api_calls": 0,
        "network_requests": 0,
        "checks": report["checks"],
        "source_failure_pair_id": report["source_boundary"]["failure_pair_ids"],
        "continuation_attempts": report["continuation_attempts"],
        "continuation_pairs": report["continuation_pairs"],
    }, ensure_ascii=False, sort_keys=True))
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
