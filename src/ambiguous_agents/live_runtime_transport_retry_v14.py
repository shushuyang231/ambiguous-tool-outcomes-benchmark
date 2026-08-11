"""Audited v1.4 inference retry layer without modifying frozen runtimes."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from ambiguous_agents.counterfactual_engine import AgentReply, RecoveryCondition
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    LiveRequestLedger,
    PreSendTransportError,
    ProviderBlockStop,
    RequestCapError,
    RequestMetadata,
    sanitize_for_persistence,
    sha256_text,
    utc_now,
)
from ambiguous_agents.live_runtime_v14 import (
    BudgetedLiveRecoveryModelV14,
    RequestInputCapError,
    TokenBudgetCapError,
    provider_recorded_tokens,
)
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import (
    build_request_blueprint_v14,
    build_tool_schemas,
    parse_chat_response_v14,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.ambiguous_task_family_probe import PublicTemplate


class InferenceTransportExhausted(AmbiguousTransmissionError):
    """A bounded delivery policy exhausted transient inference attempts."""


class InferenceRetryLedgerV14(LiveRequestLedger):
    """Ledger variant that permits only explicitly logged inference retries."""

    def begin_or_reuse(
        self,
        metadata: RequestMetadata,
        *,
        maximum_attempts_per_logical_request: int,
        run_attempt_cap: int,
    ) -> tuple[str, dict[str, Any]]:
        logical_key = metadata.logical_request_key
        rows = self._rows(logical_key)
        completed = [row for row in rows if row["status"] == "completed"]
        if completed:
            return "completed", completed[-1]

        pending = [row for row in rows if row["status"] == "pending"]
        if pending:
            for row in pending:
                self.connection.execute(
                    """
                    UPDATE attempts SET status='ambiguous', retryable=1,
                        error_class='pending_on_resume', error_text=?,
                        completed_at_utc=?
                    WHERE attempt_key=? AND status='pending'
                    """,
                    (
                        "Pending inference attempt found after restart; exact-body "
                        "retry authorized by transport amendment.",
                        utc_now(),
                        row["attempt_key"],
                    ),
                )
            self.connection.commit()
            rows = self._rows(logical_key)

        if rows:
            last = rows[-1]
            if (
                not last["retryable"]
                or int(last["attempt_number"]) >= maximum_attempts_per_logical_request
            ):
                if last["status"] == "ambiguous":
                    raise InferenceTransportExhausted(
                        f"Logical inference request {logical_key} exhausted "
                        "post-transmission attempts"
                    )
                raise ProviderBlockStop(
                    f"Logical inference request {logical_key} exhausted its bounded attempts"
                )
            attempt_number = int(last["attempt_number"]) + 1
        else:
            attempt_number = 1

        count = self.connection.execute(
            "SELECT COUNT(*) AS n FROM attempts WHERE run_id=?", (metadata.run_id,)
        ).fetchone()
        if int(count["n"]) >= run_attempt_cap:
            raise RequestCapError(
                f"Run {metadata.run_id} reached the hard cap of {run_attempt_cap} HTTP attempts"
            )

        attempt_key = canonical_sha256(
            {"logical_request_key": logical_key, "attempt_number": attempt_number}
        )
        values = {
            **metadata.__dict__,
            "attempt_key": attempt_key,
            "logical_request_key": logical_key,
            "attempt_number": attempt_number,
            "status": "pending",
            "created_at_utc": utc_now(),
        }
        raw_base = Path(metadata.raw_response_path)
        values["raw_response_path"] = str(
            raw_base.with_name(
                f"{raw_base.stem}-attempt-{attempt_number}{raw_base.suffix}"
            )
        )
        columns = list(values)
        self.connection.execute(
            f"INSERT INTO attempts ({','.join(columns)}) "
            f"VALUES ({','.join('?' for _ in columns)})",
            [values[column] for column in columns],
        )
        self.connection.commit()
        return "new", dict(values)

    def mark_retryable_ambiguity(
        self,
        attempt_key: str,
        *,
        error_text: str,
        latency_ms: float,
        retryable: bool,
    ) -> None:
        self.connection.execute(
            """
            UPDATE attempts SET status='ambiguous', retryable=?, latency_ms=?,
                error_class='post_transmission_ambiguity', error_text=?,
                completed_at_utc=?
            WHERE attempt_key=? AND status='pending'
            """,
            (int(retryable), latency_ms, error_text, utc_now(), attempt_key),
        )
        self.connection.commit()


class RetryingBudgetedLiveRecoveryModelV14(BudgetedLiveRecoveryModelV14):
    """Qwen model client with bounded, logged inference-transport retries."""

    ledger: InferenceRetryLedgerV14

    def __init__(
        self,
        *,
        retry_backoff_seconds: Sequence[float] = (1.0, 2.0),
        sleep_fn: Callable[[float], None] = time.sleep,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        if not isinstance(self.ledger, InferenceRetryLedgerV14):
            raise TypeError("Retrying v1.4 model requires InferenceRetryLedgerV14")
        self.retry_backoff_seconds = tuple(float(value) for value in retry_backoff_seconds)
        self.sleep_fn = sleep_fn

    def _sleep_after_failed_attempt(self, failed_attempt: int) -> None:
        if not self.retry_backoff_seconds:
            return
        index = min(max(failed_attempt - 1, 0), len(self.retry_backoff_seconds) - 1)
        delay = self.retry_backoff_seconds[index]
        if delay > 0:
            self.sleep_fn(delay)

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


__all__ = [
    "InferenceTransportExhausted",
    "InferenceRetryLedgerV14",
    "RetryingBudgetedLiveRecoveryModelV14",
]
