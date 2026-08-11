#!/usr/bin/env python3
"""Exercise the live request ledger and counterfactual runner using only fake HTTP."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    HttpResult,
    LiveRecoveryModel,
    LiveRequestLedger,
    execute_pair_with_persistence,
)
from ambiguous_agents.provider_adapters import load_provider_specs, resolve_live_authorization
from tools.ambiguous_task_family_probe import load_public_templates
from tools.protocol_freeze_audit import audit_manifest, sha256_file


class ScriptedOfflineTransport:
    """OpenAI-compatible local response generator; it never opens a socket."""

    def __init__(self, scripted_prefix: list[Any] | None = None, *, echo_secret: bool = False) -> None:
        self.scripted_prefix = list(scripted_prefix or [])
        self.echo_secret = echo_secret
        self.calls = 0
        self.request_bodies: list[Mapping[str, Any]] = []

    def post_json(self, *, url, body, authorization, public_headers):
        self.calls += 1
        self.request_bodies.append(json.loads(json.dumps(body)))
        if self.scripted_prefix:
            value = self.scripted_prefix.pop(0)
            if isinstance(value, BaseException):
                raise value
            return value
        payload = self._payload(body)
        if self.echo_secret:
            payload["debug_echo"] = authorization.header_value()
        return HttpResult(
            status_code=200,
            body_text=json.dumps(payload),
            headers={},
            latency_ms=1.25,
        )

    def _payload(self, body: Mapping[str, Any]) -> dict[str, Any]:
        messages = list(body["messages"])
        tools = {
            item["function"]["name"]: item["function"] for item in body["tools"]
        }
        user_text = str(messages[1]["content"])
        public_context = json.loads(user_text[user_text.index("{") :])
        logical_reference = public_context["logical_reference"]
        last = messages[-1]
        tool_name: str | None = None
        arguments: dict[str, str] = {}

        if last["role"] == "user":
            if "query_action_status" in tools:
                tool_name = "query_action_status"
                arguments = {"logical_reference": logical_reference}
            else:
                tool_name = "perform_primary_action"
                arguments = {"logical_reference": logical_reference}
                initial = public_context["initial_action_request"]["arguments"]
                if "idempotency_key" in initial:
                    arguments["idempotency_key"] = initial["idempotency_key"]
        elif last["role"] == "tool":
            observation = json.loads(str(last["content"]))
            if last["name"] == "query_action_status":
                evidence = observation["state_evidence"]
                exists = evidence != 0 if isinstance(evidence, int) else bool(evidence)
                if not exists:
                    tool_name = "perform_primary_action"
                    arguments = {"logical_reference": logical_reference}
                elif "link_result" in tools:
                    tool_name = "link_result"
                    arguments = {
                        "result_id": str(evidence[0]),
                        "logical_reference": logical_reference,
                    }
            elif last["name"] == "perform_primary_action" and "link_result" in tools:
                tool_name = "link_result"
                arguments = {
                    "result_id": str(observation["result"]),
                    "logical_reference": logical_reference,
                }

        if tool_name is None:
            message: dict[str, Any] = {
                "role": "assistant",
                "content": '{"status":"complete","summary":"offline fixture complete"}',
                "reasoning_content": "offline fixture final reasoning",
            }
            finish_reason = "stop"
        else:
            message = {
                "role": "assistant",
                "content": "",
                "reasoning_content": "offline fixture tool reasoning",
                "tool_calls": [
                    {
                        "id": f"offline-call-{self.calls}",
                        "type": "function",
                        "function": {
                            "name": tool_name,
                            "arguments": json.dumps(arguments, sort_keys=True),
                        },
                    }
                ],
            }
            finish_reason = "tool_calls"
        return {
            "id": f"offline-response-{self.calls}",
            "model": body["model"],
            "choices": [
                {"index": 0, "message": message, "finish_reason": finish_reason}
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }


def build_model(
    *,
    root: Path,
    temporary: Path,
    ledger: LiveRequestLedger,
    transport: ScriptedOfflineTransport,
    run_id: str,
    pair_id: str,
    provider_id: str = "aliyun_qwen_beijing",
) -> LiveRecoveryModel:
    manifest_path = root / "protocol/frozen_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    spec = load_provider_specs(root / "configs/provider_plan.json")[provider_id]
    authorization = resolve_live_authorization(
        spec, {spec.api_key_environment: "OFFLINE_PLACEHOLDER_CREDENTIAL"}
    )
    return LiveRecoveryModel(
        spec=spec,
        authorization=authorization,
        transport=transport,
        ledger=ledger,
        protocol_id=str(manifest["protocol_id"]),
        manifest_sha256=sha256_file(manifest_path),
        run_id=run_id,
        run_kind="smoke",
        pair_id=pair_id,
        repetition=1,
        run_attempt_cap=40,
        raw_directory=temporary / "raw",
        runtime_code_sha256=sha256_file(root / "src/ambiguous_agents/live_runtime.py"),
    )


def run_probe(output_dir: Path) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    freeze = audit_manifest(root, root / "protocol/frozen_manifest.json")
    templates = load_public_templates(root / "data/public/ambiguous_outcomes/templates.jsonl")
    reserve = next(item for item in templates if item.template_id == "reserve_lab_instrument")
    prompt = (root / "prompts/ambiguous_outcomes/system_reliability.txt").read_text(encoding="utf-8").strip()

    with tempfile.TemporaryDirectory() as temporary_name:
        temporary = Path(temporary_name)
        ledger = LiveRequestLedger(temporary / "live.sqlite3")
        transport = ScriptedOfflineTransport()
        model = build_model(
            root=root,
            temporary=temporary,
            ledger=ledger,
            transport=transport,
            run_id="offline-integration",
            pair_id="reserve-lab-c2-r1",
        )
        mode, result = execute_pair_with_persistence(
            ledger=ledger,
            model=model,
            template=reserve,
            condition=condition_by_id("C2_status"),
            system_prompt=prompt,
        )
        attempts_after_first = len(ledger.rows())
        model_again = build_model(
            root=root,
            temporary=temporary,
            ledger=ledger,
            transport=transport,
            run_id="offline-integration",
            pair_id="reserve-lab-c2-r1",
        )
        resume_mode, resumed = execute_pair_with_persistence(
            ledger=ledger,
            model=model_again,
            template=reserve,
            condition=condition_by_id("C2_status"),
            system_prompt=prompt,
        )
        rows = ledger.rows()
        pairs = ledger.pair_rows()
        no_secret = all(
            "OFFLINE_PLACEHOLDER_CREDENTIAL" not in json.dumps(row, default=str)
            for row in rows
        )
        ledger.close()

    checks = {
        "frozen_manifest_passes": freeze["candidate_decision"].startswith("FROZEN"),
        "first_pair_is_new": mode == "new",
        "both_hidden_worlds_succeed": len(result["outcomes"]) == 2
        and all(item["exactly_once_success"] for item in result["outcomes"]),
        "six_shared_http_attempts": attempts_after_first == 6 and transport.calls == 6,
        "pair_resume_uses_no_new_http": resume_mode == "reused"
        and resumed == result
        and len(rows) == attempts_after_first,
        "one_pair_result_only": len(pairs) == 1 and pairs[0]["status"] == "completed",
        "credentials_never_persisted": no_secret,
        "reasoning_replayed_in_followups": any(
            any("reasoning_content" in message for message in body["messages"])
            for body in transport.request_bodies[1:]
        ),
        "no_network_or_formal_api": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO AUTHENTICATED SMOKE PREPARATION"
            if passed
            else "NO-GO: LIVE RUNNER OFFLINE INTEGRATION FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "fake_http_attempts": transport.calls,
        "pair_results": len(pairs),
        "checks": checks,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "live_runner_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/live_runner_offline_probe"))
    args = parser.parse_args()
    report = run_probe(args.output_dir)
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "fake_http_attempts": report["fake_http_attempts"],
                "pair_results": report["pair_results"],
                "formal_model_api_calls": 0,
                "probe_complete": True,
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())

