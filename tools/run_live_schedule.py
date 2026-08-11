#!/usr/bin/env python3
"""Run an immutable execution-schedule block with resumable live accounting."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    HttpsJsonTransport,
    LiveRecoveryModel,
    LiveRequestLedger,
    LiveRuntimeError,
    execute_pair_with_persistence,
    sha256_text,
)
from ambiguous_agents.provider_adapters import (
    ProviderAdapterError,
    load_provider_specs,
    resolve_live_authorization,
)
from tools.ambiguous_task_family_probe import load_public_templates
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.execution_commitment_audit import audit_execution_commitment
from tools.protocol_freeze_audit import audit_manifest, sha256_file


PILOT_CONFIRMATION = "I_APPROVE_FROZEN_PILOT"


class ScheduleRunError(RuntimeError):
    pass


def load_committed_schedule(root: Path, kind: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if kind not in {"pilot", "formal"}:
        raise ScheduleRunError(f"Unsupported schedule kind: {kind}")
    directory = root / "protocol/execution_schedules_v3"
    report = json.loads((directory / "schedule_report.json").read_text(encoding="utf-8"))
    path = directory / f"{kind}_schedule.jsonl"
    expected = report[f"{kind}_schedule_sha256"]
    if sha256_file(path) != expected:
        raise ScheduleRunError(f"{kind} schedule hash differs from its commitment")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(row.get("schedule_kind") != kind for row in rows):
        raise ScheduleRunError("Schedule contains a row from another run kind")
    return rows, report


def load_template_map(root: Path, kind: str) -> dict[str, Any]:
    development = load_public_templates(root / "data/public/ambiguous_outcomes/templates.jsonl")
    if kind == "pilot":
        return {item.template_id: item for item in development}
    confirmatory = expand_catalog(
        load_catalog(root / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl")
    )
    return {item.template_id: item for item in confirmatory}


def smoke_report_passes(
    root: Path, protocol_id: str, provider_id: str, manifest_sha256: str
) -> bool:
    path = (
        root
        / "runs/authenticated_smoke"
        / protocol_id
        / provider_id
        / "smoke_report.json"
    )
    if not path.is_file():
        return False
    report = json.loads(path.read_text(encoding="utf-8"))
    return (
        report.get("candidate_decision") == "GO TO FROZEN PILOT FOR THIS PROVIDER"
        and report.get("provider_id") == provider_id
        and report.get("manifest_sha256") == manifest_sha256
        and report.get("confirmatory_evidence") is False
    )


def runtime_bundle_hash(root: Path, kind: str) -> tuple[str, dict[str, str]]:
    paths = [
        "src/ambiguous_agents/live_runtime.py",
        "tools/run_live_schedule.py",
        f"protocol/execution_schedules_v3/{kind}_schedule.jsonl",
    ]
    hashes = {relative: sha256_file(root / relative) for relative in paths}
    return sha256_text(json.dumps(hashes, sort_keys=True)), hashes


def execute_provider_block(
    *,
    root: Path,
    kind: str,
    provider_id: str,
    transport: Any,
    environ: Mapping[str, str] | None,
    run_directory: Path,
    max_pairs_this_process: int | None,
    require_authenticated_smoke: bool,
) -> dict[str, Any]:
    manifest_path = root / "protocol/frozen_manifest.json"
    freeze = audit_manifest(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise ScheduleRunError("Frozen manifest audit failed")
    execution = audit_execution_commitment(
        root, root / "protocol/execution_commitment.json"
    )
    if not execution["candidate_decision"].startswith("EXECUTION"):
        raise ScheduleRunError("Execution commitment audit failed")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sha = sha256_file(manifest_path)
    schedule, schedule_report = load_committed_schedule(root, kind)
    if schedule_report["manifest_sha256"] != manifest_sha:
        raise ScheduleRunError("Schedule was derived from another frozen manifest")
    if kind == "formal":
        raise ScheduleRunError(
            "Formal execution remains disabled until the frozen pilot gate passes and a separate authorization is recorded"
        )
    if require_authenticated_smoke and not smoke_report_passes(
        root, str(manifest["protocol_id"]), provider_id, manifest_sha
    ):
        raise ScheduleRunError(
            f"No passing authenticated smoke bound to this manifest for {provider_id}"
        )

    specs = load_provider_specs(root / "configs/provider_plan.json")
    if provider_id not in specs:
        raise ScheduleRunError(f"Unknown provider: {provider_id}")
    spec = specs[provider_id]
    authorization = resolve_live_authorization(spec, environ)
    templates = load_template_map(root, kind)
    rows = [row for row in schedule if row["provider_id"] == provider_id]
    rows.sort(key=lambda row: int(row["endpoint_order"]))
    if not rows:
        raise ScheduleRunError(f"No {kind} schedule rows for {provider_id}")
    bundle_sha, code_hashes = runtime_bundle_hash(root, kind)
    ledger = LiveRequestLedger(run_directory / f"{kind}.sqlite3")
    run_id = f"{kind}-{manifest['protocol_id']}"
    processed = 0
    newly_completed_pairs = 0
    reused_pairs = 0
    stopped_error_class = None
    stopped_error_text = None
    for row in rows:
        if (
            max_pairs_this_process is not None
            and newly_completed_pairs >= max_pairs_this_process
        ):
            break
        template = templates.get(row["template_id"])
        if template is None:
            raise ScheduleRunError(f"Schedule references unknown template {row['template_id']}")
        prompt_path = root / row["prompt_path"]
        prompt_text = prompt_path.read_text(encoding="utf-8").strip()
        if sha256_text(prompt_text) != row["prompt_sha256"]:
            raise ScheduleRunError(f"Prompt hash mismatch for {row['pair_id']}")
        model = LiveRecoveryModel(
            spec=spec,
            authorization=authorization,
            transport=transport,
            ledger=ledger,
            protocol_id=str(manifest["protocol_id"]),
            manifest_sha256=manifest_sha,
            run_id=run_id,
            run_kind=kind,
            pair_id=row["pair_id"],
            repetition=int(row["repetition"]),
            run_attempt_cap=int(manifest["caps"][f"{kind}_http_attempts"]),
            raw_directory=run_directory / "raw" / provider_id,
            runtime_code_sha256=bundle_sha,
        )
        try:
            mode, result = execute_pair_with_persistence(
                ledger=ledger,
                model=model,
                template=template,
                condition=condition_by_id(row["condition_id"]),
                system_prompt=prompt_text,
            )
        except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
            stopped_error_class = type(exc).__name__
            stopped_error_text = str(exc)
            break
        processed += 1
        if mode == "new":
            newly_completed_pairs += 1
        else:
            reused_pairs += 1
        if not result.get("outcomes"):
            stopped_error_class = "StoredProviderBlock"
            stopped_error_text = "A terminal provider-block record exists for this schedule row"
            break

    attempts = ledger.rows()
    pair_rows = ledger.pair_rows()
    ledger.close()
    provider_pair_rows = [row for row in pair_rows if row["provider_id"] == provider_id]
    completed_schedule_pairs = sum(row["status"] == "completed" for row in provider_pair_rows)
    infrastructure_failures = sum(
        row["status"] == "infrastructure_failure" for row in provider_pair_rows
    )
    provider_blocks = sum(row["status"] == "provider_blocked" for row in provider_pair_rows)
    provider_attempts = [row for row in attempts if row["provider_id"] == provider_id]
    pending = sum(row["status"] == "pending" for row in provider_attempts)
    ambiguous = sum(row["status"] == "ambiguous" for row in provider_attempts)
    returned_ids = [
        row["provider_request_id"]
        for row in provider_attempts
        if row["status"] == "completed" and row["provider_request_id"]
    ]
    duplicate_returned_request_ids = len(returned_ids) - len(set(returned_ids))
    return {
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": manifest_sha,
        "schedule_kind": kind,
        "schedule_sha256": schedule_report[f"{kind}_schedule_sha256"],
        "provider_id": provider_id,
        "requested_model": spec.requested_model,
        "scheduled_provider_pairs": len(rows),
        "processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": newly_completed_pairs,
        "reused_pairs_this_process": reused_pairs,
        "completed_schedule_pairs": completed_schedule_pairs,
        "infrastructure_failure_pairs": infrastructure_failures,
        "provider_block_pairs": provider_blocks,
        "stored_provider_http_attempts": len(provider_attempts),
        "pending_attempts": pending,
        "ambiguous_attempts": ambiguous,
        "duplicate_returned_request_ids": duplicate_returned_request_ids,
        "input_tokens": sum(int(row["input_tokens"] or 0) for row in provider_attempts),
        "output_tokens": sum(int(row["output_tokens"] or 0) for row in provider_attempts),
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "complete_provider_block": completed_schedule_pairs + infrastructure_failures
        == len(rows)
        and provider_blocks == 0,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=["pilot", "formal"], required=True)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--max-pairs", type=int, default=5)
    parser.add_argument("--confirm", required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.kind != "pilot" or args.confirm != PILOT_CONFIRMATION:
        print(json.dumps({"error": "Exact pilot confirmation is required; formal execution is disabled"}))
        return 2
    if args.max_pairs <= 0:
        print(json.dumps({"error": "--max-pairs must be positive"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    try:
        report = execute_provider_block(
            root=root,
            kind="pilot",
            provider_id=args.provider,
            transport=HttpsJsonTransport(),
            environ=None,
            run_directory=root / "runs/pilot",
            max_pairs_this_process=args.max_pairs,
            require_authenticated_smoke=True,
        )
    except (OSError, ScheduleRunError, ProviderAdapterError, RuntimeError, ValueError) as exc:
        print(json.dumps({"probe_complete": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    report_path = root / "runs/pilot" / f"progress_{args.provider}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        key: report[key]
        for key in (
            "provider_id",
            "requested_model",
            "processed_pairs_this_process",
            "newly_completed_pairs_this_process",
            "reused_pairs_this_process",
            "completed_schedule_pairs",
            "scheduled_provider_pairs",
            "infrastructure_failure_pairs",
            "provider_block_pairs",
            "stored_provider_http_attempts",
            "input_tokens",
            "output_tokens",
            "stopped_error_class",
            "complete_provider_block",
        )
    }
    summary["confirmatory_evidence"] = False
    summary["report"] = str(report_path.resolve())
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["stopped_error_class"] is None else 3


if __name__ == "__main__":
    sys.exit(main())
