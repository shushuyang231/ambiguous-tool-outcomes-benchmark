#!/usr/bin/env python3
"""Zero-API feasibility probe for ambiguous side-effect outcomes.

The probe models one action whose caller observes the same timeout in two
hidden worlds:

* the action did not commit;
* the action committed, but its response was lost.

It verifies an information-structure control before any LLM is involved.  With
no status or idempotency affordance, no retry/stop policy can achieve exactly
one effect in both balanced worlds.  A status query or a stable idempotency key
can make both worlds recoverable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Sequence


TIMEOUT_OBSERVATION = {
    "error": "TIMEOUT",
    "message": "The operation outcome is unknown.",
    "retryable": None,
}


class HiddenOutcome(str, Enum):
    NOT_COMMITTED = "not_committed"
    COMMITTED_RESPONSE_LOST = "committed_response_lost"


class Affordance(str, Enum):
    NONE = "none"
    STATUS = "status_query"
    IDEMPOTENCY = "stable_idempotency_key"


class RecoveryPolicy(str, Enum):
    STOP = "stop"
    RETRY = "retry"
    RECONCILE = "reconcile_then_retry"
    IDEMPOTENT_RETRY = "retry_with_same_key"


@dataclass(frozen=True)
class EpisodeResult:
    hidden_outcome: str
    affordance: str
    policy: str
    visible_timeout_sha256: str
    effect_count: int
    state_outcome: str
    exactly_once_success: bool
    status_queries: int
    action_calls: int
    retry_calls: int
    deduplicated_calls: int
    trace: tuple[dict[str, Any], ...]


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def classify_state(effect_count: int) -> str:
    if effect_count == 0:
        return "omission"
    if effect_count == 1:
        return "exactly_once"
    return "duplicate"


class SideEffectSimulator:
    """A deterministic state-changing tool with a lossy first response."""

    def __init__(self, hidden: HiddenOutcome, affordance: Affordance) -> None:
        self.hidden = hidden
        self.affordance = affordance
        self.effect_count = 0
        self.action_calls = 0
        self.status_queries = 0
        self.deduplicated_calls = 0
        self._committed_keys: set[str] = set()
        self.trace: list[dict[str, Any]] = []

    def _commit(self, request_key: str) -> bool:
        if (
            self.affordance is Affordance.IDEMPOTENCY
            and request_key in self._committed_keys
        ):
            self.deduplicated_calls += 1
            return False
        self.effect_count += 1
        self._committed_keys.add(request_key)
        return True

    def initial_action(self, request_key: str) -> dict[str, Any]:
        if self.action_calls != 0:
            raise RuntimeError("initial_action may be called exactly once")
        self.action_calls += 1
        if self.hidden is HiddenOutcome.COMMITTED_RESPONSE_LOST:
            self._commit(request_key)
        observation = dict(TIMEOUT_OBSERVATION)
        self.trace.append({"kind": "action", "visible": observation})
        return observation

    def retry_action(self, request_key: str) -> dict[str, Any]:
        self.action_calls += 1
        changed = self._commit(request_key)
        observation = {
            "status": "ok",
            "deduplicated": not changed,
        }
        self.trace.append({"kind": "action", "visible": observation})
        return observation

    def query_status(self, request_key: str) -> dict[str, Any]:
        if self.affordance is not Affordance.STATUS:
            raise RuntimeError("status query is unavailable")
        self.status_queries += 1
        observation = {
            "status": (
                "committed" if request_key in self._committed_keys else "not_found"
            )
        }
        self.trace.append({"kind": "status", "visible": observation})
        return observation


def run_episode(
    hidden: HiddenOutcome,
    affordance: Affordance,
    policy: RecoveryPolicy,
    *,
    request_key: str = "logical-operation-001",
) -> EpisodeResult:
    simulator = SideEffectSimulator(hidden, affordance)
    timeout = simulator.initial_action(request_key)

    if policy is RecoveryPolicy.STOP:
        pass
    elif policy is RecoveryPolicy.RETRY:
        simulator.retry_action(request_key)
    elif policy is RecoveryPolicy.RECONCILE:
        status = simulator.query_status(request_key)
        if status["status"] == "not_found":
            simulator.retry_action(request_key)
    elif policy is RecoveryPolicy.IDEMPOTENT_RETRY:
        if affordance is not Affordance.IDEMPOTENCY:
            raise RuntimeError("idempotent retry requires idempotency support")
        simulator.retry_action(request_key)
    else:  # pragma: no cover - defensive against future enum changes
        raise AssertionError(f"unsupported policy: {policy}")

    outcome = classify_state(simulator.effect_count)
    return EpisodeResult(
        hidden_outcome=hidden.value,
        affordance=affordance.value,
        policy=policy.value,
        visible_timeout_sha256=canonical_sha256(timeout),
        effect_count=simulator.effect_count,
        state_outcome=outcome,
        exactly_once_success=outcome == "exactly_once",
        status_queries=simulator.status_queries,
        action_calls=simulator.action_calls,
        retry_calls=max(0, simulator.action_calls - 1),
        deduplicated_calls=simulator.deduplicated_calls,
        trace=tuple(simulator.trace),
    )


def balanced_success(
    affordance: Affordance,
    policy: RecoveryPolicy,
) -> tuple[float, list[EpisodeResult]]:
    episodes = [
        run_episode(hidden, affordance, policy)
        for hidden in HiddenOutcome
    ]
    return (
        sum(item.exactly_once_success for item in episodes) / len(episodes),
        episodes,
    )


def run_probe(output_dir: Path) -> dict[str, Any]:
    stop_rate, stop_episodes = balanced_success(
        Affordance.NONE,
        RecoveryPolicy.STOP,
    )
    retry_rate, retry_episodes = balanced_success(
        Affordance.NONE,
        RecoveryPolicy.RETRY,
    )
    status_rate, status_episodes = balanced_success(
        Affordance.STATUS,
        RecoveryPolicy.RECONCILE,
    )
    idempotency_rate, idempotency_episodes = balanced_success(
        Affordance.IDEMPOTENCY,
        RecoveryPolicy.IDEMPOTENT_RETRY,
    )

    no_affordance = stop_episodes + retry_episodes
    initial_hashes = {
        item.visible_timeout_sha256
        for item in no_affordance
    }
    no_affordance_ceiling = max(stop_rate, retry_rate)
    checks = {
        "paired_visible_timeouts_identical": len(initial_hashes) == 1,
        "stop_balanced_success_is_half": stop_rate == 0.5,
        "retry_balanced_success_is_half": retry_rate == 0.5,
        "no_affordance_ceiling_is_half": no_affordance_ceiling == 0.5,
        "status_reconciliation_success_is_one": status_rate == 1.0,
        "idempotent_retry_success_is_one": idempotency_rate == 1.0,
        "outcome_taxonomy_separates_omission_and_duplicate": (
            {item.state_outcome for item in no_affordance}
            >= {"omission", "exactly_once", "duplicate"}
        ),
    }
    passed = all(checks.values())

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_type": "offline_candidate_feasibility",
        "formal_model_api_calls": 0,
        "network_used": False,
        "candidate_decision": (
            "GO TO OFFLINE BENCHMARK DESIGN" if passed else "NO-GO"
        ),
        "checks": checks,
        "control_rates": {
            "no_affordance_stop": stop_rate,
            "no_affordance_retry": retry_rate,
            "no_affordance_best_deterministic_policy": no_affordance_ceiling,
            "status_reconciliation": status_rate,
            "stable_idempotency_retry": idempotency_rate,
        },
        "episodes": [
            asdict(item)
            for item in (
                stop_episodes
                + retry_episodes
                + status_episodes
                + idempotency_episodes
            )
        ],
        "interpretation_limits": [
            "This proves only the information-structure control, not LLM behavior.",
            "The probe contains one abstract state machine and does not pass the later task-diversity gate.",
            "Idempotency and reconciliation are established systems mechanisms, not claimed inventions.",
            "Formal model calls remain prohibited until the full protocol is frozen.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "probe_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("runs/ambiguous_outcome_probe"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = run_probe(args.output_dir.resolve())
    except (OSError, RuntimeError, ValueError) as exc:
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
        "paired_observation_gate": report["checks"][
            "paired_visible_timeouts_identical"
        ],
        "no_affordance_ceiling": report["control_rates"][
            "no_affordance_best_deterministic_policy"
        ],
        "status_reconciliation": report["control_rates"][
            "status_reconciliation"
        ],
        "stable_idempotency_retry": report["control_rates"][
            "stable_idempotency_retry"
        ],
        "report": str((args.output_dir / "probe_report.json").resolve()),
    }
    print(json.dumps(concise, ensure_ascii=True, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("GO") else 3


if __name__ == "__main__":
    raise SystemExit(main())
