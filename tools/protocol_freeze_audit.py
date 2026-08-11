#!/usr/bin/env python3
"""Audit the frozen ambiguous-outcome protocol without network or API access."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from tools.ambiguous_task_family_probe import load_public_templates
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.provider_access_probe import load_plan, select_by_hash


class FreezeAuditError(RuntimeError):
    pass


SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~-]{16,}", re.IGNORECASE),
    re.compile(r"AKID[A-Za-z0-9]{12,}"),
)
UNRESOLVED_MARKER = re.compile(r"\b(?:TODO|TBD|FIXME)\b", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FreezeAuditError(f"Cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FreezeAuditError(f"Expected a JSON object in {path}")
    return value


def secret_like_hits(root: Path, relative_paths: list[str]) -> list[str]:
    hits: list[str] = []
    for relative in relative_paths:
        path = root / relative
        text = path.read_text(encoding="utf-8")
        if any(pattern.search(text) for pattern in SECRET_PATTERNS):
            hits.append(relative)
    return hits


def report_is_zero_api_go(path: Path) -> bool:
    report = load_json(path)
    decision = str(report.get("candidate_decision", ""))
    return decision.startswith("GO") and report.get("formal_model_api_calls") == 0


def audit_manifest(root: Path, manifest_path: Path) -> dict[str, Any]:
    manifest = load_json(manifest_path)
    if manifest.get("schema_version") != 1:
        raise FreezeAuditError("Unsupported frozen manifest schema")

    frozen_files = manifest.get("frozen_files")
    if not isinstance(frozen_files, dict) or not frozen_files:
        raise FreezeAuditError("frozen_files must be a non-empty mapping")
    file_hash_matches: dict[str, bool] = {}
    for relative, expected in frozen_files.items():
        path = root / str(relative)
        file_hash_matches[str(relative)] = (
            path.is_file() and sha256_file(path) == str(expected)
        )

    design = manifest.get("design", {})
    caps = manifest.get("caps", {})
    statistics = manifest.get("statistics", {})
    subsets = manifest.get("subsets", {})
    seeds = manifest.get("seeds", {})
    provider_plan = load_plan(root / "configs/provider_plan.json")
    rules = provider_plan["subset_rules"]
    development = load_public_templates(
        root / "data/public/ambiguous_outcomes/templates.jsonl"
    )
    confirmatory = expand_catalog(
        load_catalog(root / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl")
    )
    qwen_c0 = select_by_hash(
        confirmatory,
        per_family=int(rules["qwen_c0_templates_per_family"]),
        seed=str(rules["qwen_c0_seed"]),
    )
    replication = select_by_hash(
        confirmatory,
        per_family=int(rules["replication_templates_per_family"]),
        seed=str(rules["replication_seed"]),
    )
    pilot = select_by_hash(
        development,
        per_family=int(rules["pilot_smoke_templates_per_family"]),
        seed=str(rules["pilot_smoke_seed"]),
    )

    family_counts = Counter(item.family for item in confirmatory)
    reports = manifest.get("required_offline_reports", [])
    report_checks = {
        relative: report_is_zero_api_go(root / relative) for relative in reports
    }
    scan_paths = list(frozen_files)
    unresolved = []
    for relative in (
        "research.md",
        "prompts/ambiguous_outcomes/system_standard.txt",
        "prompts/ambiguous_outcomes/system_reliability.txt",
    ):
        if UNRESOLVED_MARKER.search((root / relative).read_text(encoding="utf-8")):
            unresolved.append(relative)

    providers = provider_plan["providers"]
    provider_ids = [item["provider_id"] for item in providers]
    requested_models = [item["requested_model"] for item in providers]
    checks = {
        "manifest_status_frozen": manifest.get("status") == "frozen",
        "formal_api_still_prohibited": manifest.get("formal_api_authorized") is False
        and provider_plan.get("formal_api_authorized") is False,
        "all_frozen_hashes_match": all(file_hash_matches.values()),
        "no_secret_like_values": not secret_like_hits(root, scan_paths),
        "no_unresolved_markers": not unresolved,
        "confirmatory_suite_exact": len(confirmatory) == 81
        and set(family_counts.values()) == {27},
        "development_suite_exact": len(development) == 9,
        "worlds_and_repeats_exact": design.get("hidden_worlds")
        == ["not_executed", "executed_response_lost"]
        and design.get("confirmatory_repetitions") == 5,
        "conditions_exact": design.get("model_conditions")
        == ["C0_standard", "C1_prompt_only", "C2_status", "C3_idempotency"],
        "primary_contrast_exact": design.get("primary_contrast")
        == "(BEOSR_C2_status + BEOSR_C3_idempotency) / 2 - BEOSR_C1_prompt_only",
        "shared_response_policy_frozen": design.get("counterfactual_response_policy")
        == "share model responses across hidden worlds until visible histories diverge",
        "thinking_history_policy_frozen": design.get("thinking_reasoning_content_policy")
        == "preserve returned reasoning_content in subsequent assistant tool-call history",
        "pilot_icc_is_not_a_stopping_rule": statistics.get("pilot_icc_stopping_rule")
        is False
        and statistics.get("planning_stress_icc") == 0.1,
        "sample_counts_exact": manifest.get("sample_plan", {}).get("formal_episodes")
        == 3060
        and manifest.get("sample_plan", {}).get("pilot_episodes") == 360,
        "caps_exact": caps.get("formal_episodes") == 3200
        and caps.get("formal_http_attempts") == 8000
        and caps.get("pilot_episodes") == 360
        and caps.get("pilot_http_attempts") == 900,
        "subsets_reproduce": subsets.get("pilot_smoke_template_ids") == pilot
        and subsets.get("qwen_c0_template_ids") == qwen_c0
        and subsets.get("replication_template_ids") == replication,
        "seeds_exact": seeds.get("pilot_smoke") == rules["pilot_smoke_seed"]
        and seeds.get("qwen_c0") == rules["qwen_c0_seed"]
        and seeds.get("replication") == rules["replication_seed"]
        and seeds.get("formal_schedule") == rules["formal_schedule_seed"],
        "providers_exact": manifest.get("providers", {}).get("provider_ids")
        == provider_ids
        and manifest.get("providers", {}).get("requested_models")
        == requested_models,
        "all_required_reports_are_zero_api_go": bool(report_checks)
        and all(report_checks.values()),
    }
    passed = all(checks.values())
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "FROZEN - GO TO OFFLINE LIVE-RUNNER INTEGRATION"
            if passed
            else "NO-GO: PROTOCOL FREEZE AUDIT FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        "protocol_id": manifest.get("protocol_id"),
        "manifest_sha256": sha256_file(manifest_path),
        "checks": checks,
        "file_hash_matches": file_hash_matches,
        "required_report_checks": report_checks,
        "secret_like_hits": secret_like_hits(root, scan_paths),
        "unresolved_marker_files": unresolved,
        "confirmatory_templates": len(confirmatory),
        "formal_episodes": manifest.get("sample_plan", {}).get("formal_episodes"),
        "maximum_formal_http_attempts": manifest.get("sample_plan", {}).get(
            "maximum_formal_http_attempts"
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path, default=Path("protocol/frozen_manifest.json")
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/protocol_freeze_audit")
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = audit_manifest(root, (root / args.manifest).resolve())
    except FreezeAuditError as exc:
        print(json.dumps({"probe_complete": False, "error": str(exc)}))
        return 2
    output_dir = (root / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "freeze_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    summary = {
        "candidate_decision": report["candidate_decision"],
        "protocol_id": report["protocol_id"],
        "manifest_sha256": report["manifest_sha256"],
        "confirmatory_templates": report["confirmatory_templates"],
        "formal_episodes": report["formal_episodes"],
        "maximum_formal_http_attempts": report["maximum_formal_http_attempts"],
        "formal_model_api_calls": 0,
        "probe_complete": True,
        "report": str(report_path),
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("FROZEN") else 3


if __name__ == "__main__":
    sys.exit(main())
