from __future__ import annotations

from pathlib import Path
from typing import Any

from ..io_utils import read_jsonl
from ..models import Evaluation
from .formula import FormulaSafetyError, evaluate_formula, values_equal
from .sql import SqlSafetyError, evaluate_sql


class GoldStore:
    """Gold data boundary. Callers receive evaluations, never gold answers."""

    def __init__(self, path: Path, *, sql_max_virtual_machine_steps: int) -> None:
        records = list(read_jsonl(path))
        self._records: dict[str, dict[str, Any]] = {}
        self._max_steps = sql_max_virtual_machine_steps
        for record in records:
            item_id = str(record["item_id"])
            if item_id in self._records:
                raise ValueError(f"Duplicate gold item: {item_id}")
            worlds = record.get("worlds")
            if not isinstance(worlds, list) or not worlds:
                raise ValueError(f"Gold item {item_id} has no worlds")
            visibility = [world.get("visibility") for world in worlds]
            if visibility.count("visible") < 3 or visibility.count("hidden") < 1:
                raise ValueError(f"Gold item {item_id} lacks required visible/hidden worlds")
            self._records[item_id] = record

    def item_ids(self) -> set[str]:
        return set(self._records)

    def leakage_markers(self, item_id: str) -> tuple[str, ...]:
        return tuple(str(value) for value in self._records[item_id]["leakage_markers"])

    def evaluate(self, item_id: str, domain: str, candidate: str) -> list[Evaluation]:
        record = self._records[item_id]
        results: list[Evaluation] = []
        for world in record["worlds"]:
            passed, diagnostic = self._evaluate_world(domain, candidate, world)
            results.append(
                Evaluation(
                    world_id=str(world["world_id"]),
                    visibility=str(world["visibility"]),
                    passed=passed,
                    diagnostic=diagnostic,
                )
            )
        return results

    def _evaluate_world(
        self, domain: str, candidate: str, world: dict[str, Any]
    ) -> tuple[bool, str]:
        try:
            if domain == "formula":
                observed = evaluate_formula(candidate, world["cells"])
                passed = values_equal(observed, world["expected"])
            elif domain == "sql":
                observed = evaluate_sql(
                    candidate,
                    world["tables"],
                    max_virtual_machine_steps=self._max_steps,
                )
                passed = observed == world["expected"]
            else:
                raise ValueError(f"Unsupported domain: {domain}")
        except (FormulaSafetyError, SqlSafetyError) as exc:
            return False, f"validator_error:{type(exc).__name__}"
        if passed:
            return True, "validator_passed"
        return False, "observed_result_did_not_match_expected"

