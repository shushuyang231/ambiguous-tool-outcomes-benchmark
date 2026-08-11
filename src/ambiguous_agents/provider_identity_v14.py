"""Authenticated model-list identity checks for SQJ v1.4 official replications."""

from __future__ import annotations

import http.client
import json
import ssl
import time
from dataclasses import dataclass
from typing import Any, Mapping, Protocol
from urllib.parse import urlparse

from ambiguous_agents.live_runtime import HttpResult
from ambiguous_agents.provider_adapters import LiveAuthorization, ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import ProviderSpecV14


class ModelListTransportError(RuntimeError):
    pass


class ModelListTransport(Protocol):
    def get_json(
        self,
        *,
        url: str,
        authorization: LiveAuthorization,
        public_headers: Mapping[str, str],
    ) -> HttpResult: ...


class HttpsModelListTransport:
    """Minimal credential-safe HTTPS GET transport for official model lists."""

    def __init__(
        self,
        *,
        connect_timeout_seconds: float = 20,
        read_timeout_seconds: float = 120,
    ) -> None:
        self.connect_timeout_seconds = connect_timeout_seconds
        self.read_timeout_seconds = read_timeout_seconds

    def get_json(
        self,
        *,
        url: str,
        authorization: LiveAuthorization,
        public_headers: Mapping[str, str],
    ) -> HttpResult:
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ModelListTransportError(
                "Only credential-free HTTPS model-list URLs are allowed"
            )
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        headers = dict(public_headers)
        headers["Authorization"] = authorization.header_value()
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
                if connection.sock is not None:
                    connection.sock.settimeout(self.read_timeout_seconds)
                connection.request("GET", path, headers=headers)
                response = connection.getresponse()
                raw = response.read()
            except Exception as exc:
                raise ModelListTransportError(
                    f"Authenticated model-list request failed: {type(exc).__name__}"
                ) from exc
            return HttpResult(
                status_code=response.status,
                body_text=raw.decode("utf-8", errors="replace"),
                headers={key.lower(): value for key, value in response.getheaders()},
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        finally:
            connection.close()


@dataclass(frozen=True)
class ModelListIdentity:
    requested_model: str
    available_model_ids: tuple[str, ...]
    requested_model_present: bool
    owners_by_model: Mapping[str, str]


def parse_model_list_identity(
    spec: ProviderSpecV14, payload: Mapping[str, Any]
) -> ModelListIdentity:
    data = payload.get("data")
    if payload.get("object") != "list" or not isinstance(data, list):
        raise ProviderAdapterError("Model-list response has an unexpected envelope")
    identifiers: list[str] = []
    owners: dict[str, str] = {}
    for item in data:
        if not isinstance(item, dict):
            raise ProviderAdapterError("Model-list entry is not an object")
        identifier = item.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ProviderAdapterError("Model-list entry has no model ID")
        identifiers.append(identifier)
        owner = item.get("owned_by")
        if isinstance(owner, str) and owner:
            owners[identifier] = owner
    if len(identifiers) != len(set(identifiers)):
        raise ProviderAdapterError("Model-list response contains duplicate IDs")
    ordered = tuple(sorted(identifiers))
    return ModelListIdentity(
        requested_model=spec.requested_model,
        available_model_ids=ordered,
        requested_model_present=spec.requested_model in ordered,
        owners_by_model={key: owners[key] for key in sorted(owners)},
    )


def decode_model_list_identity(
    spec: ProviderSpecV14, body_text: str
) -> ModelListIdentity:
    try:
        value = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise ProviderAdapterError("Model-list response is not JSON") from exc
    if not isinstance(value, dict):
        raise ProviderAdapterError("Model-list JSON root is not an object")
    return parse_model_list_identity(spec, value)


__all__ = [
    "HttpsModelListTransport",
    "ModelListIdentity",
    "ModelListTransport",
    "ModelListTransportError",
    "decode_model_list_identity",
    "parse_model_list_identity",
]
