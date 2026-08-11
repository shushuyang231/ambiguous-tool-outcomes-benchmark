"""Provider wire contracts for the SQJ v1.4 protocol.

This module is deliberately separate from the frozen v1.3 adapter.  It contains
no network code and never reads a credential unless ``resolve_live_authorization``
is called explicitly by an authorized live entry point.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.provider_adapters import (
    LiveAuthorization,
    ParsedResponse,
    ProviderAdapterError,
    RequestBlueprint,
    build_tool_schemas,
    parse_chat_response as _parse_chat_response,
    resolve_live_authorization as _resolve_live_authorization,
)


KEY_ENVIRONMENTS = {
    "aliyun_qwen_beijing": "DASHSCOPE_API_KEY",
    "moonshot_kimi_official": "MOONSHOT_API_KEY",
    "deepseek_official": "DEEPSEEK_API_KEY",
    "prism_alias_gpt_5_5": "PRISM_API_KEY",
    "prism_alias_sonnet_5": "PRISM_API_KEY",
}


@dataclass(frozen=True)
class ProviderSpecV14:
    provider_id: str
    base_url: str
    requested_model: str
    mode: Mapping[str, Any]
    max_output_tokens: int
    api_key_environment: str
    evidence_tier: str
    identity_policy: str
    hard_total_token_cap: int
    maximum_formal_http_attempts: int
    maximum_input_tokens_per_request: int | None = None


def load_provider_specs_v14(plan_path: Path) -> dict[str, ProviderSpecV14]:
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderAdapterError(f"Cannot load v1.4 provider plan: {exc}") from exc
    if plan.get("protocol_id") != "ambiguous-se-outcomes-v1.4":
        raise ProviderAdapterError("Unexpected v1.4 protocol identifier")
    specs: dict[str, ProviderSpecV14] = {}
    for row in plan.get("providers", []):
        provider_id = str(row.get("provider_id", ""))
        if provider_id not in KEY_ENVIRONMENTS:
            raise ProviderAdapterError(
                f"No approved v1.4 credential environment for {provider_id}"
            )
        if str(row.get("credential_environment")) != KEY_ENVIRONMENTS[provider_id]:
            raise ProviderAdapterError(f"Credential environment mismatch for {provider_id}")
        requirements = row.get("resource_plan_requirements") or {}
        specs[provider_id] = ProviderSpecV14(
            provider_id=provider_id,
            base_url=str(row["base_url"]).rstrip("/"),
            requested_model=str(row["requested_model"]),
            mode=dict(row.get("mode") or {}),
            max_output_tokens=int(row["max_output_tokens"]),
            api_key_environment=KEY_ENVIRONMENTS[provider_id],
            evidence_tier=str(row["evidence_tier"]),
            identity_policy=str(row["identity_policy"]),
            hard_total_token_cap=int(row["hard_total_token_cap"]),
            maximum_formal_http_attempts=int(row["maximum_formal_http_attempts"]),
            maximum_input_tokens_per_request=(
                int(requirements["maximum_input_tokens_per_request"])
                if "maximum_input_tokens_per_request" in requirements
                else None
            ),
        )
    if set(specs) != set(KEY_ENVIRONMENTS):
        raise ProviderAdapterError("v1.4 provider plan and allowlist differ")
    qwen = specs["aliyun_qwen_beijing"]
    if qwen.requested_model != "qwen-plus":
        raise ProviderAdapterError("The resource-plan main model must be exactly qwen-plus")
    if qwen.mode != {"enable_thinking": False}:
        raise ProviderAdapterError("qwen-plus must use non-thinking mode")
    return specs


def build_request_blueprint_v14(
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
    if spec.provider_id == "aliyun_qwen_beijing":
        if spec.requested_model != "qwen-plus":
            raise ProviderAdapterError("Uncovered Alibaba model ID is prohibited")
        body["enable_thinking"] = False
    elif spec.provider_id in {"moonshot_kimi_official", "deepseek_official"}:
        body["thinking"] = {"type": "disabled"}
    elif spec.provider_id not in {
        "prism_alias_gpt_5_5",
        "prism_alias_sonnet_5",
    }:
        raise ProviderAdapterError(f"Unsupported v1.4 provider: {spec.provider_id}")
    forbidden = {"batch", "cache", "context_cache", "enable_search"}
    if forbidden.intersection(body):
        raise ProviderAdapterError("An uncovered request feature was enabled")
    return RequestBlueprint(
        url=f"{spec.base_url}/chat/completions",
        body=body,
        api_key_environment=spec.api_key_environment,
    )


def resolve_live_authorization_v14(
    spec: ProviderSpecV14, environ: Mapping[str, str] | None = None
) -> LiveAuthorization:
    return _resolve_live_authorization(spec, environ)  # type: ignore[arg-type]


def parse_chat_response_v14(
    spec: ProviderSpecV14, payload: Mapping[str, Any]
) -> ParsedResponse:
    # Exact returned-ID matching is a serving-drift stop, not a provenance claim.
    return _parse_chat_response(spec, payload)  # type: ignore[arg-type]


__all__ = [
    "LiveAuthorization",
    "ProviderAdapterError",
    "ProviderSpecV14",
    "build_request_blueprint_v14",
    "build_tool_schemas",
    "load_provider_specs_v14",
    "parse_chat_response_v14",
    "resolve_live_authorization_v14",
]
