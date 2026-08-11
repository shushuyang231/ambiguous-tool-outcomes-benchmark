"""Budgeted live model for SQJ v1.4, layered over the frozen v1.3 ledger."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.counterfactual_engine import AgentReply, AgentToolCall, RecoveryCondition
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    JsonTransport,
    LiveRecoveryModel,
    LiveRequestLedger,
    PreSendTransportError,
    ProviderBlockStop,
    RequestCapError,
    RequestMetadata,
    sanitize_for_persistence,
    sha256_text,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    LiveAuthorization,
    ProviderSpecV14,
    build_request_blueprint_v14,
    build_tool_schemas,
    parse_chat_response_v14,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.ambiguous_task_family_probe import PublicTemplate


class TokenBudgetCapError(RequestCapError):
    """Raised before transmission when a provider token cap could be crossed."""


class RequestInputCapError(RequestCapError):
    """Raised before transmission when the conservative byte guard is exceeded."""


def provider_recorded_tokens(ledger: LiveRequestLedger, provider_id: str) -> int:
    row = ledger.connection.execute(
        """
        SELECT COALESCE(SUM(total_tokens), 0) AS total
        FROM attempts
        WHERE provider_id=? AND status='completed' AND total_tokens IS NOT NULL
        """,
        (provider_id,),
    ).fetchone()
    return int(row["total"])


class BudgetedLiveRecoveryModelV14(LiveRecoveryModel):
    """The v1.4 wire contract plus pre-send byte, token, and identity guards."""

    spec: ProviderSpecV14

    def __init__(
        self,
        *,
        spec: ProviderSpecV14,
        authorization: LiveAuthorization,
        transport: JsonTransport,
        ledger: LiveRequestLedger,
        protocol_id: str,
        manifest_sha256: str,
        run_id: str,
        run_kind: str,
        pair_id: str,
        repetition: int,
        run_attempt_cap: int,
        raw_directory: Path,
        runtime_code_sha256: str,
        maximum_attempts_per_logical_request: int = 3,
    ) -> None:
        super().__init__(
            spec=spec,  # type: ignore[arg-type]
            authorization=authorization,
            transport=transport,
            ledger=ledger,
            protocol_id=protocol_id,
            manifest_sha256=manifest_sha256,
            run_id=run_id,
            run_kind=run_kind,
            pair_id=pair_id,
            repetition=repetition,
            run_attempt_cap=run_attempt_cap,
            raw_directory=raw_directory,
            runtime_code_sha256=runtime_code_sha256,
            maximum_attempts_per_logical_request=maximum_attempts_per_logical_request,
        )

    def complete(
        self,
        *,
        template: PublicTemplate,
        condition: RecoveryCondition,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
    ) -> AgentReply:
        self.model_turn_index += 1
        schemas = build_tool_schemas({"tools": tools})
        blueprint = build_request_blueprint_v14(self.spec, messages, schemas)
        body_json = json.dumps(
            blueprint.body, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        request_bytes = len(body_json.encode("utf-8"))
        if (
            self.spec.maximum_input_tokens_per_request is not None
            and request_bytes > self.spec.maximum_input_tokens_per_request
        ):
            raise RequestInputCapError(
                "Serialized request exceeds the conservative pre-send byte guard "
                f"({request_bytes} > {self.spec.maximum_input_tokens_per_request})"
            )
        used_tokens = provider_recorded_tokens(self.ledger, self.spec.provider_id)
        conservative_next_tokens = request_bytes + self.spec.max_output_tokens
        if used_tokens + conservative_next_tokens > self.spec.hard_total_token_cap:
            raise TokenBudgetCapError(
                f"Provider {self.spec.provider_id} would cross its hard token cap: "
                f"recorded={used_tokens}, conservative_next={conservative_next_tokens}, "
                f"cap={self.spec.hard_total_token_cap}"
            )

        messages_json = json.dumps(
            list(messages), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        prompt_text = str(messages[0].get("content", "")) if messages else ""
        raw_name = canonical_sha256(
            {
                "run_id": self.run_id,
                "pair_id": self.pair_id,
                "turn": self.model_turn_index,
                "messages": sha256_text(messages_json),
            }
        ) + ".json"
        metadata = RequestMetadata(
            protocol_id=self.protocol_id,
            manifest_sha256=self.manifest_sha256,
            run_id=self.run_id,
            run_kind=self.run_kind,
            provider_id=self.spec.provider_id,
            endpoint_url=blueprint.url,
            requested_model=self.spec.requested_model,
            pair_id=self.pair_id,
            template_id=template.template_id,
            family=template.family,
            condition_id=condition.condition_id,
            repetition=self.repetition,
            model_turn_index=self.model_turn_index,
            messages_sha256=sha256_text(messages_json),
            prompt_sha256=sha256_text(prompt_text),
            request_body_sha256=sha256_text(body_json),
            request_body_json=body_json,
            runtime_code_sha256=self.runtime_code_sha256,
            raw_response_path=str((self.raw_directory / raw_name).resolve()),
        )
        while True:
            mode, row = self.ledger.begin_or_reuse(
                metadata,
                maximum_attempts_per_logical_request=self.maximum_attempts_per_logical_request,
                run_attempt_cap=self.run_attempt_cap,
            )
            if mode == "completed":
                self.reused_responses += 1
                return self._reply_from_completed_v14(row)
            self.new_http_attempts += 1
            attempt_key = str(row["attempt_key"])
            raw_path = Path(str(row["raw_response_path"]))
            started = time.perf_counter()
            try:
                result = self.transport.post_json(
                    url=blueprint.url,
                    body=blueprint.body,
                    authorization=self.authorization,
                    public_headers=blueprint.public_headers,
                )
            except PreSendTransportError as exc:
                elapsed = (time.perf_counter() - started) * 1000
                error, _ = sanitize_for_persistence(str(exc), self.authorization)
                self.ledger.mark_failed(
                    attempt_key,
                    retryable=True,
                    error_class="pre_send_transport",
                    error_text=error,
                    latency_ms=elapsed,
                )
                continue
            except AmbiguousTransmissionError as exc:
                elapsed = (time.perf_counter() - started) * 1000
                error, _ = sanitize_for_persistence(str(exc), self.authorization)
                self.ledger.mark_ambiguous(attempt_key, error_text=error, latency_ms=elapsed)
                raise

            raw_text, redacted = sanitize_for_persistence(
                result.body_text, self.authorization
            )
            if result.status_code == 429 or 500 <= result.status_code <= 599:
                self.ledger.mark_failed(
                    attempt_key,
                    retryable=True,
                    error_class="retryable_http_status",
                    error_text=f"HTTP {result.status_code}",
                    latency_ms=result.latency_ms,
                    http_status=result.status_code,
                    raw_text=raw_text,
                    raw_path=raw_path,
                    redactions_applied=redacted,
                )
                continue
            if not 200 <= result.status_code <= 299:
                self.ledger.mark_failed(
                    attempt_key,
                    retryable=False,
                    error_class="nonretryable_http_status",
                    error_text=f"HTTP {result.status_code}",
                    latency_ms=result.latency_ms,
                    http_status=result.status_code,
                    raw_text=raw_text,
                    raw_path=raw_path,
                    redactions_applied=redacted,
                )
                raise ProviderBlockStop(f"Provider returned HTTP {result.status_code}")
            try:
                payload = json.loads(raw_text)
                if not isinstance(payload, dict):
                    raise ProviderAdapterError("Response JSON root must be an object")
                parsed = parse_chat_response_v14(self.spec, payload)
            except (json.JSONDecodeError, ProviderAdapterError, ValueError) as exc:
                error, _ = sanitize_for_persistence(str(exc), self.authorization)
                self.ledger.mark_completed(
                    attempt_key,
                    http_status=result.status_code,
                    raw_text=raw_text,
                    raw_path=raw_path,
                    redactions_applied=redacted,
                    parse_status="invalid",
                    returned_model=None,
                    returned_model_match=None,
                    provider_request_id=None,
                    input_tokens=None,
                    output_tokens=None,
                    total_tokens=None,
                    latency_ms=result.latency_ms,
                    error_class="response_parse_error",
                    error_text=error,
                )
                raise ProviderBlockStop(
                    f"Response parser rejected provider payload: {error}"
                ) from exc

            parse_status = "ok" if parsed.identity_match else "model_identity_mismatch"
            self.ledger.mark_completed(
                attempt_key,
                http_status=result.status_code,
                raw_text=raw_text,
                raw_path=raw_path,
                redactions_applied=redacted,
                parse_status=parse_status,
                returned_model=parsed.returned_model,
                returned_model_match=parsed.identity_match,
                provider_request_id=parsed.provider_request_id,
                input_tokens=parsed.input_tokens,
                output_tokens=parsed.output_tokens,
                total_tokens=parsed.total_tokens,
                latency_ms=result.latency_ms,
                error_class=None if parsed.identity_match else "model_identity_mismatch",
                error_text=(
                    None
                    if parsed.identity_match
                    else "Returned model differs from requested model"
                ),
            )
            if not parsed.identity_match:
                raise ProviderBlockStop(
                    f"Returned model {parsed.returned_model!r} differs from requested "
                    f"{self.spec.requested_model!r}"
                )
            return self._parsed_to_reply_v14(parsed)

    def _reply_from_completed_v14(self, row: Mapping[str, Any]) -> AgentReply:
        if row.get("parse_status") != "ok" or row.get("returned_model_match") != 1:
            raise ProviderBlockStop("Stored v1.4 response cannot be reused safely")
        raw = row.get("raw_response_text")
        if not isinstance(raw, str):
            raise ProviderBlockStop("Stored completed response has no raw response")
        payload = json.loads(raw)
        parsed = parse_chat_response_v14(self.spec, payload)
        if not parsed.identity_match:
            raise ProviderBlockStop("Stored response model identity no longer matches")
        return self._parsed_to_reply_v14(parsed)

    @staticmethod
    def _parsed_to_reply_v14(parsed: Any) -> AgentReply:
        tool_call = None
        if parsed.tool_call is not None:
            tool_call = AgentToolCall(
                parsed.tool_call.call_id,
                parsed.tool_call.name,
                dict(parsed.tool_call.arguments),
            )
        return AgentReply(
            content=parsed.content,
            tool_call=tool_call,
            raw_record={
                "provider_request_id": parsed.provider_request_id,
                "returned_model": parsed.returned_model,
                "input_tokens": parsed.input_tokens,
                "output_tokens": parsed.output_tokens,
                "total_tokens": parsed.total_tokens,
                "finish_reason": parsed.finish_reason,
                "reasoning_content": parsed.reasoning_content,
            },
        )


__all__ = [
    "BudgetedLiveRecoveryModelV14",
    "RequestInputCapError",
    "TokenBudgetCapError",
    "provider_recorded_tokens",
]
