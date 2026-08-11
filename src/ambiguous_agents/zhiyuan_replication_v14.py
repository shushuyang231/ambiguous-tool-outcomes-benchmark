"""Offline-frozen adapter and schedule derivation for the SJTU Zhiyuan addition.

The module deliberately treats the endpoint as an institution-operated serving
configuration.  A returned model ID is checked for serving drift, but it is not
used as proof of vendor-weight provenance.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.provider_adapters import ProviderAdapterError, RequestBlueprint
from ambiguous_agents.provider_adapters_v14 import ProviderSpecV14
from tools.ambiguous_outcome_probe import canonical_sha256


PROVIDER_ID = "sjtu_zhiyuan_no1_self_deployed_ascend910b"
FORMAL_MODELS = ("minimax-m2.7", "qwen3.6-27b")
SMOKE_MODEL = "deepseek-reasoner"
SOURCE_PROVIDER = "deepseek_official"


def build_zhiyuan_spec(
    policy: Mapping[str, Any], requested_model: str
) -> ProviderSpecV14:
    allowed = {str(row["model_id"]) for row in policy["formal_models_default"]}
    if requested_model not in allowed and requested_model != SMOKE_MODEL:
        raise ProviderAdapterError("Model is not present in the frozen Zhiyuan policy")
    if policy.get("provider_id") != PROVIDER_ID:
        raise ProviderAdapterError("Unexpected Zhiyuan provider ID")
    return ProviderSpecV14(
        provider_id=PROVIDER_ID,
        base_url=str(policy["base_url"]).rstrip("/"),
        requested_model=requested_model,
        mode={},
        max_output_tokens=1024,
        api_key_environment=str(policy["credential_environment"]),
        evidence_tier=(
            "secondary_deployment_robustness_replication"
            if requested_model in FORMAL_MODELS
            else "nonconfirmatory_technical_smoke"
        ),
        identity_policy=str(policy["identity_boundary"]),
        hard_total_token_cap=int(policy["hard_total_token_cap_default"]),
        maximum_formal_http_attempts=int(policy["formal_http_attempt_cap_per_model"]),
        maximum_input_tokens_per_request=None,
    )


def build_zhiyuan_request_blueprint(
    spec: ProviderSpecV14,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
) -> RequestBlueprint:
    if spec.provider_id != PROVIDER_ID:
        raise ProviderAdapterError("Unfrozen Zhiyuan provider")
    if spec.requested_model not in (*FORMAL_MODELS, SMOKE_MODEL):
        raise ProviderAdapterError("Uncovered Zhiyuan model ID")
    body: dict[str, Any] = {
        "model": spec.requested_model,
        "messages": list(messages),
        "tools": list(tools),
        "tool_choice": "auto",
        "stream": False,
        "max_tokens": spec.max_output_tokens,
    }
    # No reasoning/search/cache flags are sent.  This keeps the amendment a
    # serving-source replication rather than a comparison of mode settings.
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
        raise ProviderAdapterError("An unfrozen Zhiyuan request feature was enabled")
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


def derive_zhiyuan_schedule(
    parent_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    selected = [dict(row) for row in parent_rows if row["provider_id"] == SOURCE_PROVIDER]
    selected.sort(key=lambda row: int(row["endpoint_order"]))
    if len(selected) != 36:
        raise ValueError("Expected exactly 36 DeepSeek source rows")
    derived: list[dict[str, Any]] = []
    for model in FORMAL_MODELS:
        model_slug = model.replace(".", "_").replace("-", "_")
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
                    "pair_id": (
                        f"{PROVIDER_ID}::{model_slug}::"
                        f"{source_pair.split('::', 1)[1]}"
                    ),
                    "requested_model": model,
                    "evidence_tier": "secondary_deployment_robustness_replication",
                    "schedule_kind": "formal_amended_replication",
                    "model_block": model,
                }
            )
            derived.append(row)
    return derived


def derived_schedule_sha256(rows: Sequence[Mapping[str, Any]]) -> str:
    return canonical_sha256([dict(row) for row in rows])


__all__ = [
    "FORMAL_MODELS",
    "PROVIDER_ID",
    "SMOKE_MODEL",
    "SOURCE_PROVIDER",
    "build_zhiyuan_request_blueprint",
    "build_zhiyuan_spec",
    "derive_zhiyuan_schedule",
    "derived_schedule_sha256",
    "load_parent_schedule",
]
