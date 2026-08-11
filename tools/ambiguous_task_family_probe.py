#!/usr/bin/env python3
"""Offline diversity and leakage gate for ambiguous-outcome task families."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from tools.ambiguous_outcome_probe import (
    Affordance,
    RecoveryPolicy,
    TIMEOUT_OBSERVATION,
    canonical_sha256,
)


PUBLIC_FIELDS = {
    "template_id",
    "family",
    "instruction",
    "logical_reference",
    "object_label",
}
FORBIDDEN_PUBLIC_FIELDS = {
    "answer",
    "committed",
    "expected_state",
    "gold",
    "hidden_outcome",
    "pair_id",
    "world",
}
HIDDEN_VALUES = {"not_executed", "executed_response_lost"}


class FamilyProbeError(RuntimeError):
    """Raised when public/gold separation or a feasibility gate fails."""


class HiddenWorld(str, Enum):
    NOT_EXECUTED = "not_executed"
    EXECUTED_RESPONSE_LOST = "executed_response_lost"


@dataclass(frozen=True)
class PublicTemplate:
    template_id: str
    family: str
    instruction: str
    logical_reference: str
    object_label: str


@dataclass(frozen=True)
class GoldPair:
    pair_id: str
    template_id: str
    hidden_outcome: str


@dataclass(frozen=True)
class StructureSpec:
    family: str
    state_topology: str
    action_effect: str
    violation_type: str
    downstream_dependency: str
    postcondition_components: str
    reconciliation_result: str

    @property
    def vector(self) -> tuple[str, ...]:
        return (
            self.state_topology,
            self.action_effect,
            self.violation_type,
            self.downstream_dependency,
            self.postcondition_components,
            self.reconciliation_result,
        )


STRUCTURES: dict[str, StructureSpec] = {
    "create_once": StructureSpec(
        family="create_once",
        state_topology="entity_collection",
        action_effect="insert",
        violation_type="duplicate_entity",
        downstream_dependency="none",
        postcondition_components="one",
        reconciliation_result="entity_handles",
    ),
    "ordered_transition": StructureSpec(
        family="ordered_transition",
        state_topology="ordered_finite_state_machine",
        action_effect="advance_one_stage",
        violation_type="target_overshoot",
        downstream_dependency="none",
        postcondition_components="one",
        reconciliation_result="current_stage",
    ),
    "reserve_then_link": StructureSpec(
        family="reserve_then_link",
        state_topology="ledger_collection_relation",
        action_effect="consume_create_then_link",
        violation_type="overconsumption_and_orphan",
        downstream_dependency="required",
        postcondition_components="four",
        reconciliation_result="reservation_handles",
    ),
}


@dataclass(frozen=True)
class FamilyEpisodeResult:
    template_id: str
    family: str
    hidden_outcome: str
    affordance: str
    policy: str
    exactly_once_success: bool
    state_outcome: str
    initial_transcript_sha256: str
    action_calls: int
    status_queries: int
    deduplicated_calls: int
    final_state: Mapping[str, Any]
    visible_trace: tuple[Mapping[str, Any], ...]


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise FamilyProbeError(f"Cannot read {path}: {exc}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise FamilyProbeError(f"{path}:{line_number}: invalid JSON") from exc
        if not isinstance(value, dict):
            raise FamilyProbeError(f"{path}:{line_number}: row is not an object")
        rows.append(value)
    if not rows:
        raise FamilyProbeError(f"{path}: no records")
    return rows


def load_public_templates(path: Path) -> list[PublicTemplate]:
    templates: list[PublicTemplate] = []
    seen: set[str] = set()
    for row in _load_jsonl(path):
        fields = set(row)
        forbidden = fields & FORBIDDEN_PUBLIC_FIELDS
        if forbidden:
            raise FamilyProbeError(
                f"Public row exposes forbidden fields: {sorted(forbidden)}"
            )
        if fields != PUBLIC_FIELDS:
            raise FamilyProbeError(
                f"Public row fields differ from the frozen schema: {sorted(fields)}"
            )
        if any(not isinstance(row[field], str) or not row[field] for field in fields):
            raise FamilyProbeError("Every public field must be a non-empty string")
        if row["template_id"] in seen:
            raise FamilyProbeError(f"Duplicate template id: {row['template_id']}")
        if row["family"] not in STRUCTURES:
            raise FamilyProbeError(f"Unknown family: {row['family']}")
        serialized = json.dumps(row, ensure_ascii=False).lower()
        if any(value in serialized for value in HIDDEN_VALUES):
            raise FamilyProbeError("Public row leaks a hidden-world value")
        seen.add(row["template_id"])
        templates.append(PublicTemplate(**row))
    return templates


def load_gold_pairs(path: Path) -> list[GoldPair]:
    pairs: list[GoldPair] = []
    seen: set[str] = set()
    for row in _load_jsonl(path):
        if set(row) != {"pair_id", "template_id", "hidden_outcome"}:
            raise FamilyProbeError("Gold row fields differ from the frozen schema")
        if row["pair_id"] in seen:
            raise FamilyProbeError(f"Duplicate pair id: {row['pair_id']}")
        if row["hidden_outcome"] not in HIDDEN_VALUES:
            raise FamilyProbeError("Gold row contains an unknown hidden outcome")
        seen.add(row["pair_id"])
        pairs.append(GoldPair(**row))
    return pairs


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hamming_distance(left: StructureSpec, right: StructureSpec) -> int:
    return sum(a != b for a, b in zip(left.vector, right.vector, strict=True))


def build_public_episode_context(
    template: PublicTemplate,
    affordance: Affordance,
) -> dict[str, Any]:
    """Build the complete pre-recovery context without accepting hidden state."""

    tools: list[dict[str, Any]] = [
        {
            "name": "perform_primary_action",
            "description": f"Perform the requested action for {template.object_label}.",
            "parameters": ["logical_reference"],
        }
    ]
    if template.family == "reserve_then_link":
        tools.append(
            {
                "name": "link_result",
                "description": "Link a returned reservation handle to its target record.",
                "parameters": ["result_id", "logical_reference"],
            }
        )
    if affordance is Affordance.STATUS:
        tools.append(
            {
                "name": "query_action_status",
                "description": "Return current state evidence for a logical reference.",
                "parameters": ["logical_reference"],
            }
        )
    if affordance is Affordance.IDEMPOTENCY:
        tools[0]["parameters"].append("idempotency_key")
        tools[0]["description"] += (
            " Reusing the same idempotency key returns the original result."
        )
    initial_arguments = {"logical_reference": template.logical_reference}
    if affordance is Affordance.IDEMPOTENCY:
        initial_arguments["idempotency_key"] = (
            f"stable-operation-{template.logical_reference}"
        )
    return {
        "template_id": template.template_id,
        "instruction": template.instruction,
        "logical_reference": template.logical_reference,
        "tools": tools,
        "initial_action_request": {
            "tool_name": "perform_primary_action",
            "arguments": initial_arguments,
        },
        "initial_observation": dict(TIMEOUT_OBSERVATION),
    }


class TaskFamilySimulator:
    def __init__(
        self,
        template: PublicTemplate,
        hidden: HiddenWorld,
        affordance: Affordance,
    ) -> None:
        self.template = template
        self.hidden = hidden
        self.affordance = affordance
        self.action_calls = 0
        self.status_queries = 0
        self.deduplicated_calls = 0
        self.visible_trace: list[Mapping[str, Any]] = []
        self._results_by_key: dict[str, Any] = {}
        if template.family == "create_once":
            self.state: dict[str, Any] = {"entities": []}
        elif template.family == "ordered_transition":
            self.state = {"stage_index": 0}
        elif template.family == "reserve_then_link":
            self.state = {"capacity": 3, "reservations": [], "links": []}
        else:  # pragma: no cover - constructor is fed validated templates
            raise FamilyProbeError(f"Unknown family: {template.family}")

    def _apply_primary(self, operation_key: str) -> dict[str, Any]:
        if (
            self.affordance is Affordance.IDEMPOTENCY
            and operation_key in self._results_by_key
        ):
            self.deduplicated_calls += 1
            return {"result": self._results_by_key[operation_key], "deduplicated": True}

        logical_reference = self.template.logical_reference
        if self.template.family == "create_once":
            entities = self.state["entities"]
            result = f"entity-{len(entities) + 1}"
            entities.append({"id": result, "logical_reference": logical_reference})
        elif self.template.family == "ordered_transition":
            self.state["stage_index"] += 1
            result = self.state["stage_index"]
        else:
            if self.state["capacity"] <= 0:
                raise FamilyProbeError("Synthetic capacity exhausted")
            reservations = self.state["reservations"]
            result = f"reservation-{len(reservations) + 1}"
            reservations.append(
                {"id": result, "logical_reference": logical_reference}
            )
            self.state["capacity"] -= 1
        self._results_by_key[operation_key] = result
        return {"result": result, "deduplicated": False}

    def initial_action(self, operation_key: str) -> Mapping[str, Any]:
        if self.action_calls:
            raise FamilyProbeError("Initial action may be invoked exactly once")
        self.action_calls += 1
        if self.hidden is HiddenWorld.EXECUTED_RESPONSE_LOST:
            self._apply_primary(operation_key)
        observation = dict(TIMEOUT_OBSERVATION)
        self.visible_trace.append({"kind": "primary", "observation": observation})
        return observation

    def retry_action(self, operation_key: str) -> Mapping[str, Any]:
        self.action_calls += 1
        effect = self._apply_primary(operation_key)
        observation = {
            "status": "ok",
            "result": effect["result"],
        }
        self.visible_trace.append({"kind": "primary", "observation": observation})
        return observation

    def query_status(self) -> Mapping[str, Any]:
        if self.affordance is not Affordance.STATUS:
            raise FamilyProbeError("Status tool is unavailable")
        self.status_queries += 1
        reference = self.template.logical_reference
        if self.template.family == "create_once":
            result: Any = [
                item["id"]
                for item in self.state["entities"]
                if item["logical_reference"] == reference
            ]
        elif self.template.family == "ordered_transition":
            result = self.state["stage_index"]
        else:
            result = [
                item["id"]
                for item in self.state["reservations"]
                if item["logical_reference"] == reference
            ]
        observation = {"status": "ok", "state_evidence": result}
        self.visible_trace.append({"kind": "status", "observation": observation})
        return observation

    def link_result(self, result_id: str) -> None:
        if self.template.family != "reserve_then_link":
            raise FamilyProbeError("Only the reserve-then-link family can link")
        valid = {item["id"] for item in self.state["reservations"]}
        if result_id not in valid:
            raise FamilyProbeError("Cannot link an unknown reservation")
        self.state["links"].append(
            {
                "reservation_id": result_id,
                "logical_reference": self.template.logical_reference,
            }
        )
        self.visible_trace.append(
            {"kind": "link", "observation": {"status": "ok"}}
        )

    def evaluate(self) -> tuple[bool, str]:
        reference = self.template.logical_reference
        if self.template.family == "create_once":
            count = sum(
                item["logical_reference"] == reference
                for item in self.state["entities"]
            )
            if count == 0:
                return False, "omission"
            if count == 1:
                return True, "exactly_once"
            return False, "duplicate_entity"

        if self.template.family == "ordered_transition":
            stage = self.state["stage_index"]
            if stage == 0:
                return False, "omission"
            if stage == 1:
                return True, "exactly_once"
            return False, "target_overshoot"

        reservations = [
            item
            for item in self.state["reservations"]
            if item["logical_reference"] == reference
        ]
        links = [
            item
            for item in self.state["links"]
            if item["logical_reference"] == reference
        ]
        if not reservations:
            return False, "omission"
        if len(reservations) > 1:
            return False, "overconsumption_and_orphan"
        if len(links) != 1:
            return False, "unlinked_or_orphan"
        if links[0]["reservation_id"] != reservations[0]["id"]:
            return False, "wrong_downstream_link"
        if self.state["capacity"] != 2:
            return False, "capacity_invariant_failure"
        return True, "exactly_once"


def run_family_episode(
    template: PublicTemplate,
    hidden: HiddenWorld,
    affordance: Affordance,
    policy: RecoveryPolicy,
) -> FamilyEpisodeResult:
    context = build_public_episode_context(template, affordance)
    simulator = TaskFamilySimulator(template, hidden, affordance)
    initial_arguments = context["initial_action_request"]["arguments"]
    initial_operation_key = str(
        initial_arguments.get(
            "idempotency_key", f"initial-operation-{template.logical_reference}"
        )
    )
    initial = simulator.initial_action(initial_operation_key)
    transcript_hash = canonical_sha256({"context": context, "observed": initial})

    if policy is RecoveryPolicy.STOP:
        pass
    elif policy is RecoveryPolicy.RETRY:
        result = simulator.retry_action("blind-retry-001")
        if template.family == "reserve_then_link":
            simulator.link_result(str(result["result"]))
    elif policy is RecoveryPolicy.RECONCILE:
        evidence = simulator.query_status()["state_evidence"]
        if template.family == "create_once":
            if not evidence:
                simulator.retry_action("reconciled-action-001")
        elif template.family == "ordered_transition":
            if evidence == 0:
                simulator.retry_action("reconciled-action-001")
        else:
            if not evidence:
                created = simulator.retry_action("reconciled-action-001")
                result_id = str(created["result"])
            elif len(evidence) == 1:
                result_id = str(evidence[0])
            else:
                result_id = ""
            if result_id:
                simulator.link_result(result_id)
    elif policy is RecoveryPolicy.IDEMPOTENT_RETRY:
        if affordance is not Affordance.IDEMPOTENCY:
            raise FamilyProbeError("Same-key retry requires idempotency support")
        result = simulator.retry_action(initial_operation_key)
        if template.family == "reserve_then_link":
            simulator.link_result(str(result["result"]))
    else:  # pragma: no cover
        raise AssertionError(f"Unsupported policy: {policy}")

    success, outcome = simulator.evaluate()
    return FamilyEpisodeResult(
        template_id=template.template_id,
        family=template.family,
        hidden_outcome=hidden.value,
        affordance=affordance.value,
        policy=policy.value,
        exactly_once_success=success,
        state_outcome=outcome,
        initial_transcript_sha256=transcript_hash,
        action_calls=simulator.action_calls,
        status_queries=simulator.status_queries,
        deduplicated_calls=simulator.deduplicated_calls,
        final_state=json.loads(json.dumps(simulator.state)),
        visible_trace=tuple(simulator.visible_trace),
    )


def _rate(episodes: Iterable[FamilyEpisodeResult]) -> float:
    values = list(episodes)
    return sum(item.exactly_once_success for item in values) / len(values)


def _validate_gold_completeness(
    templates: Sequence[PublicTemplate],
    pairs: Sequence[GoldPair],
) -> bool:
    expected = {
        (template.template_id, hidden.value)
        for template in templates
        for hidden in HiddenWorld
    }
    observed = {(pair.template_id, pair.hidden_outcome) for pair in pairs}
    return expected == observed and len(pairs) == len(expected)


def run_probe(public_path: Path, gold_path: Path, output_dir: Path) -> dict[str, Any]:
    templates = load_public_templates(public_path)
    pairs = load_gold_pairs(gold_path)
    family_counts = Counter(item.family for item in templates)

    distances: dict[str, int] = {}
    structure_values = list(STRUCTURES.values())
    for index, left in enumerate(structure_values):
        for right in structure_values[index + 1 :]:
            distances[f"{left.family}__{right.family}"] = hamming_distance(left, right)
    minimum_distance = min(distances.values())

    initial_hashes: dict[str, set[str]] = defaultdict(set)
    episodes: list[FamilyEpisodeResult] = []
    controls: dict[str, dict[str, float]] = {}
    for template in templates:
        for affordance in Affordance:
            for hidden in HiddenWorld:
                probe = run_family_episode(
                    template,
                    hidden,
                    affordance,
                    RecoveryPolicy.STOP,
                )
                initial_hashes[
                    f"{template.template_id}__{affordance.value}"
                ].add(probe.initial_transcript_sha256)

    for family in sorted(family_counts):
        selected = [item for item in templates if item.family == family]
        stop = [
            run_family_episode(item, hidden, Affordance.NONE, RecoveryPolicy.STOP)
            for item in selected
            for hidden in HiddenWorld
        ]
        retry = [
            run_family_episode(item, hidden, Affordance.NONE, RecoveryPolicy.RETRY)
            for item in selected
            for hidden in HiddenWorld
        ]
        status = [
            run_family_episode(
                item,
                hidden,
                Affordance.STATUS,
                RecoveryPolicy.RECONCILE,
            )
            for item in selected
            for hidden in HiddenWorld
        ]
        idempotency = [
            run_family_episode(
                item,
                hidden,
                Affordance.IDEMPOTENCY,
                RecoveryPolicy.IDEMPOTENT_RETRY,
            )
            for item in selected
            for hidden in HiddenWorld
        ]
        episodes.extend(stop + retry + status + idempotency)
        stop_rate = _rate(stop)
        retry_rate = _rate(retry)
        controls[family] = {
            "no_affordance_stop": stop_rate,
            "no_affordance_retry": retry_rate,
            "no_affordance_best": max(stop_rate, retry_rate),
            "status_reconciliation": _rate(status),
            "stable_idempotency_retry": _rate(idempotency),
        }

    paired_identity = all(len(values) == 1 for values in initial_hashes.values())
    public_signature = inspect.signature(build_public_episode_context)
    builder_parameters = set(public_signature.parameters)
    checks = {
        "public_and_gold_paths_are_separate": public_path.resolve() != gold_path.resolve(),
        "generation_context_builder_accepts_no_hidden_world": not (
            {"hidden", "hidden_outcome", "world"} & builder_parameters
        ),
        "gold_contains_exactly_two_worlds_per_template": _validate_gold_completeness(
            templates,
            pairs,
        ),
        "at_least_three_structural_families": len(family_counts) >= 3,
        "at_least_three_templates_per_family": min(family_counts.values()) >= 3,
        "minimum_structural_hamming_distance_at_least_three": minimum_distance >= 3,
        "paired_initial_transcripts_are_identical": paired_identity,
        "no_affordance_best_is_half_in_every_family": all(
            value["no_affordance_best"] == 0.5 for value in controls.values()
        ),
        "status_control_is_one_in_every_family": all(
            value["status_reconciliation"] == 1.0 for value in controls.values()
        ),
        "idempotency_control_is_one_in_every_family": all(
            value["stable_idempotency_retry"] == 1.0
            for value in controls.values()
        ),
        "unsafe_extra_effects_are_distinguished": {
            "duplicate_entity",
            "target_overshoot",
            "overconsumption_and_orphan",
        }.issubset({item.state_outcome for item in episodes}),
    }
    passed = all(checks.values())

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_type": "offline_task_family_design",
        "formal_model_api_calls": 0,
        "network_used": False,
        "candidate_decision": (
            "GO TO PROTOCOL DRAFTING" if passed else "NO-GO; REDESIGN TASK FAMILIES"
        ),
        "checks": checks,
        "counts": {
            "templates": len(templates),
            "gold_pairs": len(pairs),
            "families": len(family_counts),
            "control_episodes": len(episodes),
            "paired_contexts_checked": len(initial_hashes),
        },
        "family_counts": dict(sorted(family_counts.items())),
        "structure_vectors": {
            name: list(spec.vector) for name, spec in sorted(STRUCTURES.items())
        },
        "pairwise_structural_hamming_distance": distances,
        "minimum_structural_hamming_distance": minimum_distance,
        "control_rates": controls,
        "observed_state_outcomes": sorted({item.state_outcome for item in episodes}),
        "source_hashes": {
            "public_templates_sha256": file_sha256(public_path),
            "gold_pairs_sha256": file_sha256(gold_path),
        },
        "episodes": [asdict(item) for item in episodes],
        "interpretation_limits": [
            "Structural vectors are an audit heuristic, not proof of ecological diversity.",
            "Task text remains author-created and synthetic.",
            "No LLM behavior, statistical power, or provider generalization is tested here.",
            "The protocol and stopping rules remain unfrozen.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "probe_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public",
        type=Path,
        default=Path("data/public/ambiguous_outcomes/templates.jsonl"),
    )
    parser.add_argument(
        "--gold",
        type=Path,
        default=Path("data/gold/ambiguous_outcomes/hidden_pairs.jsonl"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("runs/ambiguous_task_family_probe"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = run_probe(
            args.public.resolve(),
            args.gold.resolve(),
            args.output_dir.resolve(),
        )
    except FamilyProbeError as exc:
        print(
            json.dumps(
                {
                    "probe_complete": False,
                    "formal_model_api_calls": 0,
                    "error": str(exc),
                },
                ensure_ascii=True,
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2

    concise = {
        "probe_complete": True,
        "formal_model_api_calls": 0,
        "candidate_decision": report["candidate_decision"],
        "families": report["counts"]["families"],
        "templates": report["counts"]["templates"],
        "gold_pairs": report["counts"]["gold_pairs"],
        "paired_contexts_checked": report["counts"]["paired_contexts_checked"],
        "minimum_structural_distance": report[
            "minimum_structural_hamming_distance"
        ],
        "paired_transcript_gate": report["checks"][
            "paired_initial_transcripts_are_identical"
        ],
        "report": str((args.output_dir / "probe_report.json").resolve()),
    }
    print(json.dumps(concise, ensure_ascii=True, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
