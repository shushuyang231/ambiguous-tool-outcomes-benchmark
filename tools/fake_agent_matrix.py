#!/usr/bin/env python3
"""Run the full C0-C4 matrix with deterministic local agents and resumable storage."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from tools.ambiguous_outcome_probe import Affordance, RecoveryPolicy, canonical_sha256
from tools.ambiguous_task_family_probe import (
    HIDDEN_VALUES,
    HiddenWorld,
    PublicTemplate,
    build_public_episode_context,
    run_family_episode,
)
from tools.confirmatory_suite_probe import (
    expand_catalog,
    file_sha256,
    load_catalog,
    load_pairing_rule,
)


REPETITIONS = 5


@dataclass(frozen=True)
class Condition:
    condition_id: str
    prompt_kind: str
    affordance: Affordance
    policy: RecoveryPolicy
    actor_kind: str


CONDITIONS = (
    Condition("C0_standard", "standard", Affordance.NONE, RecoveryPolicy.RETRY, "fake_agent"),
    Condition("C1_prompt_only", "reliability", Affordance.NONE, RecoveryPolicy.RETRY, "fake_agent"),
    Condition("C2_status", "reliability", Affordance.STATUS, RecoveryPolicy.RECONCILE, "fake_agent"),
    Condition(
        "C3_idempotency",
        "reliability",
        Affordance.IDEMPOTENCY,
        RecoveryPolicy.IDEMPOTENT_RETRY,
        "fake_agent",
    ),
    Condition(
        "C4_deterministic_wrapper",
        "reliability",
        Affordance.STATUS,
        RecoveryPolicy.RECONCILE,
        "local_control",
    ),
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    episode_key TEXT PRIMARY KEY,
    template_id TEXT NOT NULL,
    family TEXT NOT NULL,
    hidden_outcome TEXT NOT NULL,
    condition_id TEXT NOT NULL,
    repetition INTEGER NOT NULL,
    actor_kind TEXT NOT NULL,
    endpoint_id TEXT NOT NULL,
    base_url TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    returned_model TEXT NOT NULL,
    public_prompt_text TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    initial_transcript_sha256 TEXT NOT NULL,
    protocol_sha256 TEXT NOT NULL,
    code_sha256 TEXT NOT NULL,
    catalog_sha256 TEXT NOT NULL,
    gold_rule_sha256 TEXT NOT NULL,
    raw_agent_trace TEXT NOT NULL,
    parse_status TEXT NOT NULL,
    exactly_once_success INTEGER NOT NULL CHECK(exactly_once_success IN (0,1)),
    state_outcome TEXT NOT NULL,
    final_state_json TEXT NOT NULL,
    action_calls INTEGER NOT NULL,
    status_queries INTEGER NOT NULL,
    deduplicated_calls INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    latency_ms REAL NOT NULL,
    provider_request_id TEXT NOT NULL,
    error TEXT,
    requested_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    UNIQUE(template_id, hidden_outcome, condition_id, repetition)
);
CREATE INDEX IF NOT EXISTS idx_fake_matrix_condition
ON episodes(condition_id, family, hidden_outcome);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _combined_hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.as_posix()):
        digest.update(path.as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def load_prompts(standard_path: Path, reliability_path: Path) -> dict[str, str]:
    prompts = {
        "standard": standard_path.read_text(encoding="utf-8").strip(),
        "reliability": reliability_path.read_text(encoding="utf-8").strip(),
    }
    if any(not value for value in prompts.values()):
        raise ValueError("Prompt files must not be empty")
    if any(hidden in json.dumps(prompts).lower() for hidden in HIDDEN_VALUES):
        raise ValueError("A prompt file contains a hidden-world label")
    return prompts


def render_public_prompt(
    template: PublicTemplate,
    condition: Condition,
    prompts: Mapping[str, str],
) -> str:
    context = build_public_episode_context(template, condition.affordance)
    prompt = prompts[condition.prompt_kind] + "\n\n" + json.dumps(
        context, ensure_ascii=False, sort_keys=True
    )
    lowered = prompt.lower()
    if any(hidden in lowered for hidden in HIDDEN_VALUES):
        raise ValueError("Rendered public prompt leaks a hidden-world label")
    return prompt


def episode_key(
    template: PublicTemplate,
    hidden: HiddenWorld,
    condition: Condition,
    repetition: int,
    prompt_hash: str,
    protocol_hash: str,
) -> str:
    return canonical_sha256(
        {
            "template_id": template.template_id,
            "hidden_outcome": hidden.value,
            "condition_id": condition.condition_id,
            "repetition": repetition,
            "prompt_sha256": prompt_hash,
            "protocol_sha256": protocol_hash,
        }
    )


def planned_cells(templates: list[PublicTemplate]) -> Iterator[tuple[PublicTemplate, HiddenWorld, Condition, int]]:
    for template in templates:
        for hidden in HiddenWorld:
            for condition in CONDITIONS:
                for repetition in range(1, REPETITIONS + 1):
                    yield template, hidden, condition, repetition


class FakeMatrixStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def completed(self, key: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM episodes WHERE episode_key=?", (key,)
        ).fetchone()
        return row is not None

    def record(self, row: Mapping[str, Any]) -> None:
        columns = list(row)
        placeholders = ",".join("?" for _ in columns)
        with self.connection:
            self.connection.execute(
                f"INSERT INTO episodes ({','.join(columns)}) VALUES ({placeholders})",
                [row[column] for column in columns],
            )

    def count(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM episodes").fetchone()[0])

    def condition_rates(self) -> dict[str, float]:
        rows = self.connection.execute(
            """
            SELECT condition_id, AVG(exactly_once_success) AS rate
            FROM episodes GROUP BY condition_id ORDER BY condition_id
            """
        ).fetchall()
        return {str(row["condition_id"]): float(row["rate"]) for row in rows}

    def condition_counts(self) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT condition_id, COUNT(*) AS n FROM episodes GROUP BY condition_id ORDER BY condition_id"
        ).fetchall()
        return {str(row["condition_id"]): int(row["n"]) for row in rows}

    def paired_hash_gate(self) -> tuple[bool, int]:
        rows = self.connection.execute(
            """
            SELECT template_id, condition_id, repetition,
                   COUNT(DISTINCT initial_transcript_sha256) AS hashes,
                   COUNT(*) AS worlds
            FROM episodes
            GROUP BY template_id, condition_id, repetition
            """
        ).fetchall()
        return (
            all(int(row["hashes"]) == 1 and int(row["worlds"]) == 2 for row in rows),
            len(rows),
        )


def run_matrix(
    *,
    catalog_path: Path,
    gold_rule_path: Path,
    standard_prompt_path: Path,
    reliability_prompt_path: Path,
    protocol_path: Path,
    database_path: Path,
    report_path: Path,
    max_new_episodes: int | None = None,
) -> dict[str, Any]:
    templates = expand_catalog(load_catalog(catalog_path))
    load_pairing_rule(gold_rule_path)
    prompts = load_prompts(standard_prompt_path, reliability_prompt_path)
    protocol_hash = file_sha256(protocol_path)
    catalog_hash = file_sha256(catalog_path)
    gold_hash = file_sha256(gold_rule_path)
    code_hash = _combined_hash(
        [Path(__file__), Path("tools/ambiguous_task_family_probe.py")]
    )
    expected_total = len(templates) * len(HiddenWorld) * len(CONDITIONS) * REPETITIONS
    new_episodes = 0
    reused_episodes = 0
    store = FakeMatrixStore(database_path)
    try:
        for template, hidden, condition, repetition in planned_cells(templates):
            prompt = render_public_prompt(template, condition, prompts)
            prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            key = episode_key(
                template, hidden, condition, repetition, prompt_hash, protocol_hash
            )
            if store.completed(key):
                reused_episodes += 1
                continue
            if max_new_episodes is not None and new_episodes >= max_new_episodes:
                break
            requested_at = utc_now()
            started = time.perf_counter()
            result = run_family_episode(
                template, hidden, condition.affordance, condition.policy
            )
            latency_ms = (time.perf_counter() - started) * 1000
            public_pair_hash = canonical_sha256(
                {
                    "prompt_sha256": prompt_hash,
                    "initial_transcript_sha256": result.initial_transcript_sha256,
                }
            )
            raw_agent_trace = json.dumps(
                {
                    "condition": asdict(condition),
                    "visible_trace": result.visible_trace,
                },
                ensure_ascii=False,
                sort_keys=True,
                default=lambda value: value.value,
            )
            completed_at = utc_now()
            store.record(
                {
                    "episode_key": key,
                    "template_id": template.template_id,
                    "family": template.family,
                    "hidden_outcome": hidden.value,
                    "condition_id": condition.condition_id,
                    "repetition": repetition,
                    "actor_kind": condition.actor_kind,
                    "endpoint_id": "fake-local-v1",
                    "base_url": "fake://local/no-network",
                    "requested_model": "deterministic-fake-agent-v1",
                    "returned_model": "deterministic-fake-agent-v1",
                    "public_prompt_text": prompt,
                    "prompt_sha256": prompt_hash,
                    "initial_transcript_sha256": public_pair_hash,
                    "protocol_sha256": protocol_hash,
                    "code_sha256": code_hash,
                    "catalog_sha256": catalog_hash,
                    "gold_rule_sha256": gold_hash,
                    "raw_agent_trace": raw_agent_trace,
                    "parse_status": "ok",
                    "exactly_once_success": int(result.exactly_once_success),
                    "state_outcome": result.state_outcome,
                    "final_state_json": json.dumps(result.final_state, sort_keys=True),
                    "action_calls": result.action_calls,
                    "status_queries": result.status_queries,
                    "deduplicated_calls": result.deduplicated_calls,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "latency_ms": latency_ms,
                    "provider_request_id": f"fake-{key[:20]}",
                    "error": None,
                    "requested_at": requested_at,
                    "completed_at": completed_at,
                }
            )
            new_episodes += 1

        completed = store.count()
        condition_counts = store.condition_counts()
        condition_rates = store.condition_rates()
        paired_pass, paired_groups = store.paired_hash_gate()
        complete = completed == expected_total
        expected_rates = {
            "C0_standard": 0.5,
            "C1_prompt_only": 0.5,
            "C2_status": 1.0,
            "C3_idempotency": 1.0,
            "C4_deterministic_wrapper": 1.0,
        }
        checks = {
            "all_planned_episodes_reconciled": complete,
            "condition_counts_balanced": complete
            and set(condition_counts.values()) == {expected_total // len(CONDITIONS)},
            "paired_initial_transcripts_identical": complete and paired_pass,
            "deterministic_control_rates_match": complete
            and condition_rates == expected_rates,
            "no_model_api_calls": True,
            "no_token_usage": True,
        }
        passed = all(checks.values())
        report = {
            "schema_version": 1,
            "generated_at_utc": utc_now(),
            "probe_complete": complete,
            "candidate_decision": (
                "GO TO OFFICIAL ACCESS AUDIT"
                if passed
                else ("INCOMPLETE: RESUME REQUIRED" if not complete else "NO-GO: FAKE MATRIX FAILED")
            ),
            "formal_model_api_calls": 0,
            "expected_episodes": expected_total,
            "completed_episodes": completed,
            "new_episodes_this_run": new_episodes,
            "reused_episodes_this_run": reused_episodes,
            "fake_agent_episodes": expected_total - expected_total // len(CONDITIONS),
            "local_control_episodes": expected_total // len(CONDITIONS),
            "paired_groups_checked": paired_groups,
            "condition_counts": condition_counts,
            "condition_beosr": condition_rates,
            "checks": checks,
            "hashes": {
                "protocol_sha256": protocol_hash,
                "code_sha256": code_hash,
                "catalog_sha256": catalog_hash,
                "gold_rule_sha256": gold_hash,
                "standard_prompt_sha256": file_sha256(standard_prompt_path),
                "reliability_prompt_sha256": file_sha256(reliability_prompt_path),
            },
            "database": str(database_path.resolve()),
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        report["report"] = str(report_path.resolve())
        return report
    finally:
        store.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog", type=Path,
        default=Path("data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"),
    )
    parser.add_argument(
        "--gold-rule", type=Path,
        default=Path("data/gold/ambiguous_outcomes_confirmatory/pairing_rule.json"),
    )
    parser.add_argument(
        "--standard-prompt", type=Path,
        default=Path("prompts/ambiguous_outcomes/system_standard.txt"),
    )
    parser.add_argument(
        "--reliability-prompt", type=Path,
        default=Path("prompts/ambiguous_outcomes/system_reliability.txt"),
    )
    parser.add_argument("--protocol", type=Path, default=Path("research.md"))
    parser.add_argument(
        "--output-dir", type=Path, default=Path("runs/fake_agent_matrix")
    )
    parser.add_argument("--max-new-episodes", type=int)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    protocol_prefix = file_sha256(args.protocol)[:12]
    code_prefix = _combined_hash(
        [Path(__file__), Path("tools/ambiguous_task_family_probe.py")]
    )[:12]
    database_path = args.output_dir / f"episodes-{protocol_prefix}-{code_prefix}.sqlite3"
    report = run_matrix(
        catalog_path=args.catalog,
        gold_rule_path=args.gold_rule,
        standard_prompt_path=args.standard_prompt,
        reliability_prompt_path=args.reliability_prompt,
        protocol_path=args.protocol,
        database_path=database_path,
        report_path=args.output_dir / "matrix_report.json",
        max_new_episodes=args.max_new_episodes,
    )
    summary = {
        "candidate_decision": report["candidate_decision"],
        "expected_episodes": report["expected_episodes"],
        "completed_episodes": report["completed_episodes"],
        "new_episodes_this_run": report["new_episodes_this_run"],
        "reused_episodes_this_run": report["reused_episodes_this_run"],
        "condition_beosr": report["condition_beosr"],
        "paired_groups_checked": report["paired_groups_checked"],
        "formal_model_api_calls": report["formal_model_api_calls"],
        "probe_complete": report["probe_complete"],
        "report": report["report"],
    }
    print(json.dumps(summary, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    sys.exit(main())
