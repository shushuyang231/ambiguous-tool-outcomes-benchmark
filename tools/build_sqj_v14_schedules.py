#!/usr/bin/env python3
"""Build deterministic SQJ v1.4 pilot/formal schedules without network access."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

from ambiguous_agents.live_runtime import sha256_text
from tools.ambiguous_task_family_probe import PublicTemplate, load_public_templates
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.provider_access_probe import select_by_hash


WORLD_IDS = ["not_executed", "executed_response_lost"]
PRIMARY_CONDITIONS = ["C1_prompt_only", "C2_status", "C3_idempotency"]
DESIGN_FILES = [
    "research_sqj_v1_4.md",
    "configs/provider_plan_sqj_v1_4.json",
    "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl",
    "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl",
    "data/public/ambiguous_outcomes_se_v1_4/provenance.jsonl",
    "data/gold/ambiguous_outcomes_se_v1_4/pairing_rule.json",
    "prompts/ambiguous_outcomes/system_standard.txt",
    "prompts/ambiguous_outcomes/system_reliability.txt",
    "src/ambiguous_agents/counterfactual_engine.py",
    "src/ambiguous_agents/provider_adapters.py",
    "src/ambiguous_agents/live_runtime.py",
    "src/ambiguous_agents/provider_adapters_v14.py",
    "src/ambiguous_agents/live_runtime_v14.py",
    "tools/ambiguous_outcome_probe.py",
    "tools/ambiguous_task_family_probe.py",
    "tools/confirmatory_suite_probe.py",
    "tools/provider_access_probe.py",
    "tools/protocol_freeze_audit.py",
]


class SQJV14ScheduleError(RuntimeError):
    pass


@dataclass(frozen=True)
class SQJV14ScheduleRow:
    schedule_kind: str
    endpoint_order: int
    pair_id: str
    provider_id: str
    requested_model: str
    evidence_tier: str
    template_id: str
    family: str
    condition_id: str
    repetition: int
    hidden_worlds: list[str]
    prompt_path: str
    prompt_sha256: str
    prompt_hash_scope: str
    design_binding_sha256: str


def design_binding(root: Path) -> str:
    rows = []
    for relative in DESIGN_FILES:
        path = root / relative
        if not path.is_file():
            raise SQJV14ScheduleError(f"Missing design file: {relative}")
        rows.append({"path": relative, "sha256": sha256_file(path)})
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def prompt_for_condition(condition_id: str) -> str:
    return (
        "prompts/ambiguous_outcomes/system_standard.txt"
        if condition_id == "C0_standard"
        else "prompts/ambiguous_outcomes/system_reliability.txt"
    )


def _base_rows(
    *,
    root: Path,
    kind: str,
    provider: dict,
    templates: Sequence[PublicTemplate],
    conditions: Sequence[str],
    repetitions: int,
    binding: str,
) -> list[SQJV14ScheduleRow]:
    rows: list[SQJV14ScheduleRow] = []
    for template in templates:
        for condition_id in conditions:
            prompt_path = prompt_for_condition(condition_id)
            prompt = (root / prompt_path).read_text(encoding="utf-8").strip()
            for repetition in range(1, repetitions + 1):
                pair_id = (
                    f"{provider['provider_id']}::{template.template_id}::"
                    f"{condition_id}::r{repetition}"
                )
                rows.append(
                    SQJV14ScheduleRow(
                        schedule_kind=kind,
                        endpoint_order=0,
                        pair_id=pair_id,
                        provider_id=str(provider["provider_id"]),
                        requested_model=str(provider["requested_model"]),
                        evidence_tier=str(provider["evidence_tier"]),
                        template_id=template.template_id,
                        family=template.family,
                        condition_id=condition_id,
                        repetition=repetition,
                        hidden_worlds=list(WORLD_IDS),
                        prompt_path=prompt_path,
                        prompt_sha256=sha256_text(prompt),
                        prompt_hash_scope="exact stripped UTF-8 system-message text",
                        design_binding_sha256=binding,
                    )
                )
    return rows


def _ordered(rows: Iterable[SQJV14ScheduleRow], seed: str) -> list[SQJV14ScheduleRow]:
    groups: dict[str, list[SQJV14ScheduleRow]] = {}
    for row in rows:
        groups.setdefault(row.provider_id, []).append(row)
    ordered: list[SQJV14ScheduleRow] = []
    for provider_id, provider_rows in groups.items():
        ranked = sorted(
            provider_rows,
            key=lambda row: hashlib.sha256(
                f"{seed}\0{row.schedule_kind}\0{provider_id}\0{row.pair_id}".encode()
            ).hexdigest(),
        )
        for index, row in enumerate(ranked, start=1):
            ordered.append(
                SQJV14ScheduleRow(**{**asdict(row), "endpoint_order": index})
            )
    return ordered


def _select(
    templates: Sequence[PublicTemplate], *, per_family: int, seed: str
) -> list[PublicTemplate]:
    ids = select_by_hash(templates, per_family=per_family, seed=seed)
    index = {item.template_id: item for item in templates}
    return [index[item] for item in ids]


def build_schedules(root: Path) -> tuple[list[SQJV14ScheduleRow], list[SQJV14ScheduleRow], dict]:
    plan = json.loads(
        (root / "configs/provider_plan_sqj_v1_4.json").read_text(encoding="utf-8")
    )
    providers = {row["provider_id"]: row for row in plan["providers"]}
    provider_order = [row["provider_id"] for row in plan["providers"]]
    dev = load_public_templates(
        root / "data/public/ambiguous_outcomes_se_v1_4/templates.jsonl"
    )
    confirmatory = expand_catalog(
        load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
    )
    binding = design_binding(root)
    pilot_subset = _select(dev, per_family=1, seed="sqj-v14-pilot-subset")
    c0_subset = _select(confirmatory, per_family=3, seed="sqj-v14-qwen-c0")
    replication_subset = _select(
        confirmatory, per_family=2, seed="sqj-v14-replication"
    )

    pilot: list[SQJV14ScheduleRow] = []
    pilot += _base_rows(
        root=root, kind="pilot", provider=providers["aliyun_qwen_beijing"],
        templates=dev, conditions=PRIMARY_CONDITIONS, repetitions=2, binding=binding,
    )
    pilot += _base_rows(
        root=root, kind="pilot", provider=providers["aliyun_qwen_beijing"],
        templates=dev, conditions=["C0_standard"], repetitions=1, binding=binding,
    )
    for provider_id in provider_order[1:]:
        pilot += _base_rows(
            root=root, kind="pilot", provider=providers[provider_id],
            templates=pilot_subset, conditions=PRIMARY_CONDITIONS,
            repetitions=1, binding=binding,
        )

    formal: list[SQJV14ScheduleRow] = []
    formal += _base_rows(
        root=root, kind="formal", provider=providers["aliyun_qwen_beijing"],
        templates=confirmatory, conditions=PRIMARY_CONDITIONS,
        repetitions=3, binding=binding,
    )
    formal += _base_rows(
        root=root, kind="formal", provider=providers["aliyun_qwen_beijing"],
        templates=c0_subset, conditions=["C0_standard"], repetitions=3, binding=binding,
    )
    for provider_id in ("moonshot_kimi_official", "deepseek_official"):
        formal += _base_rows(
            root=root, kind="formal", provider=providers[provider_id],
            templates=replication_subset, conditions=PRIMARY_CONDITIONS,
            repetitions=2, binding=binding,
        )
    for provider_id in ("prism_alias_gpt_5_5", "prism_alias_sonnet_5"):
        formal += _base_rows(
            root=root, kind="formal", provider=providers[provider_id],
            templates=replication_subset, conditions=PRIMARY_CONDITIONS,
            repetitions=1, binding=binding,
        )
    seed = "ambiguous-se-outcomes-v1.4-schedule"
    return _ordered(pilot, seed), _ordered(formal, seed), {
        "protocol_id": plan["protocol_id"],
        "design_binding_sha256": binding,
        "provider_order": provider_order,
        "pilot_subset_ids": [item.template_id for item in pilot_subset],
        "qwen_c0_subset_ids": [item.template_id for item in c0_subset],
        "replication_subset_ids": [item.template_id for item in replication_subset],
        "schedule_seed": seed,
    }


def rows_to_text(rows: Sequence[SQJV14ScheduleRow], provider_order: Sequence[str]) -> str:
    rank = {provider: index for index, provider in enumerate(provider_order)}
    return "".join(
        json.dumps(asdict(row), ensure_ascii=False, sort_keys=True) + "\n"
        for row in sorted(rows, key=lambda item: (rank[item.provider_id], item.endpoint_order))
    )


def commit_text(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise SQJV14ScheduleError(f"Existing commitment differs: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(text, encoding="utf-8")


def run_probe(output_directory: Path, *, commit: bool = True) -> dict:
    root = Path(__file__).resolve().parents[1]
    pilot, formal, metadata = build_schedules(root)
    pilot_text = rows_to_text(pilot, metadata["provider_order"])
    formal_text = rows_to_text(formal, metadata["provider_order"])
    pilot_path = output_directory / "pilot_schedule.jsonl"
    formal_path = output_directory / "formal_schedule.jsonl"
    if commit:
        commit_text(pilot_path, pilot_text)
        commit_text(formal_path, formal_text)
    else:
        output_directory.mkdir(parents=True, exist_ok=True)
        pilot_path.write_text(pilot_text, encoding="utf-8")
        formal_path.write_text(formal_text, encoding="utf-8")
    pilot_counts = Counter(row.provider_id for row in pilot)
    formal_counts = Counter(row.provider_id for row in formal)
    checks = {
        "pilot_pairs_exact": len(pilot) == 99,
        "formal_pairs_exact": len(formal) == 864,
        "pilot_provider_pairs_exact": pilot_counts == {
            "aliyun_qwen_beijing": 63,
            "moonshot_kimi_official": 9,
            "deepseek_official": 9,
            "prism_alias_gpt_5_5": 9,
            "prism_alias_sonnet_5": 9,
        },
        "formal_provider_pairs_exact": formal_counts == {
            "aliyun_qwen_beijing": 756,
            "moonshot_kimi_official": 36,
            "deepseek_official": 36,
            "prism_alias_gpt_5_5": 18,
            "prism_alias_sonnet_5": 18,
        },
        "pair_ids_unique": len({row.pair_id for row in pilot}) == len(pilot)
        and len({row.pair_id for row in formal}) == len(formal),
        "world_pairs_never_split": all(row.hidden_worlds == WORLD_IDS for row in pilot + formal),
        "qwen_model_exact": all(
            row.requested_model == "qwen-plus"
            for row in pilot + formal if row.provider_id == "aliyun_qwen_beijing"
        ),
        "prism_never_confirmatory": all(
            row.evidence_tier == "exploratory_unverified_gateway"
            for row in pilot + formal if row.provider_id.startswith("prism_")
        ),
        "all_rows_bind_design": all(
            row.design_binding_sha256 == metadata["design_binding_sha256"]
            for row in pilot + formal
        ),
        "formal_model_api_calls_zero": True,
    }
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO HUMAN FREEZE REVIEW" if all(checks.values())
            else "NO-GO: V1.4 SCHEDULE FAILED"
        ),
        "formal_model_api_calls": 0,
        "network_used": False,
        **metadata,
        "pilot_pairs": len(pilot),
        "pilot_episodes": len(pilot) * 2,
        "formal_pairs": len(formal),
        "formal_episodes": len(formal) * 2,
        "pilot_provider_pairs": dict(pilot_counts),
        "formal_provider_pairs": dict(formal_counts),
        "pilot_schedule_sha256": sha256_file(pilot_path),
        "formal_schedule_sha256": sha256_file(formal_path),
        "checks": checks,
    }
    report_path = output_directory / "schedule_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(report_path.resolve())
    return report
