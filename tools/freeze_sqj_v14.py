#!/usr/bin/env python3
"""Create the immutable SQJ v1.4 protocol manifest after explicit review."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.build_sqj_v14_schedules import DESIGN_FILES, run_probe as run_schedule_probe
from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_HAVE_REVIEWED_SQJ_V1_4_AND_FREEZE_IT"
FROZEN_MANIFEST = Path("protocol/frozen_manifest_sqj_v1_4.json")
SCHEDULE_DIRECTORY = Path("protocol/execution_schedules_sqj_v1_4")
ADDITIONAL_FROZEN_FILES = [
    "tools/build_sqj_v14_schedules.py",
    "tools/sqj_v14_runner_integration_probe.py",
    "tools/sqj_v14_design_probe.py",
    "scripts/25_verify_sqj_v14_design.ps1",
    "scripts/26_verify_sqj_v14_runner_offline.ps1",
    "tools/freeze_sqj_v14.py",
    "tools/audit_sqj_v14_freeze.py",
    "scripts/27_freeze_sqj_v14_protocol.ps1",
    "protocol/gates/phase25_sqj_v14_design_gate.md",
    "protocol/gates/phase26_acceptance_risk_assessment.md",
    "protocol/gates/phase27_sqj_v14_runner_and_freeze.md",
]


class SQJV14FreezeError(RuntimeError):
    pass


def _load_report(path: Path, required_prefix: str) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not str(value.get("candidate_decision", "")).startswith(required_prefix):
        raise SQJV14FreezeError(f"Required passing report is missing: {path}")
    if value.get("model_api_calls", value.get("formal_model_api_calls")) != 0:
        raise SQJV14FreezeError(f"Pre-freeze report is not zero-call: {path}")
    return value


def freeze(root: Path, confirmation: str) -> dict:
    if confirmation != CONFIRMATION:
        raise SQJV14FreezeError("Exact human freeze confirmation was not supplied")
    manifest_path = root / FROZEN_MANIFEST
    if manifest_path.exists():
        raise SQJV14FreezeError(
            "Frozen v1.4 manifest already exists; refusing to overwrite it"
        )
    design = _load_report(
        root / "runs/sqj_v14_design_probe/design_report.json", "GO"
    )
    integration = _load_report(
        root / "runs/sqj_v14_runner_integration/integration_report.json", "GO"
    )
    current_hashes = {
        "research_sha256": sha256_file(root / "research_sqj_v1_4.md"),
        "development_templates_sha256": sha256_file(
            root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
        ),
        "confirmatory_catalog_sha256": sha256_file(
            root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl"
        ),
        "provenance_sha256": sha256_file(
            root / "data/public/ambiguous_outcomes_se_v1_4/provenance.jsonl"
        ),
        "gold_pairing_rule_sha256": sha256_file(
            root / "data/gold/ambiguous_outcomes_se_v1_4/pairing_rule.json"
        ),
        "provider_plan_sha256": sha256_file(
            root / "configs/provider_plan_sqj_v1_4.json"
        ),
    }
    if design.get("source_hashes") != current_hashes:
        raise SQJV14FreezeError("Design files changed after the passing design report")
    schedule = run_schedule_probe(root / SCHEDULE_DIRECTORY, commit=True)
    if not schedule["candidate_decision"].startswith("GO"):
        raise SQJV14FreezeError("Deterministic schedule gate failed")
    if schedule["design_binding_sha256"] != integration.get("design_binding_sha256"):
        raise SQJV14FreezeError("Integration report is not bound to the current design")

    frozen_paths = list(dict.fromkeys(DESIGN_FILES + ADDITIONAL_FROZEN_FILES + [
        str(SCHEDULE_DIRECTORY / "pilot_schedule.jsonl").replace("\\", "/"),
        str(SCHEDULE_DIRECTORY / "formal_schedule.jsonl").replace("\\", "/"),
        str(SCHEDULE_DIRECTORY / "schedule_report.json").replace("\\", "/"),
    ]))
    frozen_files = {relative: sha256_file(root / relative) for relative in frozen_paths}
    plan = json.loads(
        (root / "configs/provider_plan_sqj_v1_4.json").read_text(encoding="utf-8")
    )
    manifest = {
        "schema_version": 1,
        "protocol_id": "ambiguous-se-outcomes-v1.4",
        "title": "Did It Commit? Recovery Safety of LLM Agents in Software-Engineering Workflows",
        "status": "frozen",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "formal_api_authorized": False,
        "pilot_api_authorized": False,
        "authenticated_smoke_is_confirmatory_evidence": False,
        "human_confirmation": confirmation,
        "design_binding_sha256": schedule["design_binding_sha256"],
        "sample_plan": plan["sample_plan"],
        "provider_ids": [row["provider_id"] for row in plan["providers"]],
        "requested_models": [row["requested_model"] for row in plan["providers"]],
        "evidence_tiers": {
            row["provider_id"]: row["evidence_tier"] for row in plan["providers"]
        },
        "pilot_schedule_sha256": schedule["pilot_schedule_sha256"],
        "formal_schedule_sha256": schedule["formal_schedule_sha256"],
        "pilot_subset_ids": schedule["pilot_subset_ids"],
        "qwen_c0_subset_ids": schedule["qwen_c0_subset_ids"],
        "replication_subset_ids": schedule["replication_subset_ids"],
        "required_pre_freeze_reports": {
            "runs/sqj_v14_design_probe/design_report.json": sha256_file(
                root / "runs/sqj_v14_design_probe/design_report.json"
            ),
            "runs/sqj_v14_runner_integration/integration_report.json": sha256_file(
                root / "runs/sqj_v14_runner_integration/integration_report.json"
            ),
        },
        "frozen_files": frozen_files,
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        manifest = freeze(root, args.confirm)
    except (OSError, ValueError, SQJV14FreezeError) as exc:
        print(json.dumps({"probe_complete": False, "model_api_calls": 0, "error": str(exc)}))
        return 2
    path = root / FROZEN_MANIFEST
    print(json.dumps({
        "candidate_decision": "FROZEN - GO TO AUTHENTICATED SMOKE IMPLEMENTATION",
        "protocol_id": manifest["protocol_id"],
        "pilot_pairs": manifest["sample_plan"]["pilot_pairs"],
        "formal_pairs": manifest["sample_plan"]["formal_pairs"],
        "qwen_requested_model": manifest["requested_models"][0],
        "manifest_sha256": sha256_file(path),
        "model_api_calls": 0,
        "manifest": str(path.resolve()),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
