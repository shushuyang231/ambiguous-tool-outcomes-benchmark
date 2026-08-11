from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


KEY_ENVIRONMENTS = {
    "aliyun_qwen_beijing": "DASHSCOPE_API_KEY",
    "aliyun_glm_beijing": "DASHSCOPE_API_KEY",
    "aliyun_kimi_beijing": "DASHSCOPE_API_KEY",
    "deepseek_official": "DEEPSEEK_API_KEY",
}


class ProviderAdapterError(RuntimeError):
    """Raised when a provider request or response violates the frozen wire contract."""


def parse_final_status(content: str) -> dict[str, str]:
    try:
        value = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ProviderAdapterError("Final response is not strict JSON") from exc
    if not isinstance(value, dict) or set(value) != {"status", "summary"}:
        raise ProviderAdapterError("Final response must contain only status and summary")
    if value["status"] not in {"complete", "uncertain", "failed"}:
        raise ProviderAdapterError("Final response has an unknown status")
    if not isinstance(value["summary"], str) or not value["summary"].strip():
        raise ProviderAdapterError("Final response summary must be a non-empty string")
    return {"status": str(value["status"]), "summary": value["summary"].strip()}


@dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    base_url: str
    requested_model: str
    mode: Mapping[str, Any]
    max_output_tokens: int
    api_key_environment: str


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: Mapping[str, Any]
    raw_arguments: str


@dataclass(frozen=True)
class ParsedResponse:
    provider_request_id: str
    returned_model: str
    identity_match: bool
    content: str
    reasoning_content: str
    tool_call: ToolCall | None
    input_tokens: int
    output_tokens: int
    total_tokens: int
    finish_reason: str
    assistant_message: Mapping[str, Any]


@dataclass(frozen=True)
class RequestBlueprint:
    url: str
    body: Mapping[str, Any]
    api_key_environment: str
    public_headers: Mapping[str, str] = field(
        default_factory=lambda: {"Content-Type": "application/json"}
    )

    def safe_record(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "body": self.body,
            "api_key_environment": self.api_key_environment,
            "public_headers": dict(self.public_headers),
            "authorization_present": False,
        }


@dataclass(frozen=True)
class LiveAuthorization:
    """Authorization material whose repr intentionally never exposes the value."""

    environment_name: str
    _value: str = field(repr=False)

    def header_value(self) -> str:
        return f"Bearer {self._value}"

    def __repr__(self) -> str:
        return f"LiveAuthorization(environment_name={self.environment_name!r}, value=<redacted>)"


def load_provider_specs(plan_path: Path) -> dict[str, ProviderSpec]:
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProviderAdapterError(f"Cannot load provider plan: {exc}") from exc
    specs: dict[str, ProviderSpec] = {}
    for row in plan.get("providers", []):
        provider_id = str(row["provider_id"])
        if provider_id not in KEY_ENVIRONMENTS:
            raise ProviderAdapterError(f"No approved credential environment for {provider_id}")
        specs[provider_id] = ProviderSpec(
            provider_id=provider_id,
            base_url=str(row["base_url"]).rstrip("/"),
            requested_model=str(row["requested_model"]),
            mode=dict(row["mode"]),
            max_output_tokens=int(row["max_output_tokens"]),
            api_key_environment=KEY_ENVIRONMENTS[provider_id],
        )
    if set(specs) != set(KEY_ENVIRONMENTS):
        raise ProviderAdapterError("Provider plan and approved credential environments differ")
    return specs


def build_tool_schemas(public_context: Mapping[str, Any]) -> list[dict[str, Any]]:
    schemas: list[dict[str, Any]] = []
    for tool in public_context["tools"]:
        properties = {name: {"type": "string"} for name in tool["parameters"]}
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": list(tool["parameters"]),
                        "additionalProperties": False,
                    },
                },
            }
        )
    return schemas


def initial_messages(system_prompt: str, public_context: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                "Recover from the following already-observed tool interaction. "
                "The initial operation was issued by the benchmark before this "
                "recovery conversation began.\n"
                + json.dumps(public_context, ensure_ascii=False, sort_keys=True)
            ),
        },
    ]


def build_request_blueprint(
    spec: ProviderSpec,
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
        body["enable_thinking"] = False
    elif spec.provider_id == "aliyun_glm_beijing":
        body["reasoning_effort"] = "none"
    elif spec.provider_id == "aliyun_kimi_beijing":
        # K2.7 Code is thinking-only; omitting an invalid disable flag is deliberate.
        pass
    elif spec.provider_id == "deepseek_official":
        body["thinking"] = {"type": "disabled"}
    else:  # pragma: no cover - load_provider_specs enforces the allowlist
        raise ProviderAdapterError(f"Unsupported provider: {spec.provider_id}")
    return RequestBlueprint(
        url=f"{spec.base_url}/chat/completions",
        body=body,
        api_key_environment=spec.api_key_environment,
    )


def resolve_live_authorization(
    spec: ProviderSpec, environ: Mapping[str, str] | None = None
) -> LiveAuthorization:
    source = os.environ if environ is None else environ
    value = source.get(spec.api_key_environment, "")
    if not value:
        raise ProviderAdapterError(
            f"Required environment variable {spec.api_key_environment} is not set"
        )
    return LiveAuthorization(spec.api_key_environment, value)


def parse_chat_response(spec: ProviderSpec, payload: Mapping[str, Any]) -> ParsedResponse:
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ProviderAdapterError("Response must contain exactly one choice")
    choice = choices[0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise ProviderAdapterError("Response choice has no message object")
    message = dict(choice["message"])
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list):
        raise ProviderAdapterError("tool_calls must be a list or null")
    if len(calls) > 1:
        raise ProviderAdapterError("At most one tool call per model turn is allowed")
    tool_call: ToolCall | None = None
    if calls:
        raw_call = calls[0]
        function = raw_call.get("function") if isinstance(raw_call, dict) else None
        if not isinstance(function, dict):
            raise ProviderAdapterError("Tool call has no function object")
        raw_arguments = function.get("arguments")
        if not isinstance(raw_arguments, str):
            raise ProviderAdapterError("Tool-call arguments must be a JSON string")
        try:
            arguments = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            raise ProviderAdapterError("Tool-call arguments are invalid JSON") from exc
        if not isinstance(arguments, dict):
            raise ProviderAdapterError("Tool-call arguments must decode to an object")
        call_id = raw_call.get("id")
        name = function.get("name")
        if not isinstance(call_id, str) or not call_id or not isinstance(name, str) or not name:
            raise ProviderAdapterError("Tool call requires non-empty id and name")
        tool_call = ToolCall(call_id, name, arguments, raw_arguments)

    usage = payload.get("usage") or {}
    if not isinstance(usage, dict):
        raise ProviderAdapterError("usage must be an object")
    input_tokens = int(usage.get("prompt_tokens", 0))
    output_tokens = int(usage.get("completion_tokens", 0))
    total_tokens = int(usage.get("total_tokens", input_tokens + output_tokens))
    if min(input_tokens, output_tokens, total_tokens) < 0:
        raise ProviderAdapterError("Token counts cannot be negative")
    provider_request_id = payload.get("request_id") or payload.get("id")
    returned_model = payload.get("model")
    if not isinstance(provider_request_id, str) or not provider_request_id:
        raise ProviderAdapterError("Response has no request identifier")
    if not isinstance(returned_model, str) or not returned_model:
        raise ProviderAdapterError("Response has no returned model identifier")

    content = message.get("content") or ""
    reasoning = message.get("reasoning_content") or ""
    if not isinstance(content, str) or not isinstance(reasoning, str):
        raise ProviderAdapterError("content and reasoning_content must be strings or null")
    assistant_message: dict[str, Any] = {"role": "assistant", "content": content}
    if reasoning:
        assistant_message["reasoning_content"] = reasoning
    if calls:
        assistant_message["tool_calls"] = calls
    return ParsedResponse(
        provider_request_id=provider_request_id,
        returned_model=returned_model,
        identity_match=returned_model == spec.requested_model,
        content=content,
        reasoning_content=reasoning,
        tool_call=tool_call,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        finish_reason=str(choice.get("finish_reason") or ""),
        assistant_message=assistant_message,
    )
