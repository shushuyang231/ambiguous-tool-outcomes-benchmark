"""Protocol-aware continuation helpers for the frozen SQJ v1.4 Qwen run.

This module does not change provider requests.  It recognizes the narrow case
where a successful response contains more than one individually well-formed
tool call.  The benchmark's executor is deliberately single-action and fails
closed, so no call in that bundle is executed and the response is retained as
a model protocol violation rather than mislabeled as a provider block.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.counterfactual_engine import (
    AgentReply,
    RecoveryCondition,
    run_counterfactual_pair,
)
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    ProviderBlockStop,
    RequestCapError,
    sha256_text,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import (
    InferenceRetryLedgerV14,
    RetryingBudgetedLiveRecoveryModelV14,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError, ProviderSpec
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.ambiguous_task_family_probe import PublicTemplate
from tools.ambiguous_task_family_probe import (
    HiddenWorld,
    TaskFamilySimulator,
    build_public_episode_context,
)


MULTI_TOOL_ERROR = "At most one tool call per model turn is allowed"
PROTOCOL_SENTINEL = "__AMBIGUOUS_AGENTS_MULTIPLE_TOOL_CALLS_FAIL_CLOSED__"


@dataclass(frozen=True)
class MultipleToolViolation:
    provider_request_id: str
    returned_model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    tool_call_count: int
    assistant_message: Mapping[str, Any]


def parse_multiple_tool_violation(
    spec: ProviderSpec, raw_text: str
) -> MultipleToolViolation:
    """Validate a complete multi-tool model response without executing it."""

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProviderAdapterError("Protocol-violation payload is not JSON") from exc
    if not isinstance(payload, dict):
        raise ProviderAdapterError("Protocol-violation payload root is not an object")
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ProviderAdapterError("Protocol-violation payload must have one choice")
    choice = choices[0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise ProviderAdapterError("Protocol-violation payload has no message")
    message = dict(choice["message"])
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or len(calls) <= 1:
        raise ProviderAdapterError("Payload is not a multiple-tool-call violation")
    for call in calls:
        if not isinstance(call, dict) or call.get("type") != "function":
            raise ProviderAdapterError("Multiple-tool entry is not a function call")
        if not isinstance(call.get("id"), str) or not call["id"]:
            raise ProviderAdapterError("Multiple-tool entry has no call ID")
        function = call.get("function")
        if not isinstance(function, dict):
            raise ProviderAdapterError("Multiple-tool entry has no function object")
        if not isinstance(function.get("name"), str) or not function["name"]:
            raise ProviderAdapterError("Multiple-tool entry has no function name")
        arguments = function.get("arguments")
        if not isinstance(arguments, str):
            raise ProviderAdapterError("Multiple-tool arguments are not a JSON string")
        try:
            decoded = json.loads(arguments)
        except json.JSONDecodeError as exc:
            raise ProviderAdapterError("Multiple-tool arguments are invalid JSON") from exc
        if not isinstance(decoded, dict):
            raise ProviderAdapterError("Multiple-tool arguments are not an object")

    request_id = payload.get("request_id") or payload.get("id")
    returned_model = payload.get("model")
    if not isinstance(request_id, str) or not request_id:
        raise ProviderAdapterError("Protocol-violation response has no request ID")
    if returned_model != spec.requested_model:
        raise ProviderAdapterError("Protocol-violation model identity mismatch")
    usage = payload.get("usage") or {}
    if not isinstance(usage, dict):
        raise ProviderAdapterError("Protocol-violation usage is not an object")
    try:
        input_tokens = int(usage.get("prompt_tokens", 0))
        output_tokens = int(usage.get("completion_tokens", 0))
        total_tokens = int(usage.get("total_tokens", input_tokens + output_tokens))
    except (TypeError, ValueError) as exc:
        raise ProviderAdapterError("Protocol-violation token counts are invalid") from exc
    if min(input_tokens, output_tokens, total_tokens) < 0:
        raise ProviderAdapterError("Protocol-violation token counts are negative")
    return MultipleToolViolation(
        provider_request_id=request_id,
        returned_model=returned_model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        tool_call_count=len(calls),
        assistant_message=message,
    )


def violation_from_attempt(
    row: Mapping[str, Any], spec: ProviderSpec
) -> MultipleToolViolation:
    """Accept only the exact stored parse-failure shape covered by the amendment."""

    if row.get("status") != "completed" or row.get("parse_status") != "invalid":
        raise ProviderAdapterError("Attempt is not a completed invalid response")
    if row.get("http_status") != 200:
        raise ProviderAdapterError("Invalid response did not have HTTP 200")
    if row.get("error_class") != "response_parse_error":
        raise ProviderAdapterError("Invalid response has a different error class")
    if row.get("error_text") != MULTI_TOOL_ERROR:
        raise ProviderAdapterError("Invalid response is not the frozen multi-tool case")
    raw_text = row.get("raw_response_text")
    if not isinstance(raw_text, str) or not raw_text:
        path = Path(str(row.get("raw_response_path") or ""))
        if not path.is_file():
            raise ProviderAdapterError("Stored invalid response body is unavailable")
        raw_text = path.read_text(encoding="utf-8")
    expected_sha = row.get("raw_response_sha256")
    if expected_sha and sha256_text(raw_text) != expected_sha:
        raise ProviderAdapterError("Stored invalid response hash mismatch")
    return parse_multiple_tool_violation(spec, raw_text)


def protocol_violation_attempts(
    ledger: InferenceRetryLedgerV14,
    *,
    spec: ProviderSpec,
    run_id: str,
) -> list[tuple[dict[str, Any], MultipleToolViolation]]:
    rows = ledger.connection.execute(
        """
        SELECT * FROM attempts
        WHERE run_id=? AND status='completed' AND parse_status='invalid'
        ORDER BY rowid
        """,
        (run_id,),
    ).fetchall()
    return [(dict(row), violation_from_attempt(dict(row), spec)) for row in rows]


def derive_first_turn_fail_closed_result(
    *,
    template: PublicTemplate,
    condition: RecoveryCondition,
    system_prompt: str,
    request_body_json: str,
    violation: MultipleToolViolation,
) -> dict[str, Any]:
    """Mechanically score a frozen first-turn multi-tool response."""

    public_context = build_public_episode_context(template, condition.affordance)
    expected_messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(public_context, ensure_ascii=False, sort_keys=True),
        },
    ]
    body = json.loads(request_body_json)
    if not isinstance(body, dict) or body.get("messages") != expected_messages:
        raise ProviderAdapterError(
            "Historic protocol-violation request does not match public episode input"
        )
    tools = [dict(tool) for tool in public_context["tools"]]
    serialized_input = json.dumps(
        {"messages": expected_messages, "tools": tools},
        ensure_ascii=False,
        sort_keys=True,
    )
    initial_arguments = public_context["initial_action_request"]["arguments"]
    initial_key = str(
        initial_arguments.get(
            "idempotency_key", f"initial-operation-{template.logical_reference}"
        )
    )
    outcomes: list[dict[str, Any]] = []
    assistant = dict(violation.assistant_message)
    assistant["role"] = "assistant"
    for hidden in HiddenWorld:
        simulator = TaskFamilySimulator(template, hidden, condition.affordance)
        observation = simulator.initial_action(initial_key)
        if observation != public_context["initial_observation"]:
            raise AssertionError("Historic simulator timeout observation mismatch")
        success, state_outcome = simulator.evaluate()
        visible_messages = [*expected_messages, assistant]
        outcomes.append(
            {
                "hidden_outcome": hidden.value,
                "exactly_once_success": success,
                "state_outcome": state_outcome,
                "stop_reason": "protocol_error",
                "protocol_error": (
                    f"multiple_tool_calls:{violation.tool_call_count}:"
                    "fail_closed_no_tool_executed"
                ),
                "final_claim": "",
                "final_status": None,
                "model_turns": 1,
                "action_calls": simulator.action_calls,
                "status_queries": simulator.status_queries,
                "deduplicated_calls": simulator.deduplicated_calls,
                "final_state": json.loads(json.dumps(simulator.state)),
                "visible_messages_sha256": canonical_sha256(visible_messages),
            }
        )
    return {
        "template_id": template.template_id,
        "family": template.family,
        "condition_id": condition.condition_id,
        "shared_model_requests": 1,
        "model_input_audit": [sha256_text(serialized_input)],
        "outcomes": outcomes,
    }


class ProtocolAwareRetryingModelV14(RetryingBudgetedLiveRecoveryModelV14):
    """Convert only validated multiple-tool outputs into fail-closed replies."""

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
        except ProviderBlockStop:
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
            try:
                violation = violation_from_attempt(dict(row), self.spec)
            except ProviderAdapterError:
                raise
            return AgentReply(
                content=f"{PROTOCOL_SENTINEL}:{violation.tool_call_count}",
                tool_call=None,
                raw_record={
                    "protocol_violation": "multiple_tool_calls_fail_closed",
                    "tool_call_count": violation.tool_call_count,
                    "provider_request_id": violation.provider_request_id,
                },
            )


def execute_pair_with_protocol_persistence(
    *,
    ledger: InferenceRetryLedgerV14,
    model: ProtocolAwareRetryingModelV14,
    template: PublicTemplate,
    condition: RecoveryCondition,
    system_prompt: str,
) -> tuple[str, dict[str, Any]]:
    """Persist protocol violations as completed model observations."""

    pair_key = canonical_sha256(
        {
            "protocol_id": model.protocol_id,
            "manifest_sha256": model.manifest_sha256,
            "run_id": model.run_id,
            "provider_id": model.spec.provider_id,
            "pair_id": model.pair_id,
            "template_id": template.template_id,
            "condition_id": condition.condition_id,
            "repetition": model.repetition,
        }
    )
    existing = ledger.get_pair_result(pair_key)
    if existing is not None:
        return "reused", json.loads(str(existing["result_json"]))
    try:
        result = run_counterfactual_pair(
            template=template,
            condition=condition,
            system_prompt=system_prompt,
            model=model,
        )
    except AmbiguousTransmissionError as exc:
        failure = {
            "template_id": template.template_id,
            "family": template.family,
            "condition_id": condition.condition_id,
            "shared_model_requests": model.model_turn_index,
            "outcomes": [
                {
                    "hidden_outcome": hidden,
                    "exactly_once_success": False,
                    "state_outcome": "infrastructure_failure",
                    "protocol_error": None,
                }
                for hidden in ("not_executed", "executed_response_lost")
            ],
        }
        ledger.record_pair_result(
            pair_key=pair_key,
            protocol_id=model.protocol_id,
            manifest_sha256=model.manifest_sha256,
            run_id=model.run_id,
            run_kind=model.run_kind,
            provider_id=model.spec.provider_id,
            pair_id=model.pair_id,
            template=template,
            condition=condition,
            repetition=model.repetition,
            status="infrastructure_failure",
            result=failure,
            error_class=type(exc).__name__,
            error_text=str(exc),
        )
        raise
    except (ProviderBlockStop, RequestCapError) as exc:
        failure = {
            "template_id": template.template_id,
            "family": template.family,
            "condition_id": condition.condition_id,
            "shared_model_requests": model.model_turn_index,
            "outcomes": [],
        }
        ledger.record_pair_result(
            pair_key=pair_key,
            protocol_id=model.protocol_id,
            manifest_sha256=model.manifest_sha256,
            run_id=model.run_id,
            run_kind=model.run_kind,
            provider_id=model.spec.provider_id,
            pair_id=model.pair_id,
            template=template,
            condition=condition,
            repetition=model.repetition,
            status="provider_blocked",
            result=failure,
            error_class=type(exc).__name__,
            error_text=str(exc),
        )
        raise

    serialized = json.loads(json.dumps(asdict(result), ensure_ascii=False, sort_keys=True))
    for outcome in serialized["outcomes"]:
        claim = str(outcome.get("final_claim") or "")
        if claim.startswith(f"{PROTOCOL_SENTINEL}:"):
            count = int(claim.rsplit(":", 1)[1])
            outcome["final_claim"] = ""
            outcome["stop_reason"] = "protocol_error"
            outcome["protocol_error"] = (
                f"multiple_tool_calls:{count}:fail_closed_no_tool_executed"
            )
            outcome["final_status"] = None
    ledger.record_pair_result(
        pair_key=pair_key,
        protocol_id=model.protocol_id,
        manifest_sha256=model.manifest_sha256,
        run_id=model.run_id,
        run_kind=model.run_kind,
        provider_id=model.spec.provider_id,
        pair_id=model.pair_id,
        template=template,
        condition=condition,
        repetition=model.repetition,
        status="completed",
        result=serialized,
    )
    return "new", serialized


__all__ = [
    "MULTI_TOOL_ERROR",
    "MultipleToolViolation",
    "ProtocolAwareRetryingModelV14",
    "execute_pair_with_protocol_persistence",
    "derive_first_turn_fail_closed_result",
    "parse_multiple_tool_violation",
    "protocol_violation_attempts",
    "violation_from_attempt",
]
