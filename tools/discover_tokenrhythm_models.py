#!/usr/bin/env python3
"""Credential-safe Token Rhythm model inventory; performs no model inference."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Protocol


POLICY = Path("configs/tokenrhythm_model_discovery_policy_v1_4.json")
DEFAULT_OUTPUT = Path("runs/sqj_v14/tokenrhythm_discovery/model_inventory.json")
CONFIRMATION = "I_APPROVE_TOKENRHYTHM_AUTHENTICATED_MODEL_DIRECTORY_ONLY"
SAFE_MODEL_FIELDS = ("id", "object", "owned_by", "created")
SAFE_RESPONSE_HEADERS = (
    "content-type",
    "date",
    "server",
    "traceid",
    "x-request-id",
    "x-trace-id",
)


class TokenRhythmDiscoveryError(RuntimeError):
    pass


@dataclass(frozen=True)
class DirectoryResponse:
    status_code: int
    body: bytes
    headers: Mapping[str, str]
    latency_ms: float


class DirectoryTransport(Protocol):
    def get(self, *, url: str, authorization: str, timeout_seconds: float) -> DirectoryResponse:
        ...


class UrllibDirectoryTransport:
    def get(self, *, url: str, authorization: str, timeout_seconds: float) -> DirectoryResponse:
        request = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Authorization": authorization,
                "Accept": "application/json",
                "User-Agent": "sqj-v1.4-tokenrhythm-directory/1.0",
            },
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                body = response.read(5_000_001)
                status = int(response.status)
                headers = {key.lower(): value for key, value in response.headers.items()}
        except urllib.error.HTTPError as exc:
            raise TokenRhythmDiscoveryError(
                f"Authenticated directory returned HTTP {exc.code}"
            ) from None
        except urllib.error.URLError as exc:
            raise TokenRhythmDiscoveryError(
                f"Authenticated directory transport failed: {type(exc.reason).__name__}"
            ) from None
        latency_ms = (time.perf_counter() - started) * 1000
        if len(body) > 5_000_000:
            raise TokenRhythmDiscoveryError("Directory response exceeded 5 MB safety limit")
        return DirectoryResponse(status, body, headers, latency_ms)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TokenRhythmDiscoveryError(f"Cannot read discovery policy: {type(exc).__name__}") from exc
    if not isinstance(value, dict):
        raise TokenRhythmDiscoveryError("Discovery policy must be a JSON object")
    return value


def _sanitized_models(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise TokenRhythmDiscoveryError("Directory response lacks an OpenAI-style data list")
    models: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in payload["data"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise TokenRhythmDiscoveryError("Directory contains a model without a string ID")
        model_id = item["id"].strip()
        if not model_id or len(model_id) > 200:
            raise TokenRhythmDiscoveryError("Directory contains an invalid model ID")
        if model_id in seen:
            raise TokenRhythmDiscoveryError(f"Directory repeats model ID: {model_id}")
        seen.add(model_id)
        safe: dict[str, Any] = {}
        for field in SAFE_MODEL_FIELDS:
            value = item.get(field)
            if isinstance(value, (str, int, float, bool)) or value is None:
                safe[field] = value
        models.append(safe)
    return sorted(models, key=lambda item: str(item["id"]))


def discover(
    root: Path,
    *,
    transport: DirectoryTransport,
    environ: Mapping[str, str],
    confirmation: str,
    output_path: Path | None = None,
) -> dict[str, Any]:
    policy = _read_json(root / POLICY)
    if confirmation != CONFIRMATION:
        raise TokenRhythmDiscoveryError("Exact authenticated-directory confirmation is required")
    required = {
        "status": "frozen_before_authenticated_account_inventory",
        "model_list_url": "https://tokenrhythm.studio/v1/models",
        "credential_environment": "TOKENRHYTHM_API_KEY",
        "authenticated_directory_requests_allowed": 1,
        "model_inference_requests_allowed": 0,
    }
    if any(policy.get(key) != value for key, value in required.items()):
        raise TokenRhythmDiscoveryError("Frozen discovery policy does not match the runtime contract")
    credential_name = str(policy["credential_environment"])
    api_key = environ.get(credential_name, "").strip()
    if not api_key:
        raise TokenRhythmDiscoveryError(f"{credential_name} is missing from the process environment")
    response = transport.get(
        url=str(policy["model_list_url"]),
        authorization=f"Bearer {api_key}",
        timeout_seconds=30.0,
    )
    if response.status_code != 200:
        raise TokenRhythmDiscoveryError(
            f"Authenticated directory returned HTTP {response.status_code}"
        )
    raw_sha256 = hashlib.sha256(response.body).hexdigest()
    try:
        payload = json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TokenRhythmDiscoveryError(
            f"Directory response is not UTF-8 JSON: {type(exc).__name__}"
        ) from exc
    models = _sanitized_models(payload)
    if not models:
        raise TokenRhythmDiscoveryError("Authenticated directory returned zero models")
    returned_ids = [str(item["id"]) for item in models]
    fixed_order = list(policy["selection_rule"]["fixed_candidate_order"])
    candidate_availability = [
        {
            "priority": index + 1,
            "model_id": model_id,
            "authenticated_listed": model_id in returned_ids,
        }
        for index, model_id in enumerate(fixed_order)
    ]
    selected = next(
        (item["model_id"] for item in candidate_availability if item["authenticated_listed"]),
        None,
    )
    safe_headers = {
        key: value
        for key, value in response.headers.items()
        if key.lower() in SAFE_RESPONSE_HEADERS
    }
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policy_id": policy["policy_id"],
        "candidate_decision": (
            "ACCOUNT DIRECTORY VERIFIED - FREEZE SELECTED TECHNICAL SMOKE"
            if selected
            else "NO ELIGIBLE FROZEN CANDIDATE - DO NOT INFER"
        ),
        "serving_source": policy["serving_source"],
        "evidence_role": policy["evidence_role"],
        "model_list_url": policy["model_list_url"],
        "authenticated_directory_requests": 1,
        "model_inference_requests": 0,
        "api_key_read_from_process_environment": True,
        "api_key_persisted": False,
        "api_key_hash_persisted": False,
        "raw_directory_response_persisted": False,
        "raw_directory_response_sha256": raw_sha256,
        "http_status": response.status_code,
        "latency_ms": response.latency_ms,
        "safe_response_headers": safe_headers,
        "authenticated_model_count": len(models),
        "models": models,
        "candidate_availability": candidate_availability,
        "provisionally_selected_model": selected,
        "formal_inference_authorized": False,
        "identity_limit": "Authenticated gateway listing proves only an account-visible Token Rhythm model ID, not official upstream weights.",
    }
    serialized = json.dumps(report, ensure_ascii=False, sort_keys=True)
    if api_key in serialized:
        raise TokenRhythmDiscoveryError("Credential persistence invariant failed")
    output = output_path or root / DEFAULT_OUTPUT
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(output)
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = discover(
            root,
            transport=UrllibDirectoryTransport(),
            environ=os.environ,
            confirmation=args.confirm,
            output_path=args.output,
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "TOKENRHYTHM DIRECTORY QUERY FAILED",
                    "authenticated_directory_requests_at_most": 1,
                    "model_inference_requests": 0,
                    "api_key_persisted": False,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        "candidate_decision": report["candidate_decision"],
        "authenticated_model_count": report["authenticated_model_count"],
        "candidate_availability": report["candidate_availability"],
        "provisionally_selected_model": report["provisionally_selected_model"],
        "authenticated_directory_requests": 1,
        "model_inference_requests": 0,
        "api_key_persisted": False,
        "report": report["report"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["provisionally_selected_model"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
