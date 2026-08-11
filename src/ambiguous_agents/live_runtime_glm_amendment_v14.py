"""Bounded live runtime for the SQJ v1.4 GLM/DeepSeek amendment."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from ambiguous_agents.counterfactual_engine import AgentReply, RecoveryCondition
from ambiguous_agents.glm_deepseek_replication_v14 import (
    build_amended_request_blueprint,
)
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    PreSendTransportError,
    ProviderBlockStop,
    RequestMetadata,
    sanitize_for_persistence,
    sha256_text,
)
from ambiguous_agents.live_runtime_complete_response_v14 import (
    COMPLETE_PROTOCOL_SENTINEL,
    parse_complete_protocol_violation,
)
from ambiguous_agents.live_runtime_transport_retry_v14 import (
    InferenceTransportExhausted,
    RetryingBudgetedLiveRecoveryModelV14,
)
from ambiguous_agents.live_runtime_v14 import (
    RequestInputCapError,
    TokenBudgetCapError,
    provider_recorded_tokens,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    build_tool_schemas,
    parse_chat_response_v14,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.ambiguous_task_family_probe import PublicTemplate


class AmendedCompleteResponseRetryingModelV14(
    RetryingBudgetedLiveRecoveryModelV14
):
    """Use the amended wire contract while retaining bounded identical retries."""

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
        blueprint = build_amended_request_blueprint(self.spec, messages, schemas)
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
            attempt_number = int(row["attempt_number"])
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
                retryable = attempt_number < self.maximum_attempts_per_logical_request
                self.ledger.mark_failed(
                    attempt_key,
                    retryable=retryable,
                    error_class="pre_send_transport",
                    error_text=error,
                    latency_ms=elapsed,
                )
                if retryable:
                    self._sleep_after_failed_attempt(attempt_number)
                    continue
                raise InferenceTransportExhausted(
                    "Pre-send inference transport attempts exhausted"
                ) from exc
            except AmbiguousTransmissionError as exc:
                elapsed = (time.perf_counter() - started) * 1000
                error, _ = sanitize_for_persistence(str(exc), self.authorization)
                retryable = attempt_number < self.maximum_attempts_per_logical_request
                self.ledger.mark_retryable_ambiguity(
                    attempt_key,
                    error_text=error,
                    latency_ms=elapsed,
                    retryable=retryable,
                )
                if retryable:
                    self._sleep_after_failed_attempt(attempt_number)
                    continue
                raise

            raw_text, redacted = sanitize_for_persistence(
                result.body_text, self.authorization
            )
            if result.status_code == 429 or 500 <= result.status_code <= 599:
                retryable = attempt_number < self.maximum_attempts_per_logical_request
                self.ledger.mark_failed(
                    attempt_key,
                    retryable=retryable,
                    error_class="retryable_http_status",
                    error_text=f"HTTP {result.status_code}",
                    latency_ms=result.latency_ms,
                    http_status=result.status_code,
                    raw_text=raw_text,
                    raw_path=raw_path,
                    redactions_applied=redacted,
                )
                if retryable:
                    retry_after = result.headers.get("retry-after")
                    if retry_after:
                        try:
                            self.sleep_fn(min(max(float(retry_after), 0.0), 60.0))
                        except ValueError:
                            self._sleep_after_failed_attempt(attempt_number)
                    else:
                        self._sleep_after_failed_attempt(attempt_number)
                    continue
                raise InferenceTransportExhausted(
                    f"Provider HTTP {result.status_code} attempts exhausted"
                )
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
                try:
                    violation = parse_complete_protocol_violation(
                        self.spec, raw_text
                    )
                except ProviderAdapterError:
                    raise ProviderBlockStop(
                        f"Response parser rejected provider payload: {error}"
                    ) from exc
                return AgentReply(
                    content=(
                        f"{COMPLETE_PROTOCOL_SENTINEL}:"
                        f"{violation.violation_code}"
                    ),
                    tool_call=None,
                    raw_record={
                        "protocol_violation": violation.violation_code,
                        "provider_request_id": violation.provider_request_id,
                    },
                )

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


__all__ = ["AmendedCompleteResponseRetryingModelV14"]
