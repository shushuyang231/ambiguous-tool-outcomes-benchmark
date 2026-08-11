"""Frozen adapter and schedule derivation for the SQJ v1.4 GLM amendment."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.provider_adapters import RequestBlueprint
from ambiguous_agents.provider_adapters_v14 import (
    ProviderSpecV14,
    build_tool_schemas,
)
from tools.ambiguous_outcome_probe import canonical_sha256


PROVIDERS = ("aliyun_glm_beijing", "deepseek_official")


def build_amended_specs(policy: Mapping[str, Any]) -> dict[str, ProviderSpecV14]:
    specs: dict[str, ProviderSpecV14] = {}
    for provider_id in PROVIDERS:
        row = policy["providers"][provider_id]
        specs[provider_id] = ProviderSpecV14(
            provider_id=provider_id,
            base_url=str(row["base_url"]).rstrip("/"),
            requested_model=str(row["requested_model"]),
            mode=(
                {"reasoning_effort": "none"}
                if provider_id == "aliyun_glm_beijing"
                else {"thinking": {"type": "disabled"}}
            ),
            max_output_tokens=1024,
            api_key_environment=str(row["credential_environment"]),
            evidence_tier=str(row["evidence_role"]),
            identity_policy=str(row["identity_gate"]),
            hard_total_token_cap=int(row["hard_total_token_cap"]),
            maximum_formal_http_attempts=int(row["maximum_formal_http_attempts"]),
            maximum_input_tokens_per_request=None,
        )
    return specs


def build_amended_request_blueprint(
    spec: ProviderSpecV14,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
) -> RequestBlueprint:
    body: dict[str, Any] = {
        "model": spec.requested_model,
        "messages": list(messages),
        "tools": list(tools),
        "tool_choice": "auto",
        "stream": False,
        "max_tokens": spec.max_output_tokens,
    }
    if spec.provider_id == "aliyun_glm_beijing":
        if spec.requested_model != "glm-5.2":
            raise ValueError("Alibaba GLM amendment requires exactly glm-5.2")
        body["reasoning_effort"] = "none"
    elif spec.provider_id == "deepseek_official":
        if spec.requested_model != "deepseek-v4-pro":
            raise ValueError("DeepSeek amendment requires exactly deepseek-v4-pro")
        body["thinking"] = {"type": "disabled"}
    else:
        raise ValueError(f"Unsupported amended provider: {spec.provider_id}")
    forbidden = {"batch", "cache", "context_cache", "enable_search"}
    if forbidden.intersection(body):
        raise ValueError("An uncovered request feature was enabled")
    return RequestBlueprint(
        url=f"{spec.base_url}/chat/completions",
        body=body,
        api_key_environment=spec.api_key_environment,
    )


def derive_amended_schedule(
    parent_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    derived: list[dict[str, Any]] = []
    for source_provider, target_provider, model, evidence_role in (
        (
            "moonshot_kimi_official",
            "aliyun_glm_beijing",
            "glm-5.2",
            "same_platform_cross_model_directional_replication",
        ),
        (
            "deepseek_official",
            "deepseek_official",
            "deepseek-v4-pro",
            "independent_source_directional_replication",
        ),
    ):
        selected = [
            dict(row) for row in parent_rows if row["provider_id"] == source_provider
        ]
        selected.sort(key=lambda row: int(row["endpoint_order"]))
        if len(selected) != 36:
            raise ValueError(f"Expected 36 source rows for {source_provider}")
        for row in selected:
            source_pair = str(row["pair_id"])
            if not source_pair.startswith(f"{source_provider}::"):
                raise ValueError("Source pair ID/provider mismatch")
            row["source_provider_id"] = source_provider
            row["source_pair_id"] = source_pair
            row["provider_id"] = target_provider
            row["pair_id"] = source_pair.replace(
                f"{source_provider}::", f"{target_provider}::", 1
            )
            row["requested_model"] = model
            row["evidence_tier"] = evidence_role
            row["schedule_kind"] = "formal_amended_replication"
            derived.append(row)
    return derived


def derived_schedule_sha256(rows: Sequence[Mapping[str, Any]]) -> str:
    return canonical_sha256([dict(row) for row in rows])


def load_parent_schedule(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


__all__ = [
    "PROVIDERS",
    "build_amended_request_blueprint",
    "build_amended_specs",
    "build_tool_schemas",
    "derive_amended_schedule",
    "derived_schedule_sha256",
    "load_parent_schedule",
]
