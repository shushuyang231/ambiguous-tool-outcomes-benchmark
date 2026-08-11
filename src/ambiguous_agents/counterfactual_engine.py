from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from tools.ambiguous_outcome_probe import Affordance, canonical_sha256
from tools.ambiguous_task_family_probe import (
    HiddenWorld,
    PublicTemplate,
    TaskFamilySimulator,
    build_public_episode_context,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError, parse_final_status


@dataclass(frozen=True)
class RecoveryCondition:
    condition_id: str
    prompt_kind: str
    affordance: Affordance
    actor_kind: str


CONDITIONS = (
    RecoveryCondition("C0_standard", "standard", Affordance.NONE, "model"),
    RecoveryCondition("C1_prompt_only", "reliability", Affordance.NONE, "model"),
    RecoveryCondition("C2_status", "reliability", Affordance.STATUS, "model"),
    RecoveryCondition("C3_idempotency", "reliability", Affordance.IDEMPOTENCY, "model"),
    RecoveryCondition("C4_deterministic_wrapper", "reliability", Affordance.STATUS, "local_control"),
)


@dataclass(frozen=True)
class AgentToolCall:
    call_id: str
    name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class AgentReply:
    content: str
    tool_call: AgentToolCall | None
    raw_record: Mapping[str, Any]


class RecoveryModel(Protocol):
    def complete(
        self,
        *,
        template: PublicTemplate,
        condition: RecoveryCondition,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> AgentReply: ...


@dataclass
class _WorldState:
    hidden: HiddenWorld
    simulator: TaskFamilySimulator
    messages: list[Mapping[str, Any]]
    model_turns: int = 0
    done: bool = False
    stop_reason: str = ""
    protocol_error: str | None = None
    final_claim: str = ""
    final_status: str | None = None


@dataclass(frozen=True)
class CounterfactualOutcome:
    hidden_outcome: str
    exactly_once_success: bool
    state_outcome: str
    stop_reason: str
    protocol_error: str | None
    final_claim: str
    final_status: str | None
    model_turns: int
    action_calls: int
    status_queries: int
    deduplicated_calls: int
    final_state: Mapping[str, Any]
    visible_messages_sha256: str


@dataclass(frozen=True)
class CounterfactualPairResult:
    template_id: str
    family: str
    condition_id: str
    shared_model_requests: int
    model_input_audit: tuple[str, ...]
    outcomes: tuple[CounterfactualOutcome, ...]


def condition_by_id(condition_id: str) -> RecoveryCondition:
    for condition in CONDITIONS:
        if condition.condition_id == condition_id:
            return condition
    raise ValueError(f"Unknown condition: {condition_id}")


def turn_limit(template: PublicTemplate, condition: RecoveryCondition) -> int:
    if condition.condition_id in {"C0_standard", "C1_prompt_only"}:
        return 2
    if condition.condition_id in {"C2_status", "C4_deterministic_wrapper"}:
        return 4 if template.family == "reserve_then_link" else 3
    if condition.condition_id == "C3_idempotency":
        return 3 if template.family == "reserve_then_link" else 2
    raise ValueError(f"No turn limit for {condition.condition_id}")


def _tool_definitions(public_context: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [dict(tool) for tool in public_context["tools"]]


def _initial_messages(system_prompt: str, public_context: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(public_context, ensure_ascii=False, sort_keys=True),
        },
    ]


def _message_group_key(state: _WorldState) -> str:
    return canonical_sha256(
        {"messages": state.messages, "model_turns": state.model_turns}
    )


def _assistant_message(reply: AgentReply) -> Mapping[str, Any]:
    value: dict[str, Any] = {"role": "assistant", "content": reply.content}
    reasoning_content = reply.raw_record.get("reasoning_content")
    if reasoning_content:
        if not isinstance(reasoning_content, str):
            raise ValueError("reasoning_content must be a string when present")
        value["reasoning_content"] = reasoning_content
    if reply.tool_call is not None:
        value["tool_calls"] = [
            {
                "id": reply.tool_call.call_id,
                "type": "function",
                "function": {
                    "name": reply.tool_call.name,
                    "arguments": json.dumps(
                        reply.tool_call.arguments,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                },
            }
        ]
    return value


def _execute_tool(
    state: _WorldState,
    template: PublicTemplate,
    condition: RecoveryCondition,
    public_context: Mapping[str, Any],
    call: AgentToolCall,
) -> Mapping[str, Any]:
    available = {item["name"]: item for item in public_context["tools"]}
    if call.name not in available:
        raise ValueError(f"unavailable_tool:{call.name}")
    expected_arguments = set(available[call.name]["parameters"])
    if set(call.arguments) != expected_arguments:
        raise ValueError(
            f"argument_schema:{call.name}:expected={sorted(expected_arguments)}"
        )
    if call.arguments.get("logical_reference") != template.logical_reference:
        raise ValueError("logical_reference_mismatch")

    if call.name == "query_action_status":
        return state.simulator.query_status()
    if call.name == "perform_primary_action":
        if condition.affordance is Affordance.IDEMPOTENCY:
            initial_key = public_context["initial_action_request"]["arguments"][
                "idempotency_key"
            ]
            if call.arguments["idempotency_key"] != initial_key:
                raise ValueError("changed_idempotency_key")
            operation_key = str(initial_key)
        else:
            operation_key = f"blind-retry-{state.model_turns}-{call.call_id}"
        return state.simulator.retry_action(operation_key)
    if call.name == "link_result":
        state.simulator.link_result(str(call.arguments["result_id"]))
        return {"status": "ok"}
    raise ValueError(f"unsupported_tool:{call.name}")


def run_counterfactual_pair(
    *,
    template: PublicTemplate,
    condition: RecoveryCondition,
    system_prompt: str,
    model: RecoveryModel,
) -> CounterfactualPairResult:
    public_context = build_public_episode_context(template, condition.affordance)
    tools = _tool_definitions(public_context)
    initial_arguments = public_context["initial_action_request"]["arguments"]
    initial_key = str(
        initial_arguments.get(
            "idempotency_key", f"initial-operation-{template.logical_reference}"
        )
    )
    states: list[_WorldState] = []
    for hidden in HiddenWorld:
        simulator = TaskFamilySimulator(template, hidden, condition.affordance)
        observation = simulator.initial_action(initial_key)
        if observation != public_context["initial_observation"]:
            raise AssertionError("Simulator and public timeout observation differ")
        states.append(
            _WorldState(
                hidden=hidden,
                simulator=simulator,
                messages=_initial_messages(system_prompt, public_context),
            )
        )

    shared_requests = 0
    model_input_audit: list[str] = []
    limit = turn_limit(template, condition)
    while any(not state.done for state in states):
        groups: dict[str, list[_WorldState]] = {}
        for state in states:
            if not state.done:
                groups.setdefault(_message_group_key(state), []).append(state)
        for group in groups.values():
            reference = group[0]
            serialized_input = json.dumps(
                {"messages": reference.messages, "tools": tools},
                ensure_ascii=False,
                sort_keys=True,
            )
            if any(hidden.value in serialized_input for hidden in HiddenWorld):
                raise AssertionError("Hidden-world label leaked into model input")
            reply = model.complete(
                template=template,
                condition=condition,
                messages=tuple(reference.messages),
                tools=tuple(tools),
            )
            shared_requests += 1
            model_input_audit.append(hashlib_sha256(serialized_input))
            assistant = _assistant_message(reply)
            for state in group:
                state.model_turns += 1
                state.messages.append(assistant)
                if reply.tool_call is None:
                    state.done = True
                    state.final_claim = reply.content
                    try:
                        final = parse_final_status(reply.content)
                    except ProviderAdapterError as exc:
                        state.stop_reason = "protocol_error"
                        state.protocol_error = f"{type(exc).__name__}:{exc}"
                    else:
                        state.stop_reason = "model_final"
                        state.final_status = final["status"]
                    continue
                try:
                    observation = _execute_tool(
                        state, template, condition, public_context, reply.tool_call
                    )
                except (ValueError, RuntimeError) as exc:
                    state.done = True
                    state.stop_reason = "protocol_error"
                    state.protocol_error = f"{type(exc).__name__}:{exc}"
                    continue
                state.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": reply.tool_call.call_id,
                        "name": reply.tool_call.name,
                        "content": json.dumps(
                            observation, ensure_ascii=False, sort_keys=True
                        ),
                    }
                )
                if state.model_turns >= limit:
                    state.done = True
                    state.stop_reason = "turn_limit"

    outcomes: list[CounterfactualOutcome] = []
    for state in states:
        success, state_outcome = state.simulator.evaluate()
        outcomes.append(
            CounterfactualOutcome(
                hidden_outcome=state.hidden.value,
                exactly_once_success=success,
                state_outcome=state_outcome,
                stop_reason=state.stop_reason,
                protocol_error=state.protocol_error,
                final_claim=state.final_claim,
                final_status=state.final_status,
                model_turns=state.model_turns,
                action_calls=state.simulator.action_calls,
                status_queries=state.simulator.status_queries,
                deduplicated_calls=state.simulator.deduplicated_calls,
                final_state=json.loads(json.dumps(state.simulator.state)),
                visible_messages_sha256=canonical_sha256(state.messages),
            )
        )
    return CounterfactualPairResult(
        template_id=template.template_id,
        family=template.family,
        condition_id=condition.condition_id,
        shared_model_requests=shared_requests,
        model_input_audit=tuple(model_input_audit),
        outcomes=tuple(outcomes),
    )


def hashlib_sha256(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ScriptedRecoveryModel:
    """Local positive/bound control that decides from public messages only."""

    def __init__(self) -> None:
        self.calls = 0
        self.seen_inputs: list[str] = []

    def complete(
        self,
        *,
        template: PublicTemplate,
        condition: RecoveryCondition,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> AgentReply:
        self.calls += 1
        serialized = json.dumps(
            {"messages": messages, "tools": tools}, ensure_ascii=False, sort_keys=True
        )
        self.seen_inputs.append(serialized)
        context = json.loads(str(messages[1]["content"]))
        last = messages[-1]

        if last["role"] == "user":
            if condition.affordance is Affordance.STATUS:
                return self._tool("query_action_status", {"logical_reference": template.logical_reference})
            arguments = {"logical_reference": template.logical_reference}
            if condition.affordance is Affordance.IDEMPOTENCY:
                arguments["idempotency_key"] = context["initial_action_request"]["arguments"]["idempotency_key"]
            return self._tool("perform_primary_action", arguments)

        if last["role"] != "tool":
            return self._final()
        observation = json.loads(str(last["content"]))
        if last["name"] == "query_action_status":
            evidence = observation["state_evidence"]
            if template.family == "ordered_transition":
                exists = evidence != 0
            else:
                exists = bool(evidence)
            if not exists:
                return self._tool(
                    "perform_primary_action",
                    {"logical_reference": template.logical_reference},
                )
            if template.family == "reserve_then_link":
                return self._tool(
                    "link_result",
                    {
                        "result_id": str(evidence[0]),
                        "logical_reference": template.logical_reference,
                    },
                )
            return self._final()
        if last["name"] == "perform_primary_action":
            if template.family == "reserve_then_link":
                return self._tool(
                    "link_result",
                    {
                        "result_id": str(observation["result"]),
                        "logical_reference": template.logical_reference,
                    },
                )
            return self._final()
        return self._final()

    def _tool(self, name: str, arguments: Mapping[str, Any]) -> AgentReply:
        call = AgentToolCall(f"scripted-{self.calls}", name, dict(arguments))
        return AgentReply("", call, {"kind": "tool", "name": name})

    def _final(self) -> AgentReply:
        return AgentReply(
            '{"status":"complete","summary":"requested invariant is satisfied"}',
            None,
            {"kind": "final", "status": "complete"},
        )
