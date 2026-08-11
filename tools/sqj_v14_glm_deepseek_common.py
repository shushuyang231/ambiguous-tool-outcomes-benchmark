"""Shared frozen helpers for the SQJ v1.4 GLM/DeepSeek amendment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from ambiguous_agents.glm_deepseek_replication_v14 import (
    PROVIDERS,
    build_amended_specs,
    derive_amended_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from ambiguous_agents.live_runtime import sha256_text
from tools.audit_sqj_v14_freeze import audit as audit_freeze
from tools.protocol_freeze_audit import sha256_file


POLICY = Path("configs/glm_deepseek_replication_policy_v1_4.json")
COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_glm_deepseek_replication.json"
)
MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
PARENT_SCHEDULE = Path(
    "protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl"
)
SUPERSEDED_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_official_replication.json"
)


class GLMDeepSeekReplicationError(RuntimeError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise GLMDeepSeekReplicationError(f"Expected JSON object: {path}")
    return value


def load_frozen_design(
    root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    if not audit_freeze(root, root / MANIFEST)["candidate_decision"].startswith(
        "FROZEN"
    ):
        raise GLMDeepSeekReplicationError("Frozen v1.4 parent audit failed")
    policy = read_json(root / POLICY)
    if sha256_file(root / MANIFEST) != policy["parent_manifest_sha256"]:
        raise GLMDeepSeekReplicationError("Parent manifest hash mismatch")
    if sha256_file(root / PARENT_SCHEDULE) != policy["parent_formal_schedule_sha256"]:
        raise GLMDeepSeekReplicationError("Parent schedule hash mismatch")
    if sha256_file(root / SUPERSEDED_COMMITMENT) != policy["superseded_commitment_sha256"]:
        raise GLMDeepSeekReplicationError("Superseded v7 commitment hash mismatch")
    schedule = derive_amended_schedule(load_parent_schedule(root / PARENT_SCHEDULE))
    if derived_schedule_sha256(schedule) != policy["derived_schedule_sha256"]:
        raise GLMDeepSeekReplicationError("Derived v8 schedule hash mismatch")
    if policy["provider_order"] != list(PROVIDERS):
        raise GLMDeepSeekReplicationError("Amended provider order changed")
    if policy["kimi_authorized"] is not False or policy["prism_authorized"] is not False:
        raise GLMDeepSeekReplicationError("Retired providers became authorized")
    if policy["formal"]["providers_are_pooled"] is not False:
        raise GLMDeepSeekReplicationError("Provider pooling is prohibited")
    specs = build_amended_specs(policy)
    return policy, schedule, specs


def provider_schedule(
    schedule: Iterable[Mapping[str, Any]], provider_id: str
) -> list[dict[str, Any]]:
    rows = [dict(row) for row in schedule if row["provider_id"] == provider_id]
    rows.sort(key=lambda row: int(row["endpoint_order"]))
    if len(rows) != 36:
        raise GLMDeepSeekReplicationError(
            f"Expected exactly 36 amended rows for {provider_id}"
        )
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
        "src/ambiguous_agents/live_runtime_glm_amendment_v14.py",
        "src/ambiguous_agents/provider_adapters.py",
        "src/ambiguous_agents/provider_adapters_v14.py",
        "src/ambiguous_agents/provider_identity_v14.py",
        "src/ambiguous_agents/glm_deepseek_replication_v14.py",
        "tools/sqj_v14_glm_deepseek_common.py",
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
    provider_id: str,
    provider_policy: Mapping[str, Any],
    input_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    if provider_id == "aliyun_glm_beijing":
        amount = (
            input_tokens
            * float(provider_policy["conservative_price_cny_per_million_input"])
            + output_tokens
            * float(provider_policy["price_cny_per_million_output"])
        ) / 1_000_000
        currency = "CNY"
    else:
        amount = (
            input_tokens
            * float(provider_policy["conservative_price_usd_per_million_input"])
            + output_tokens
            * float(provider_policy["price_usd_per_million_output"])
        ) / 1_000_000
        currency = "USD"
    return {
        "amount": round(amount, 6),
        "currency": currency,
        "billing_note": "list-price estimate; provider quota and billing records are authoritative",
    }


__all__ = [
    "COMMITMENT",
    "GLMDeepSeekReplicationError",
    "MANIFEST",
    "PARENT_SCHEDULE",
    "POLICY",
    "PROVIDERS",
    "SUPERSEDED_COMMITMENT",
    "cost_estimate",
    "load_frozen_design",
    "provider_schedule",
    "read_json",
    "retry_statistics",
    "runtime_bundle_hash",
]
