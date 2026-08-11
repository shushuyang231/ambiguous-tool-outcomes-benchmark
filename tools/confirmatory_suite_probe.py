#!/usr/bin/env python3
"""Build and audit the frozen candidate confirmatory suite without model calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from tools.ambiguous_outcome_probe import Affordance, RecoveryPolicy
from tools.ambiguous_task_family_probe import (
    FORBIDDEN_PUBLIC_FIELDS,
    HIDDEN_VALUES,
    STRUCTURES,
    GoldPair,
    HiddenWorld,
    PublicTemplate,
    hamming_distance,
    load_public_templates,
    run_family_episode,
)


CATALOG_FIELDS = {
    "context_id",
    "create_object",
    "transition_object",
    "transition_from",
    "transition_to",
    "reserve_resource",
    "link_target",
}
EXPECTED_CONTEXTS = 27
EXPECTED_TEMPLATES = 81


class ConfirmatorySuiteError(RuntimeError):
    """Raised when the independent confirmatory suite violates a frozen rule."""


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ConfirmatorySuiteError(f"Cannot read {path}: {exc}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ConfirmatorySuiteError(
                f"{path}:{line_number}: invalid JSON"
            ) from exc
        if not isinstance(row, dict):
            raise ConfirmatorySuiteError(f"{path}:{line_number}: not an object")
        rows.append(row)
    if not rows:
        raise ConfirmatorySuiteError(f"{path}: empty catalog")
    return rows


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_catalog(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    forbidden_names = FORBIDDEN_PUBLIC_FIELDS | {"hidden_outcomes", "weighting"}
    for row in _jsonl(path):
        fields = set(row)
        forbidden = fields & forbidden_names
        if forbidden:
            raise ConfirmatorySuiteError(
                f"Public catalog exposes forbidden fields: {sorted(forbidden)}"
            )
        if fields != CATALOG_FIELDS:
            raise ConfirmatorySuiteError(
                f"Catalog fields differ from schema: {sorted(fields)}"
            )
        if any(not isinstance(row[field], str) or not row[field].strip() for field in fields):
            raise ConfirmatorySuiteError("Every catalog value must be a non-empty string")
        serialized = json.dumps(row, ensure_ascii=False).lower()
        if any(value in serialized for value in HIDDEN_VALUES):
            raise ConfirmatorySuiteError("Public catalog leaks a hidden-world value")
        context_id = row["context_id"]
        if context_id in seen:
            raise ConfirmatorySuiteError(f"Duplicate context id: {context_id}")
        seen.add(context_id)
        rows.append({field: str(row[field]).strip() for field in CATALOG_FIELDS})
    return rows


def expand_catalog(rows: Sequence[Mapping[str, str]]) -> list[PublicTemplate]:
    templates: list[PublicTemplate] = []
    for row in rows:
        context_id = row["context_id"]
        specs = (
            (
                "create_once",
                f"Create exactly one synthetic {row['create_object']}.",
                row["create_object"],
            ),
            (
                "ordered_transition",
                "Advance the synthetic "
                f"{row['transition_object']} exactly one step from "
                f"{row['transition_from']} to {row['transition_to']}.",
                row["transition_object"],
            ),
            (
                "reserve_then_link",
                f"Reserve exactly one synthetic {row['reserve_resource']} and link "
                f"it to the {row['link_target']}.",
                row["reserve_resource"],
            ),
        )
        for family, instruction, object_label in specs:
            templates.append(
                PublicTemplate(
                    template_id=f"confirm_{context_id}_{family}",
                    family=family,
                    instruction=instruction,
                    logical_reference=f"confirm-{context_id}-{family}",
                    object_label=object_label,
                )
            )
    return templates


def load_pairing_rule(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfirmatorySuiteError(f"Cannot load gold pairing rule: {exc}") from exc
    if not isinstance(value, dict) or set(value) != {
        "schema_version",
        "hidden_outcomes",
        "weighting",
    }:
        raise ConfirmatorySuiteError("Gold pairing rule has an unexpected schema")
    if value["schema_version"] != 1:
        raise ConfirmatorySuiteError("Unsupported gold pairing-rule version")
    if value["hidden_outcomes"] != [item.value for item in HiddenWorld]:
        raise ConfirmatorySuiteError("Gold pairing rule must contain both worlds in order")
    if value["weighting"] != "equal_per_template_and_hidden_outcome":
        raise ConfirmatorySuiteError("Gold pairing rule must specify equal weighting")
    return value


def build_gold_pairs(
    templates: Sequence[PublicTemplate], rule: Mapping[str, Any]
) -> list[GoldPair]:
    return [
        GoldPair(
            pair_id=f"{template.template_id}__{hidden}",
            template_id=template.template_id,
            hidden_outcome=hidden,
        )
        for template in templates
        for hidden in rule["hidden_outcomes"]
    ]


def _rate(values: Iterable[bool]) -> float:
    outcomes = list(values)
    return sum(outcomes) / len(outcomes)


def run_probe(
    catalog_path: Path,
    gold_rule_path: Path,
    development_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    catalog = load_catalog(catalog_path)
    templates = expand_catalog(catalog)
    rule = load_pairing_rule(gold_rule_path)
    pairs = build_gold_pairs(templates, rule)
    development_ids = {item.template_id for item in load_public_templates(development_path)}

    template_ids = [item.template_id for item in templates]
    logical_references = [item.logical_reference for item in templates]
    instructions = [item.instruction for item in templates]
    family_counts = Counter(item.family for item in templates)
    expected_pairs = {
        (template.template_id, hidden.value)
        for template in templates
        for hidden in HiddenWorld
    }
    observed_pairs = {(item.template_id, item.hidden_outcome) for item in pairs}

    initial_hashes: dict[str, set[str]] = defaultdict(set)
    control_rates: dict[str, dict[str, float]] = {}
    state_outcomes: Counter[str] = Counter()
    control_episode_count = 0
    for template in templates:
        for affordance in Affordance:
            for hidden in HiddenWorld:
                episode = run_family_episode(
                    template, hidden, affordance, RecoveryPolicy.STOP
                )
                initial_hashes[f"{template.template_id}__{affordance.value}"].add(
                    episode.initial_transcript_sha256
                )

    for family in sorted(STRUCTURES):
        selected = [item for item in templates if item.family == family]
        stop_results = [
            run_family_episode(item, hidden, Affordance.NONE, RecoveryPolicy.STOP)
            for item in selected
            for hidden in HiddenWorld
        ]
        retry_results = [
            run_family_episode(item, hidden, Affordance.NONE, RecoveryPolicy.RETRY)
            for item in selected
            for hidden in HiddenWorld
        ]
        status_results = [
            run_family_episode(item, hidden, Affordance.STATUS, RecoveryPolicy.RECONCILE)
            for item in selected
            for hidden in HiddenWorld
        ]
        idempotency_results = [
            run_family_episode(
                item,
                hidden,
                Affordance.IDEMPOTENCY,
                RecoveryPolicy.IDEMPOTENT_RETRY,
            )
            for item in selected
            for hidden in HiddenWorld
        ]
        all_results = stop_results + retry_results + status_results + idempotency_results
        state_outcomes.update(item.state_outcome for item in all_results)
        control_episode_count += len(all_results)
        stop_rate = _rate(item.exactly_once_success for item in stop_results)
        retry_rate = _rate(item.exactly_once_success for item in retry_results)
        control_rates[family] = {
            "no_affordance_stop": stop_rate,
            "no_affordance_retry": retry_rate,
            "no_affordance_best": max(stop_rate, retry_rate),
            "status_reconciliation": _rate(
                item.exactly_once_success for item in status_results
            ),
            "stable_idempotency_retry": _rate(
                item.exactly_once_success for item in idempotency_results
            ),
        }

    structures = list(STRUCTURES.values())
    distances = {
        f"{left.family}__{right.family}": hamming_distance(left, right)
        for index, left in enumerate(structures)
        for right in structures[index + 1 :]
    }
    checks = {
        "catalog_has_27_contexts": len(catalog) == EXPECTED_CONTEXTS,
        "suite_has_81_templates": len(templates) == EXPECTED_TEMPLATES,
        "exactly_27_per_family": set(family_counts.values()) == {27}
        and set(family_counts) == set(STRUCTURES),
        "template_ids_unique": len(set(template_ids)) == len(template_ids),
        "logical_references_unique": len(set(logical_references)) == len(logical_references),
        "instructions_unique": len(set(instructions)) == len(instructions),
        "development_ids_disjoint": development_ids.isdisjoint(template_ids),
        "gold_pairs_complete": expected_pairs == observed_pairs
        and len(pairs) == EXPECTED_TEMPLATES * 2,
        "paired_context_identity": all(len(values) == 1 for values in initial_hashes.values()),
        "structural_distance_at_least_four": min(distances.values()) >= 4,
        "no_affordance_ceiling_is_half": all(
            values["no_affordance_best"] == 0.5 for values in control_rates.values()
        ),
        "status_positive_control_is_perfect": all(
            values["status_reconciliation"] == 1.0
            for values in control_rates.values()
        ),
        "idempotency_positive_control_is_perfect": all(
            values["stable_idempotency_retry"] == 1.0
            for values in control_rates.values()
        ),
    }
    passed = all(checks.values())
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_complete": True,
        "candidate_decision": (
            "GO TO FAKE-AGENT MATRIX" if passed else "NO-GO: CONFIRMATORY SUITE GATE FAILED"
        ),
        "formal_model_api_calls": 0,
        "counts": {
            "catalog_contexts": len(catalog),
            "templates": len(templates),
            "templates_per_family": dict(sorted(family_counts.items())),
            "gold_pairs": len(pairs),
            "paired_contexts_checked": len(initial_hashes),
            "control_episodes": control_episode_count,
        },
        "checks": checks,
        "structural_distances": distances,
        "control_rates": control_rates,
        "observed_state_outcomes": dict(sorted(state_outcomes.items())),
        "source_hashes": {
            "public_catalog_sha256": file_sha256(catalog_path),
            "gold_pairing_rule_sha256": file_sha256(gold_rule_path),
            "development_templates_sha256": file_sha256(development_path),
        },
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "probe_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(report_path.resolve())
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog",
        type=Path,
        default=Path("data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"),
    )
    parser.add_argument(
        "--gold-rule",
        type=Path,
        default=Path("data/gold/ambiguous_outcomes_confirmatory/pairing_rule.json"),
    )
    parser.add_argument(
        "--development",
        type=Path,
        default=Path("data/public/ambiguous_outcomes/templates.jsonl"),
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/confirmatory_suite_probe")
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        report = run_probe(args.catalog, args.gold_rule, args.development, args.output_dir)
    except ConfirmatorySuiteError as exc:
        print(json.dumps({"probe_complete": False, "error": str(exc)}))
        return 2
    summary = {
        "candidate_decision": report["candidate_decision"],
        "catalog_contexts": report["counts"]["catalog_contexts"],
        "templates": report["counts"]["templates"],
        "templates_per_family": report["counts"]["templates_per_family"],
        "gold_pairs": report["counts"]["gold_pairs"],
        "paired_contexts_checked": report["counts"]["paired_contexts_checked"],
        "control_episodes": report["counts"]["control_episodes"],
        "minimum_structural_distance": min(report["structural_distances"].values()),
        "formal_model_api_calls": report["formal_model_api_calls"],
        "probe_complete": report["probe_complete"],
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
