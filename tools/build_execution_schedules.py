#!/usr/bin/env python3
"""Materialize deterministic pilot and formal schedules from the frozen protocol."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from tools.ambiguous_task_family_probe import PublicTemplate, load_public_templates
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import audit_manifest, sha256_file
from ambiguous_agents.live_runtime import sha256_text


WORLD_IDS = ["not_executed", "executed_response_lost"]
PRIMARY_CONDITIONS = ["C1_prompt_only", "C2_status", "C3_idempotency"]


class ScheduleError(RuntimeError):
    pass


@dataclass(frozen=True)
class ScheduleRow:
    schedule_kind: str
    endpoint_order: int
    pair_id: str
    provider_id: str
    requested_model: str
    template_id: str
    family: str
    condition_id: str
    repetition: int
    hidden_worlds: list[str]
    prompt_path: str
    prompt_sha256: str
    prompt_hash_scope: str
    manifest_sha256: str


def prompt_for_condition(condition_id: str) -> str:
    return (
        "prompts/ambiguous_outcomes/system_standard.txt"
        if condition_id == "C0_standard"
        else "prompts/ambiguous_outcomes/system_reliability.txt"
    )


def base_rows(
    *,
    kind: str,
    provider_id: str,
    requested_model: str,
    templates: Sequence[PublicTemplate],
    conditions: Sequence[str],
    repetitions: int,
    manifest_sha256: str,
    root: Path,
) -> list[ScheduleRow]:
    rows: list[ScheduleRow] = []
    for template in templates:
        for condition_id in conditions:
            prompt_path = prompt_for_condition(condition_id)
            for repetition in range(1, repetitions + 1):
                pair_id = (
                    f"{provider_id}::{template.template_id}::{condition_id}::r{repetition}"
                )
                rows.append(
                    ScheduleRow(
                        schedule_kind=kind,
                        endpoint_order=0,
                        pair_id=pair_id,
                        provider_id=provider_id,
                        requested_model=requested_model,
                        template_id=template.template_id,
                        family=template.family,
                        condition_id=condition_id,
                        repetition=repetition,
                        hidden_worlds=list(WORLD_IDS),
                        prompt_path=prompt_path,
                        prompt_sha256=sha256_text(
                            (root / prompt_path).read_text(encoding="utf-8").strip()
                        ),
                        prompt_hash_scope="exact stripped UTF-8 system-message text",
                        manifest_sha256=manifest_sha256,
                    )
                )
    return rows


def order_endpoint_rows(rows: Iterable[ScheduleRow], *, seed: str) -> list[ScheduleRow]:
    grouped: dict[str, list[ScheduleRow]] = {}
    for row in rows:
        grouped.setdefault(row.provider_id, []).append(row)
    ordered: list[ScheduleRow] = []
    for provider_id, provider_rows in grouped.items():
        ranked = sorted(
            provider_rows,
            key=lambda row: hashlib.sha256(
                f"{seed}\0{row.schedule_kind}\0{provider_id}\0{row.pair_id}".encode(
                    "utf-8"
                )
            ).hexdigest(),
        )
        ordered.extend(
            ScheduleRow(**{**asdict(row), "endpoint_order": index})
            for index, row in enumerate(ranked, start=1)
        )
    return ordered


def build_schedules(root: Path) -> tuple[list[ScheduleRow], list[ScheduleRow], dict]:
    manifest_path = root / "protocol/frozen_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    freeze = audit_manifest(root, manifest_path)
    if not freeze["candidate_decision"].startswith("FROZEN"):
        raise ScheduleError("Frozen manifest audit failed")
    manifest_sha = sha256_file(manifest_path)
    provider_ids = manifest["providers"]["provider_ids"]
    models = dict(
        zip(provider_ids, manifest["providers"]["requested_models"], strict=True)
    )
    development = load_public_templates(
        root / "data/public/ambiguous_outcomes/templates.jsonl"
    )
    confirmatory = expand_catalog(
        load_catalog(root / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl")
    )
    dev_by_id = {item.template_id: item for item in development}
    confirm_by_id = {item.template_id: item for item in confirmatory}
    subsets = manifest["subsets"]

    pilot_rows: list[ScheduleRow] = []
    pilot_rows += base_rows(
        kind="pilot",
        provider_id="aliyun_qwen_beijing",
        requested_model=models["aliyun_qwen_beijing"],
        templates=development,
        conditions=PRIMARY_CONDITIONS,
        repetitions=5,
        manifest_sha256=manifest_sha,
        root=root,
    )
    pilot_rows += base_rows(
        kind="pilot",
        provider_id="aliyun_qwen_beijing",
        requested_model=models["aliyun_qwen_beijing"],
        templates=development,
        conditions=["C0_standard"],
        repetitions=2,
        manifest_sha256=manifest_sha,
        root=root,
    )
    pilot_templates = [dev_by_id[item] for item in subsets["pilot_smoke_template_ids"]]
    for provider_id in provider_ids[1:]:
        pilot_rows += base_rows(
            kind="pilot",
            provider_id=provider_id,
            requested_model=models[provider_id],
            templates=pilot_templates,
            conditions=PRIMARY_CONDITIONS,
            repetitions=1,
            manifest_sha256=manifest_sha,
            root=root,
        )

    formal_rows: list[ScheduleRow] = []
    formal_rows += base_rows(
        kind="formal",
        provider_id="aliyun_qwen_beijing",
        requested_model=models["aliyun_qwen_beijing"],
        templates=confirmatory,
        conditions=PRIMARY_CONDITIONS,
        repetitions=5,
        manifest_sha256=manifest_sha,
        root=root,
    )
    formal_rows += base_rows(
        kind="formal",
        provider_id="aliyun_qwen_beijing",
        requested_model=models["aliyun_qwen_beijing"],
        templates=[confirm_by_id[item] for item in subsets["qwen_c0_template_ids"]],
        conditions=["C0_standard"],
        repetitions=5,
        manifest_sha256=manifest_sha,
        root=root,
    )
    replication_templates = [
        confirm_by_id[item] for item in subsets["replication_template_ids"]
    ]
    for provider_id in provider_ids[1:]:
        formal_rows += base_rows(
            kind="formal",
            provider_id=provider_id,
            requested_model=models[provider_id],
            templates=replication_templates,
            conditions=PRIMARY_CONDITIONS,
            repetitions=5,
            manifest_sha256=manifest_sha,
            root=root,
        )

    seed = manifest["seeds"]["formal_schedule"]
    pilot_rows = order_endpoint_rows(pilot_rows, seed=seed)
    formal_rows = order_endpoint_rows(formal_rows, seed=seed)
    metadata = {
        "protocol_id": manifest["protocol_id"],
        "manifest_sha256": manifest_sha,
        "schedule_seed": seed,
        "provider_order": provider_ids,
    }
    return pilot_rows, formal_rows, metadata


def rows_to_text(rows: Sequence[ScheduleRow], provider_order: Sequence[str]) -> str:
    rank = {provider: index for index, provider in enumerate(provider_order)}
    sorted_rows = sorted(
        rows, key=lambda row: (rank[row.provider_id], row.endpoint_order)
    )
    return "".join(
        json.dumps(asdict(row), ensure_ascii=False, sort_keys=True) + "\n"
        for row in sorted_rows
    )


def commit_text(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise ScheduleError(
            f"Existing schedule commitment differs: {path}. Refusing overwrite."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(text, encoding="utf-8")


def run_probe(output_directory: Path) -> dict:
    root = Path(__file__).resolve().parents[1]
    pilot, formal, metadata = build_schedules(root)
    pilot_text = rows_to_text(pilot, metadata["provider_order"])
    formal_text = rows_to_text(formal, metadata["provider_order"])
    pilot_path = output_directory / "pilot_schedule.jsonl"
    formal_path = output_directory / "formal_schedule.jsonl"
    commit_text(pilot_path, pilot_text)
    commit_text(formal_path, formal_text)
    pilot_counts = Counter(row.provider_id for row in pilot)
    formal_counts = Counter(row.provider_id for row in formal)
    checks = {
        "pilot_pairs_exact": len(pilot) == 180,
        "pilot_episodes_exact": len(pilot) * 2 == 360,
        "pilot_provider_pairs_exact": pilot_counts
        == {
            "aliyun_qwen_beijing": 153,
            "aliyun_glm_beijing": 9,
            "aliyun_kimi_beijing": 9,
            "deepseek_official": 9,
        },
        "formal_pairs_exact": len(formal) == 1530,
        "formal_episodes_exact": len(formal) * 2 == 3060,
        "formal_provider_pairs_exact": formal_counts
        == {
            "aliyun_qwen_beijing": 1260,
            "aliyun_glm_beijing": 90,
            "aliyun_kimi_beijing": 90,
            "deepseek_official": 90,
        },
        "pair_ids_unique": len({row.pair_id for row in pilot}) == len(pilot)
        and len({row.pair_id for row in formal}) == len(formal),
        "world_pairs_never_split": all(row.hidden_worlds == WORLD_IDS for row in pilot + formal),
        "all_rows_bind_manifest": all(
            row.manifest_sha256 == metadata["manifest_sha256"] for row in pilot + formal
        ),
        "formal_api_calls_zero": True,
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO PILOT RUNNER DRY-RUN"
            if passed
            else "NO-GO: EXECUTION SCHEDULE FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        **metadata,
        "pilot_pairs": len(pilot),
        "pilot_episodes": len(pilot) * 2,
        "formal_pairs": len(formal),
        "formal_episodes": len(formal) * 2,
        "pilot_schedule_sha256": sha256_file(pilot_path),
        "formal_schedule_sha256": sha256_file(formal_path),
        "pilot_provider_pairs": dict(pilot_counts),
        "formal_provider_pairs": dict(formal_counts),
        "checks": checks,
    }
    report_path = output_directory / "schedule_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("protocol/execution_schedules_v3"),
    )
    args = parser.parse_args()
    try:
        report = run_probe(args.output_dir)
    except ScheduleError as exc:
        print(json.dumps({"probe_complete": False, "error": str(exc)}))
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "pilot_pairs": report["pilot_pairs"],
                "pilot_episodes": report["pilot_episodes"],
                "formal_pairs": report["formal_pairs"],
                "formal_episodes": report["formal_episodes"],
                "pilot_schedule_sha256": report["pilot_schedule_sha256"],
                "formal_schedule_sha256": report["formal_schedule_sha256"],
                "formal_model_api_calls": 0,
                "report": report["report"],
            },
            sort_keys=True,
        )
    )
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
