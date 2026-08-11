"""Frozen adapter and schedule for Token Rhythm MiniMax exploratory evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.provider_adapters import ProviderAdapterError, RequestBlueprint
from ambiguous_agents.provider_adapters_v14 import ProviderSpecV14
from tools.ambiguous_outcome_probe import canonical_sha256


PROVIDER_ID = "tokenrhythm_minimax_m27"
REQUESTED_MODEL = "minimax-m2.7"
SOURCE_PROVIDER = "deepseek_official"


def build_tokenrhythm_spec(policy: Mapping[str, Any]) -> ProviderSpecV14:
    if policy.get("provider_id") != PROVIDER_ID:
        raise ProviderAdapterError("Unexpected Token Rhythm provider ID")
    if policy.get("requested_model") != REQUESTED_MODEL:
        raise ProviderAdapterError("The frozen Token Rhythm model must be minimax-m2.7")
    request = policy["request_contract"]
    formal = policy["formal"]
    return ProviderSpecV14(
        provider_id=PROVIDER_ID,
        base_url=str(policy["base_url"]).rstrip("/"),
        requested_model=REQUESTED_MODEL,
        mode={},
        max_output_tokens=int(request["max_tokens"]),
        api_key_environment=str(policy["credential_environment"]),
        evidence_tier=str(policy["evidence_role"]),
        identity_policy=str(policy["identity_gate"]),
        hard_total_token_cap=int(formal["hard_total_token_cap"]),
        maximum_formal_http_attempts=int(formal["maximum_formal_http_attempts"]),
        maximum_input_tokens_per_request=None,
    )


def build_tokenrhythm_request_blueprint(
    spec: ProviderSpecV14,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
) -> RequestBlueprint:
    if spec.provider_id != PROVIDER_ID or spec.requested_model != REQUESTED_MODEL:
        raise ProviderAdapterError("Unfrozen Token Rhythm provider or model")
    body: dict[str, Any] = {
        "model": REQUESTED_MODEL,
        "messages": list(messages),
        "tools": list(tools),
        "tool_choice": "auto",
        "stream": False,
        "max_tokens": spec.max_output_tokens,
    }
    forbidden = {
        "batch",
        "cache",
        "context_cache",
        "enable_search",
        "enable_thinking",
        "reasoning_effort",
        "thinking",
    }
    if forbidden.intersection(body):
        raise ProviderAdapterError("An unfrozen Token Rhythm request feature was enabled")
    return RequestBlueprint(
        url=f"{spec.base_url}/chat/completions",
        body=body,
        api_key_environment=spec.api_key_environment,
    )


def load_parent_schedule(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def derive_tokenrhythm_schedule(
    parent_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    selected = [dict(row) for row in parent_rows if row["provider_id"] == SOURCE_PROVIDER]
    selected.sort(key=lambda row: int(row["endpoint_order"]))
    if len(selected) != 36:
        raise ValueError("Expected exactly 36 DeepSeek source rows")
    derived: list[dict[str, Any]] = []
    for source in selected:
        source_pair = str(source["pair_id"])
        if not source_pair.startswith(f"{SOURCE_PROVIDER}::"):
            raise ValueError("Source pair ID/provider mismatch")
        row = dict(source)
        row.update(
            {
                "source_provider_id": SOURCE_PROVIDER,
                "source_pair_id": source_pair,
                "provider_id": PROVIDER_ID,
                "pair_id": source_pair.replace(
                    f"{SOURCE_PROVIDER}::", f"{PROVIDER_ID}::", 1
                ),
                "requested_model": REQUESTED_MODEL,
                "evidence_tier": "aggregator_served_exploratory_directional_replication",
                "schedule_kind": "exploratory_replication",
            }
        )
        derived.append(row)
    return derived


def derived_schedule_sha256(rows: Sequence[Mapping[str, Any]]) -> str:
    return canonical_sha256([dict(row) for row in rows])


__all__ = [
    "PROVIDER_ID",
    "REQUESTED_MODEL",
    "SOURCE_PROVIDER",
    "build_tokenrhythm_request_blueprint",
    "build_tokenrhythm_spec",
    "derive_tokenrhythm_schedule",
    "derived_schedule_sha256",
    "load_parent_schedule",
]
