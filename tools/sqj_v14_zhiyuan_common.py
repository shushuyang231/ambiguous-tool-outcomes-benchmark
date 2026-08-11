"""Shared helpers for the frozen SJTU Zhiyuan v1.4 amendment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from ambiguous_agents.live_runtime import sha256_text
from ambiguous_agents.zhiyuan_replication_v14 import (
    FORMAL_MODELS,
    PROVIDER_ID,
    build_zhiyuan_spec,
    derive_zhiyuan_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from tools.protocol_freeze_audit import sha256_file


POLICY = Path("configs/zhiyuan_addition_proposal_v1_4.json")
MANIFEST = Path("protocol/frozen_manifest_zhiyuan_addition_v1_4.json")
PARENT_MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
PARENT_SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
FORMAL_SCHEDULE = Path(
    "protocol/execution_schedules_sqj_v1_4_zhiyuan/formal_schedule.jsonl"
)


class ZhiyuanReplicationError(RuntimeError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ZhiyuanReplicationError(f"Expected JSON object: {path}")
    return value


def load_frozen_design(
    root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    policy = read_json(root / POLICY)
    manifest = read_json(root / MANIFEST)
    checks = {
        "manifest_frozen_before_smoke": manifest.get("status")
        == "FROZEN_BEFORE_ZHIYUAN_SMOKE",
        "manifest_provider": manifest.get("provider_id") == PROVIDER_ID,
        "manifest_policy_hash": manifest.get("proposal_policy_sha256")
        == sha256_file(root / POLICY),
        "manifest_parent_hash": manifest.get("parent_manifest_sha256")
        == sha256_file(root / PARENT_MANIFEST),
        "manifest_parent_schedule_hash": manifest.get("parent_schedule_sha256")
        == sha256_file(root / PARENT_SCHEDULE),
        "manifest_schedule_hash": manifest.get("formal_schedule_sha256")
        == sha256_file(root / FORMAL_SCHEDULE),
        "formal_not_authorized_at_freeze": manifest.get("formal_api_authorized")
        is False,
    }
    if not all(checks.values()):
        raise ZhiyuanReplicationError(f"Frozen Zhiyuan manifest failed: {checks}")
    parent = load_parent_schedule(root / PARENT_SCHEDULE)
    derived = derive_zhiyuan_schedule(parent)
    if derived_schedule_sha256(derived) != manifest.get("derived_schedule_sha256"):
        raise ZhiyuanReplicationError("Derived Zhiyuan schedule hash mismatch")
    stored = [
        json.loads(line)
        for line in (root / FORMAL_SCHEDULE).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if stored != derived:
        raise ZhiyuanReplicationError("Stored Zhiyuan schedule differs from derivation")
    if len(stored) != int(policy["formal_pairs_default"]):
        raise ZhiyuanReplicationError("Zhiyuan formal pair count changed")
    return policy, stored, {
        model: build_zhiyuan_spec(policy, model) for model in FORMAL_MODELS
    }


def provider_schedule(
    schedule: Iterable[Mapping[str, Any]], model: str
) -> list[dict[str, Any]]:
    rows = [
        dict(row)
        for row in schedule
        if row["provider_id"] == PROVIDER_ID and row["requested_model"] == model
    ]
    rows.sort(key=lambda row: int(row["endpoint_order"]))
    if len(rows) != 36:
        raise ZhiyuanReplicationError(f"Expected exactly 36 rows for {model}")
    return rows


def runtime_bundle_hash(
    root: Path, *, entry_points: Iterable[str]
) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/analysis.py",
        "src/ambiguous_agents/counterfactual_engine.py",
        "src/ambiguous_agents/live_runtime.py",
        "src/ambiguous_agents/live_runtime_v14.py",
        "src/ambiguous_agents/live_runtime_transport_retry_v14.py",
        "src/ambiguous_agents/live_runtime_protocol_v14.py",
        "src/ambiguous_agents/live_runtime_complete_response_v14.py",
        "src/ambiguous_agents/live_runtime_zhiyuan_v14.py",
        "src/ambiguous_agents/provider_adapters.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "src/ambiguous_agents/zhiyuan_replication_v14.py",
        "tools/sqj_v14_zhiyuan_common.py",
        str(POLICY).replace("\\", "/"),
        str(MANIFEST).replace("\\", "/"),
        *entry_points,
    ]
    unique = list(dict.fromkeys(paths))
    hashes = {relative: sha256_file(root / relative) for relative in unique}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def cost_estimate(policy: Mapping[str, Any], input_tokens: int, output_tokens: int) -> dict[str, Any]:
    # No price was supplied for this institutional endpoint.  Keep a token
    # ledger and explicitly label the estimate as non-billing rather than
    # inventing a monetary amount.
    return {
        "amount": None,
        "currency": "CNY",
        "billing_note": "No public price supplied; institutional quota/billing is authoritative",
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


__all__ = [
    "FORMAL_SCHEDULE",
    "FORMAL_MODELS",
    "MANIFEST",
    "PARENT_MANIFEST",
    "PARENT_SCHEDULE",
    "POLICY",
    "PROVIDER_ID",
    "ZhiyuanReplicationError",
    "cost_estimate",
    "load_frozen_design",
    "provider_schedule",
    "read_json",
    "runtime_bundle_hash",
]
