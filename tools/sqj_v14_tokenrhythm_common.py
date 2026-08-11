"""Shared frozen helpers for the Token Rhythm MiniMax exploratory block."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from ambiguous_agents.live_runtime import sha256_text
from ambiguous_agents.tokenrhythm_replication_v14 import (
    PROVIDER_ID,
    build_tokenrhythm_spec,
    derive_tokenrhythm_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


POLICY = Path("configs/tokenrhythm_minimax_replication_policy_v1_4.json")
COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_tokenrhythm_minimax_replication.json"
)
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
PARENT_SCHEDULE = Path("protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl")
DISCOVERY_POLICY = Path("configs/tokenrhythm_model_discovery_policy_v1_4.json")
DISCOVERY_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_tokenrhythm_discovery.json"
)
INVENTORY = Path("runs/sqj_v14/tokenrhythm_discovery/model_inventory.json")


class TokenRhythmReplicationError(RuntimeError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TokenRhythmReplicationError(f"Expected JSON object: {path}")
    return value


def load_frozen_design(
    root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    freeze = audit_freeze(root, root / MANIFEST)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise TokenRhythmReplicationError("Frozen v1.4 parent audit failed")
    policy = read_json(root / POLICY)
    checks = {
        "parent_manifest": sha256_file(root / MANIFEST)
        == policy["parent_manifest_sha256"],
        "parent_schedule": sha256_file(root / PARENT_SCHEDULE)
        == policy["parent_formal_schedule_sha256"],
        "discovery_policy": sha256_file(root / DISCOVERY_POLICY)
        == policy["discovery_policy_sha256"],
        "discovery_commitment": sha256_file(root / DISCOVERY_COMMITMENT)
        == policy["discovery_commitment_sha256"],
        "inventory": (root / INVENTORY).is_file()
        and sha256_file(root / INVENTORY) == policy["authenticated_inventory_sha256"],
    }
    if not all(checks.values()):
        raise TokenRhythmReplicationError(f"Frozen parent/input hash mismatch: {checks}")
    inventory = read_json(root / INVENTORY)
    listed = {str(row.get("id")) for row in inventory.get("models", [])}
    if (
        inventory.get("provisionally_selected_model") != "minimax-m2.7"
        or "minimax-m2.7" not in listed
        or inventory.get("model_inference_requests") != 0
        or inventory.get("api_key_persisted") is not False
    ):
        raise TokenRhythmReplicationError("Retained account inventory gate failed")
    schedule = derive_tokenrhythm_schedule(load_parent_schedule(root / PARENT_SCHEDULE))
    if derived_schedule_sha256(schedule) != policy["derived_schedule_sha256"]:
        raise TokenRhythmReplicationError("Derived Token Rhythm schedule hash mismatch")
    if len(schedule) != int(policy["formal_pairs"]):
        raise TokenRhythmReplicationError("Formal pair count changed")
    return policy, schedule, build_tokenrhythm_spec(policy)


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
        "src/ambiguous_agents/live_runtime_tokenrhythm_v14.py",
        "src/ambiguous_agents/provider_adapters.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "src/ambiguous_agents/tokenrhythm_replication_v14.py",
        "tools/sqj_v14_tokenrhythm_common.py",
        str(POLICY).replace("\\", "/"),
        str(COMMITMENT).replace("\\", "/"),
        *entry_points,
    ]
    unique = list(dict.fromkeys(paths))
    hashes = {relative: sha256_file(root / relative) for relative in unique}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def retry_statistics(attempts: list[dict[str, Any]]) -> dict[str, int]:
    by_logical: dict[str, list[dict[str, Any]]] = {}
    for row in attempts:
        by_logical.setdefault(str(row["logical_request_key"]), []).append(row)
    first_failures = 0
    salvaged = 0
    exhausted = 0
    for rows in by_logical.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        if ordered and ordered[0]["status"] != "completed":
            first_failures += 1
        if len(ordered) > 1 and ordered[-1]["status"] == "completed":
            salvaged += 1
        if ordered and ordered[-1]["status"] in {"ambiguous", "failed"} and not bool(
            ordered[-1]["retryable"]
        ):
            exhausted += 1
    return {
        "logical_requests": len(by_logical),
        "first_attempt_failures": first_failures,
        "retry_salvaged_logical_requests": salvaged,
        "exhausted_logical_requests": exhausted,
    }


def cost_estimate(
    policy: Mapping[str, Any], input_tokens: int, output_tokens: int
) -> dict[str, Any]:
    budget = policy["budget"]
    amount = (
        input_tokens * float(budget["list_price_cny_per_million_input"])
        + output_tokens * float(budget["list_price_cny_per_million_output"])
    ) / 1_000_000
    return {
        "amount": round(amount, 6),
        "currency": "CNY",
        "billing_note": "list-price estimate; Token Rhythm billing is authoritative",
    }


def provider_schedule(
    schedule: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    rows = [dict(row) for row in schedule if row["provider_id"] == PROVIDER_ID]
    rows.sort(key=lambda row: int(row["endpoint_order"]))
    if len(rows) != 36:
        raise TokenRhythmReplicationError("Expected exactly 36 gateway rows")
    return rows


__all__ = [
    "COMMITMENT",
    "DISCOVERY_COMMITMENT",
    "DISCOVERY_POLICY",
    "INVENTORY",
    "MANIFEST",
    "PARENT_SCHEDULE",
    "POLICY",
    "PROVIDER_ID",
    "TokenRhythmReplicationError",
    "cost_estimate",
    "load_frozen_design",
    "provider_schedule",
    "read_json",
    "retry_statistics",
    "runtime_bundle_hash",
]
