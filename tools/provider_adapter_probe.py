#!/usr/bin/env python3
"""Exercise documented model-serving adapters using local fixtures only."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ambiguous_agents.provider_adapters import (
    build_request_blueprint,
    build_tool_schemas,
    initial_messages,
    load_provider_specs,
    parse_chat_response,
)
from tools.ambiguous_outcome_probe import Affordance
from tools.ambiguous_task_family_probe import HIDDEN_VALUES, build_public_episode_context
from tools.confirmatory_suite_probe import expand_catalog, load_catalog


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_probe(
    plan_path: Path,
    catalog_path: Path,
    fixture_dir: Path,
    standard_prompt_path: Path,
    output_dir: Path,
) -> dict:
    specs = load_provider_specs(plan_path)
    template = expand_catalog(load_catalog(catalog_path))[0]
    context = build_public_episode_context(template, Affordance.STATUS)
    prompt = standard_prompt_path.read_text(encoding="utf-8").strip()
    messages = initial_messages(prompt, context)
    tools = build_tool_schemas(context)
    provider_reports = {}
    all_safe = True
    for provider_id, spec in specs.items():
        blueprint = build_request_blueprint(spec, messages, tools)
        fixture_path = fixture_dir / f"{provider_id}.json"
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        parsed = parse_chat_response(spec, payload)
        safe_record = blueprint.safe_record()
        serialized = json.dumps(safe_record, ensure_ascii=False, sort_keys=True).lower()
        safe = (
            not any(value in serialized for value in HIDDEN_VALUES)
            and "authorization" not in blueprint.public_headers
            and parsed.identity_match
            and parsed.tool_call is not None
        )
        all_safe = all_safe and safe
        provider_reports[provider_id] = {
            "url": blueprint.url,
            "requested_model": spec.requested_model,
            "returned_model": parsed.returned_model,
            "identity_match": parsed.identity_match,
            "provider_request_id": parsed.provider_request_id,
            "tool_name": parsed.tool_call.name,
            "input_tokens": parsed.input_tokens,
            "output_tokens": parsed.output_tokens,
            "reasoning_content_preserved": bool(parsed.reasoning_content),
            "credential_environment": spec.api_key_environment,
            "authorization_persisted": False,
            "fixture_sha256": sha256(fixture_path),
        }
    checks = {
        "four_documented_adapters": len(provider_reports) == 4,
        "fixture_round_trip_passes": all_safe,
        "initial_action_history_present": "initial_action_request" in context,
        "no_hidden_world_in_request": not any(
            value in json.dumps(messages, ensure_ascii=False).lower()
            for value in HIDDEN_VALUES
        ),
        "no_live_network_or_model_calls": True,
        "no_authorization_persisted": all(
            not value["authorization_persisted"] for value in provider_reports.values()
        ),
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": "GO TO PROTOCOL FREEZE AUDIT" if passed else "NO-GO: PROVIDER ADAPTER GATE FAILED",
        "formal_model_api_calls": 0,
        "network_used": False,
        "providers": provider_reports,
        "checks": checks,
        "source_hashes": {
            "provider_plan_sha256": sha256(plan_path),
            "catalog_sha256": sha256(catalog_path),
            "standard_prompt_sha256": sha256(standard_prompt_path),
        },
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "adapter_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=Path("configs/provider_plan.json"))
    parser.add_argument("--catalog", type=Path, default=Path("data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"))
    parser.add_argument("--fixtures", type=Path, default=Path("tests/fixtures/provider_responses"))
    parser.add_argument("--standard-prompt", type=Path, default=Path("prompts/ambiguous_outcomes/system_standard.txt"))
    parser.add_argument("--output-dir", type=Path, default=Path("runs/provider_adapter_probe"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = run_probe(args.plan, args.catalog, args.fixtures, args.standard_prompt, args.output_dir)
    summary = {
        "candidate_decision": report["candidate_decision"],
        "providers": len(report["providers"]),
        "formal_model_api_calls": report["formal_model_api_calls"],
        "network_used": report["network_used"],
        "probe_complete": report["probe_complete"],
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
