from __future__ import annotations

import hashlib
import http.client
import json
import sqlite3
import ssl
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence
from urllib.parse import urlparse

from ambiguous_agents.counterfactual_engine import (
    AgentReply,
    AgentToolCall,
    RecoveryCondition,
    RecoveryModel,
    run_counterfactual_pair,
)
from ambiguous_agents.provider_adapters import (
    LiveAuthorization,
    ProviderAdapterError,
    ProviderSpec,
    build_request_blueprint,
    build_tool_schemas,
    parse_chat_response,
)
from tools.ambiguous_outcome_probe import canonical_sha256
from tools.ambiguous_task_family_probe import PublicTemplate


ATTEMPT_SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    attempt_key TEXT PRIMARY KEY,
    logical_request_key TEXT NOT NULL,
    protocol_id TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    run_id TEXT NOT NULL,
    run_kind TEXT NOT NULL CHECK(run_kind IN ('smoke','pilot','formal')),
    provider_id TEXT NOT NULL,
    endpoint_url TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    returned_model TEXT,
    pair_id TEXT NOT NULL,
    template_id TEXT NOT NULL,
    family TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    repetition INTEGER NOT NULL,
    model_turn_index INTEGER NOT NULL,
    messages_sha256 TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    request_body_sha256 TEXT NOT NULL,
    request_body_json TEXT NOT NULL,
    runtime_code_sha256 TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','completed','failed','ambiguous')),
    retryable INTEGER NOT NULL DEFAULT 0 CHECK(retryable IN (0,1)),
    http_status INTEGER,
    returned_model_match INTEGER CHECK(returned_model_match IN (0,1)),
    provider_request_id TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    latency_ms REAL,
    raw_response_text TEXT,
    raw_response_sha256 TEXT,
    raw_response_path TEXT NOT NULL,
    redactions_applied INTEGER NOT NULL DEFAULT 0 CHECK(redactions_applied IN (0,1)),
    parse_status TEXT,
    error_class TEXT,
    error_text TEXT,
    created_at_utc TEXT NOT NULL,
    completed_at_utc TEXT,
    UNIQUE(logical_request_key, attempt_number)
);

CREATE INDEX IF NOT EXISTS idx_attempts_logical
ON attempts(logical_request_key, attempt_number);

CREATE INDEX IF NOT EXISTS idx_attempts_run_status
ON attempts(run_id, status);

CREATE TABLE IF NOT EXISTS pair_results (
    pair_key TEXT PRIMARY KEY,
    protocol_id TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    run_id TEXT NOT NULL,
    run_kind TEXT NOT NULL CHECK(run_kind IN ('smoke','pilot','formal')),
    provider_id TEXT NOT NULL,
    pair_id TEXT NOT NULL,
    template_id TEXT NOT NULL,
    family TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    repetition INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('completed','infrastructure_failure','provider_blocked')),
    exactly_once_successes INTEGER NOT NULL,
    outcome_count INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    error_class TEXT,
    error_text TEXT,
    completed_at_utc TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pair_results_run
ON pair_results(run_id, provider_id, status);
"""


class LiveRuntimeError(RuntimeError):
    pass


class RequestCapError(LiveRuntimeError):
    pass


class AmbiguousTransmissionError(LiveRuntimeError):
    """The request may have reached the provider; automatic retry is forbidden."""


class PreSendTransportError(LiveRuntimeError):
    """The HTTPS connection failed before any request body was submitted."""


class ProviderBlockStop(LiveRuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sanitize_for_persistence(value: str, authorization: LiveAuthorization) -> tuple[str, bool]:
    header = authorization.header_value()
    secret = header.removeprefix("Bearer ")
    sanitized = value.replace(header, "Bearer <redacted>").replace(secret, "<redacted>")
    return sanitized, sanitized != value


@dataclass(frozen=True)
class HttpResult:
    status_code: int
    body_text: str
    headers: Mapping[str, str]
    latency_ms: float


class JsonTransport(Protocol):
    def post_json(
        self,
        *,
        url: str,
        body: Mapping[str, Any],
        authorization: LiveAuthorization,
        public_headers: Mapping[str, str],
    ) -> HttpResult: ...


class HttpsJsonTransport:
    """Small standard-library transport with conservative ambiguity boundaries."""

    def __init__(self, *, connect_timeout_seconds: float = 20, read_timeout_seconds: float = 120) -> None:
        self.connect_timeout_seconds = connect_timeout_seconds
        self.read_timeout_seconds = read_timeout_seconds

    def post_json(
        self,
        *,
        url: str,
        body: Mapping[str, Any],
        authorization: LiveAuthorization,
        public_headers: Mapping[str, str],
    ) -> HttpResult:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise PreSendTransportError("Only credential-free HTTPS URLs are allowed")
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = dict(public_headers)
        headers["Authorization"] = authorization.header_value()
        headers["Content-Length"] = str(len(payload))
        connection = http.client.HTTPSConnection(
            parsed.hostname,
            parsed.port,
            timeout=self.connect_timeout_seconds,
            context=ssl.create_default_context(),
        )
        started = time.perf_counter()
        try:
            try:
                connection.connect()
            except Exception as exc:
                raise PreSendTransportError(
                    f"HTTPS connect failed before request submission: {type(exc).__name__}"
                ) from exc
            if connection.sock is not None:
                connection.sock.settimeout(self.read_timeout_seconds)
            try:
                connection.request("POST", path, body=payload, headers=headers)
                response = connection.getresponse()
                raw = response.read()
            except Exception as exc:
                raise AmbiguousTransmissionError(
                    f"Failure after HTTPS connection; request may have been transmitted: {type(exc).__name__}"
                ) from exc
            try:
                body_text = raw.decode("utf-8")
            except UnicodeDecodeError:
                body_text = raw.decode("utf-8", errors="replace")
            return HttpResult(
                status_code=response.status,
                body_text=body_text,
                headers={key.lower(): value for key, value in response.getheaders()},
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        finally:
            connection.close()


@dataclass(frozen=True)
class RequestMetadata:
    protocol_id: str
    manifest_sha256: str
    run_id: str
    run_kind: str
    provider_id: str
    endpoint_url: str
    requested_model: str
    pair_id: str
    template_id: str
    family: str
    condition_id: str
    repetition: int
    model_turn_index: int
    messages_sha256: str
    prompt_sha256: str
    request_body_sha256: str
    request_body_json: str
    runtime_code_sha256: str
    raw_response_path: str

    @property
    def logical_request_key(self) -> str:
        return canonical_sha256(
            {
                "protocol_id": self.protocol_id,
                "manifest_sha256": self.manifest_sha256,
                "run_id": self.run_id,
                "provider_id": self.provider_id,
                "pair_id": self.pair_id,
                "model_turn_index": self.model_turn_index,
                "messages_sha256": self.messages_sha256,
                "request_body_sha256": self.request_body_sha256,
            }
        )


class LiveRequestLedger:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(ATTEMPT_SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def _rows(self, logical_key: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM attempts WHERE logical_request_key=? ORDER BY attempt_number",
            (logical_key,),
        ).fetchall()
        return [dict(row) for row in rows]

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
                    UPDATE attempts SET status='ambiguous', error_class=?, error_text=?,
                        completed_at_utc=? WHERE attempt_key=? AND status='pending'
                    """,
                    (
                        "pending_on_resume",
                        "Pending request found after restart; automatic retry forbidden.",
                        utc_now(),
                        row["attempt_key"],
                    ),
                )
            self.connection.commit()
            raise AmbiguousTransmissionError(
                f"Logical request {logical_key} has a pending attempt from an earlier process"
            )
        if any(row["status"] == "ambiguous" for row in rows):
            raise AmbiguousTransmissionError(
                f"Logical request {logical_key} is ambiguous; manual reconciliation is required"
            )
        if rows:
            last = rows[-1]
            if not last["retryable"] or last["attempt_number"] >= maximum_attempts_per_logical_request:
                raise ProviderBlockStop(
                    f"Logical request {logical_key} exhausted or has a non-retryable failure"
                )
            attempt_number = int(last["attempt_number"]) + 1
        else:
            attempt_number = 1
        count = self.connection.execute(
            "SELECT COUNT(*) AS n FROM attempts WHERE run_id=?",
            (metadata.run_id,),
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
            f"INSERT INTO attempts ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
            [values[column] for column in columns],
        )
        self.connection.commit()
        return "new", dict(values)

    def mark_failed(
        self,
        attempt_key: str,
        *,
        retryable: bool,
        error_class: str,
        error_text: str,
        latency_ms: float,
        http_status: int | None = None,
        raw_text: str | None = None,
        raw_path: Path | None = None,
        redactions_applied: bool = False,
    ) -> None:
        raw_sha = sha256_text(raw_text) if raw_text is not None else None
        if raw_text is not None and raw_path is not None:
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(raw_text, encoding="utf-8")
        self.connection.execute(
            """
            UPDATE attempts SET status='failed', retryable=?, http_status=?,
                latency_ms=?, raw_response_text=?, raw_response_sha256=?,
                redactions_applied=?, error_class=?, error_text=?, completed_at_utc=?
            WHERE attempt_key=? AND status='pending'
            """,
            (
                int(retryable),
                http_status,
                latency_ms,
                raw_text,
                raw_sha,
                int(redactions_applied),
                error_class,
                error_text,
                utc_now(),
                attempt_key,
            ),
        )
        self.connection.commit()

    def mark_ambiguous(self, attempt_key: str, *, error_text: str, latency_ms: float) -> None:
        self.connection.execute(
            """
            UPDATE attempts SET status='ambiguous', retryable=0, latency_ms=?,
                error_class='post_transmission_ambiguity', error_text=?, completed_at_utc=?
            WHERE attempt_key=? AND status='pending'
            """,
            (latency_ms, error_text, utc_now(), attempt_key),
        )
        self.connection.commit()

    def mark_completed(
        self,
        attempt_key: str,
        *,
        http_status: int,
        raw_text: str,
        raw_path: Path,
        redactions_applied: bool,
        parse_status: str,
        returned_model: str | None,
        returned_model_match: bool | None,
        provider_request_id: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
        latency_ms: float,
        error_class: str | None = None,
        error_text: str | None = None,
    ) -> None:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(raw_text, encoding="utf-8")
        self.connection.execute(
            """
            UPDATE attempts SET status='completed', retryable=0, http_status=?,
                returned_model=?, returned_model_match=?, provider_request_id=?,
                input_tokens=?, output_tokens=?, total_tokens=?, latency_ms=?,
                raw_response_text=?, raw_response_sha256=?, redactions_applied=?,
                parse_status=?, error_class=?, error_text=?, completed_at_utc=?
            WHERE attempt_key=? AND status='pending'
            """,
            (
                http_status,
                returned_model,
                None if returned_model_match is None else int(returned_model_match),
                provider_request_id,
                input_tokens,
                output_tokens,
                total_tokens,
                latency_ms,
                raw_text,
                sha256_text(raw_text),
                int(redactions_applied),
                parse_status,
                error_class,
                error_text,
                utc_now(),
                attempt_key,
            ),
        )
        self.connection.commit()

    def rows(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.connection.execute(
                "SELECT * FROM attempts ORDER BY created_at_utc, attempt_number"
            ).fetchall()
        ]

    def status_counts(self) -> dict[str, int]:
        return {
            str(row["status"]): int(row["n"])
            for row in self.connection.execute(
                "SELECT status, COUNT(*) AS n FROM attempts GROUP BY status"
            ).fetchall()
        }

    def get_pair_result(self, pair_key: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM pair_results WHERE pair_key=?", (pair_key,)
        ).fetchone()
        return None if row is None else dict(row)

    def record_pair_result(
        self,
        *,
        pair_key: str,
        protocol_id: str,
        manifest_sha256: str,
        run_id: str,
        run_kind: str,
        provider_id: str,
        pair_id: str,
        template: PublicTemplate,
        condition: RecoveryCondition,
        repetition: int,
        status: str,
        result: Mapping[str, Any],
        error_class: str | None = None,
        error_text: str | None = None,
    ) -> None:
        outcomes = result.get("outcomes", [])
        successes = sum(bool(item.get("exactly_once_success")) for item in outcomes)
        values = (
            pair_key,
            protocol_id,
            manifest_sha256,
            run_id,
            run_kind,
            provider_id,
            pair_id,
            template.template_id,
            template.family,
            condition.condition_id,
            repetition,
            status,
            successes,
            len(outcomes),
            json.dumps(result, ensure_ascii=False, sort_keys=True),
            error_class,
            error_text,
            utc_now(),
        )
        self.connection.execute(
            """
            INSERT INTO pair_results (
                pair_key, protocol_id, manifest_sha256, run_id, run_kind,
                provider_id, pair_id, template_id, family, condition_id,
                repetition, status, exactly_once_successes, outcome_count,
                result_json, error_class, error_text, completed_at_utc
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            values,
        )
        self.connection.commit()

    def pair_rows(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.connection.execute(
                "SELECT * FROM pair_results ORDER BY provider_id, template_id, condition_id, repetition"
            ).fetchall()
        ]


class LiveRecoveryModel(RecoveryModel):
    def __init__(
        self,
        *,
        spec: ProviderSpec,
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
        self.spec = spec
        self.authorization = authorization
        self.transport = transport
        self.ledger = ledger
        self.protocol_id = protocol_id
        self.manifest_sha256 = manifest_sha256
        self.run_id = run_id
        self.run_kind = run_kind
        self.pair_id = pair_id
        self.repetition = repetition
        self.run_attempt_cap = run_attempt_cap
        self.raw_directory = raw_directory
        self.runtime_code_sha256 = runtime_code_sha256
        self.maximum_attempts_per_logical_request = maximum_attempts_per_logical_request
        self.model_turn_index = 0
        self.reused_responses = 0
        self.new_http_attempts = 0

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
        blueprint = build_request_blueprint(self.spec, messages, schemas)
        body_json = json.dumps(
            blueprint.body, ensure_ascii=False, sort_keys=True, separators=(",", ":")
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
                return self._reply_from_completed(row)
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

            raw_text, redacted = sanitize_for_persistence(result.body_text, self.authorization)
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
                retry_after = result.headers.get("retry-after")
                if retry_after:
                    try:
                        time.sleep(min(max(float(retry_after), 0.0), 60.0))
                    except ValueError:
                        pass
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
                parsed = parse_chat_response(self.spec, payload)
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
                raise ProviderBlockStop(f"Response parser rejected provider payload: {error}") from exc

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
                error_text=None if parsed.identity_match else "Returned model differs from requested model",
            )
            if not parsed.identity_match:
                raise ProviderBlockStop(
                    f"Returned model {parsed.returned_model!r} differs from requested {self.spec.requested_model!r}"
                )
            return self._parsed_to_reply(parsed)

    def _reply_from_completed(self, row: Mapping[str, Any]) -> AgentReply:
        if row.get("parse_status") != "ok" or row.get("returned_model_match") != 1:
            raise ProviderBlockStop(
                f"Stored response cannot be reused safely: parse_status={row.get('parse_status')}"
            )
        raw = row.get("raw_response_text")
        if not isinstance(raw, str):
            raise ProviderBlockStop("Stored completed response has no raw response")
        payload = json.loads(raw)
        parsed = parse_chat_response(self.spec, payload)
        if not parsed.identity_match:
            raise ProviderBlockStop("Stored response model identity no longer matches")
        return self._parsed_to_reply(parsed)

    @staticmethod
    def _parsed_to_reply(parsed: Any) -> AgentReply:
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


def execute_pair_with_persistence(
    *,
    ledger: LiveRequestLedger,
    model: LiveRecoveryModel,
    template: PublicTemplate,
    condition: RecoveryCondition,
    system_prompt: str,
) -> tuple[str, dict[str, Any]]:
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
    serialized = json.loads(
        json.dumps(asdict(result), ensure_ascii=False, sort_keys=True)
    )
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
