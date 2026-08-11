"""Fail-closed scoring for complete assistant-protocol defects in SQJ v1.4."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.counterfactual_engine import (
    AgentReply,
    RecoveryCondition,
)
from ambiguous_agents.live_runtime import ProviderBlockStop, sha256_text
from ambiguous_agents.live_runtime_protocol_v14 import (
    ProtocolAwareRetryingModelV14,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    ProviderSpecV14,
    parse_chat_response_v14,
)
from tools.ambiguous_task_family_probe import PublicTemplate


COMPLETE_PROTOCOL_SENTINEL = "__COMPLETE_RESPONSE_PROTOCOL_FAIL_CLOSED__"

PARSER_ERROR_CODES = {
    "At most one tool call per model turn is allowed": "multiple_tool_calls",
    "tool_calls must be a list or null": "tool_calls_not_list",
    "Tool call has no function object": "tool_call_missing_function",
    "Tool-call arguments must be a JSON string": "tool_arguments_not_string",
    "Tool-call arguments are invalid JSON": "tool_arguments_invalid_json",
    "Tool-call arguments must decode to an object": "tool_arguments_not_object",
    "Tool call requires non-empty id and name": "tool_call_missing_id_or_name",
    "content and reasoning_content must be strings or null": "assistant_content_type",
}


@dataclass(frozen=True)
class CompleteAssistantProtocolViolation:
    provider_request_id: str
    returned_model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    violation_code: str
    parser_error: str
    assistant_message: Mapping[str, Any]


def parse_complete_protocol_violation(
    spec: ProviderSpecV14, raw_text: str
) -> CompleteAssistantProtocolViolation:
    """Accept only an exact-model, fully accounted assistant-protocol defect."""

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProviderAdapterError("Complete protocol response is not JSON") from exc
    if not isinstance(payload, dict):
        raise ProviderAdapterError("Complete protocol response root is not an object")
    request_id = payload.get("request_id") or payload.get("id")
    returned_model = payload.get("model")
    if not isinstance(request_id, str) or not request_id:
        raise ProviderAdapterError("Complete protocol response has no request ID")
    if returned_model != spec.requested_model:
        raise ProviderAdapterError("Complete protocol response model mismatch")
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        raise ProviderAdapterError("Complete protocol response has no usage object")
    try:
        input_tokens = int(usage.get("prompt_tokens", 0))
        output_tokens = int(usage.get("completion_tokens", 0))
        total_tokens = int(usage.get("total_tokens", input_tokens + output_tokens))
    except (TypeError, ValueError) as exc:
        raise ProviderAdapterError(
            "Complete protocol response has invalid token accounting"
        ) from exc
    if min(input_tokens, output_tokens, total_tokens) < 0:
        raise ProviderAdapterError("Complete protocol response has negative tokens")
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ProviderAdapterError("Complete protocol response lacks one choice")
    choice = choices[0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise ProviderAdapterError("Complete protocol response lacks one message")

    try:
        parse_chat_response_v14(spec, payload)
    except ProviderAdapterError as exc:
        parser_error = str(exc)
    except (TypeError, ValueError) as exc:
        raise ProviderAdapterError(
            "Complete response failed outside the allowed assistant protocol layer"
        ) from exc
    else:
        raise ProviderAdapterError("Response is valid and is not a protocol violation")
    violation_code = PARSER_ERROR_CODES.get(parser_error)
    if violation_code is None:
        raise ProviderAdapterError(
            f"Uncovered complete-response parser error: {parser_error}"
        )
    return CompleteAssistantProtocolViolation(
        provider_request_id=request_id,
        returned_model=returned_model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        violation_code=violation_code,
        parser_error=parser_error,
        assistant_message=dict(choice["message"]),
    )


def violation_from_attempt(
    row: Mapping[str, Any], spec: ProviderSpecV14
) -> CompleteAssistantProtocolViolation:
    if row.get("status") != "completed" or row.get("parse_status") != "invalid":
        raise ProviderAdapterError("Attempt is not a completed invalid response")
    if row.get("http_status") != 200:
        raise ProviderAdapterError("Invalid response did not have HTTP 200")
    if row.get("error_class") != "response_parse_error":
        raise ProviderAdapterError("Invalid response has a different error class")
    raw_text = row.get("raw_response_text")
    if not isinstance(raw_text, str) or not raw_text:
        raw_path = Path(str(row.get("raw_response_path") or ""))
        if not raw_path.is_file():
            raise ProviderAdapterError("Stored invalid response body is unavailable")
        raw_text = raw_path.read_text(encoding="utf-8")
    expected_hash = row.get("raw_response_sha256")
    if expected_hash and sha256_text(raw_text) != expected_hash:
        raise ProviderAdapterError("Stored invalid response hash mismatch")
    violation = parse_complete_protocol_violation(spec, raw_text)
    if row.get("error_text") != violation.parser_error:
        raise ProviderAdapterError("Stored parser error differs from derived error")
    return violation


def complete_protocol_violation_attempts(
    ledger: InferenceRetryLedgerV14,
    *,
    spec: ProviderSpecV14,
    run_id: str,
) -> list[tuple[dict[str, Any], CompleteAssistantProtocolViolation]]:
    rows = ledger.connection.execute(
        """
        SELECT * FROM attempts
        WHERE run_id=? AND status='completed' AND parse_status='invalid'
        ORDER BY rowid
        """,
        (run_id,),
    ).fetchall()
    return [(dict(row), violation_from_attempt(dict(row), spec)) for row in rows]


class CompleteResponseAwareRetryingModelV14(ProtocolAwareRetryingModelV14):
    """Score exact-envelope assistant protocol defects without resampling."""

    def complete(
        self,
        *,
        template: PublicTemplate,
        condition: RecoveryCondition,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> AgentReply:
        try:
            return super().complete(
                template=template,
                condition=condition,
                messages=messages,
                tools=tools,
            )
        except (ProviderBlockStop, ProviderAdapterError):
            row = self.ledger.connection.execute(
                """
                SELECT * FROM attempts
                WHERE run_id=? AND pair_id=? AND model_turn_index=?
                ORDER BY attempt_number DESC LIMIT 1
                """,
                (self.run_id, self.pair_id, self.model_turn_index),
            ).fetchone()
            if row is None:
                raise
            violation = violation_from_attempt(dict(row), self.spec)
            return AgentReply(
                content=f"{COMPLETE_PROTOCOL_SENTINEL}:{violation.violation_code}",
                tool_call=None,
                raw_record={
                    "protocol_violation": violation.violation_code,
                    "provider_request_id": violation.provider_request_id,
                },
            )


__all__ = [
    "COMPLETE_PROTOCOL_SENTINEL",
    "CompleteAssistantProtocolViolation",
    "CompleteResponseAwareRetryingModelV14",
    "PARSER_ERROR_CODES",
    "complete_protocol_violation_attempts",
    "parse_complete_protocol_violation",
    "violation_from_attempt",
]
