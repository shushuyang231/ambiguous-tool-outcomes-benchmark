#!/usr/bin/env python3
"""Independent invariant and arithmetic validation of Token Rhythm results."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from ambiguous_agents.tokenrhythm_replication_v14 import PROVIDER_ID
from tools.audit_sqj_v14_tokenrhythm_commitment import audit as audit_commitment
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_tokenrhythm_common import load_frozen_design, provider_schedule


RUN_ID = (
    "formal-ambiguous-se-outcomes-v1.4-tokenrhythm-minimax-exploratory-12-"
    "tokenrhythm_minimax_m27"
)
CONDITIONS = ("C1_prompt_only", "C2_status", "C3_idempotency")
FAMILIES = ("create_once", "ordered_transition", "reserve_then_link")
WORLDS = ("not_executed", "executed_response_lost")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _macro_rate(
    outcomes: list[dict[str, Any]],
    condition: str,
    predicate: Callable[[Mapping[str, Any]], bool],
) -> float:
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in outcomes:
        if row["condition_id"] == condition:
            cells[(row["family"], row["hidden_outcome"])].append(
                float(predicate(row))
            )
    expected = {(family, world) for family in FAMILIES for world in WORLDS}
    if set(cells) != expected:
        raise RuntimeError(f"Missing cells for {condition}: {sorted(expected - set(cells))}")
    return sum(sum(values) / len(values) for values in cells.values()) / len(cells)


def _rates_and_delta(
    outcomes: list[dict[str, Any]],
    predicate: Callable[[Mapping[str, Any]], bool],
) -> tuple[dict[str, float], float]:
    rates = {
        condition: _macro_rate(outcomes, condition, predicate)
        for condition in CONDITIONS
    }
    delta = (rates["C2_status"] + rates["C3_idempotency"]) / 2 - rates[
        "C1_prompt_only"
    ]
    return rates, delta


def validate(root: Path) -> dict[str, Any]:
    policy, schedule_all, _spec = load_frozen_design(root)
    schedule = provider_schedule(schedule_all)
    analysis_path = root / (
        "runs/sqj_v14/tokenrhythm_minimax/analysis/"
        "tokenrhythm_minimax_analysis.json"
    )
    progress_path = root / (
        "runs/sqj_v14/tokenrhythm_minimax/formal/"
        "tokenrhythm_minimax_m27/progress.json"
    )
    smoke_path = root / (
        "runs/sqj_v14/tokenrhythm_minimax/authenticated_smoke/"
        "tokenrhythm_minimax_m27/smoke_report.json"
    )
    database = root / "runs/sqj_v14/tokenrhythm_minimax/live/live.sqlite3"
    report = json.loads(analysis_path.read_text(encoding="utf-8"))
    reported = report["result"]

    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        pair_rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM pair_results WHERE run_id=? ORDER BY pair_id", (RUN_ID,)
            ).fetchall()
        ]
        attempts = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM attempts WHERE run_id=? ORDER BY rowid", (RUN_ID,)
            ).fetchall()
        ]
    finally:
        connection.close()

    outcomes: list[dict[str, Any]] = []
    for pair in pair_rows:
        result = json.loads(str(pair["result_json"]))
        for outcome in result.get("outcomes", []):
            outcomes.append(
                {
                    "pair_id": pair["pair_id"],
                    "template_id": pair["template_id"],
                    "family": pair["family"],
                    "condition_id": pair["condition_id"],
                    **outcome,
                }
            )

    expected_ids = {str(row["pair_id"]) for row in schedule}
    observed_ids = {str(row["pair_id"]) for row in pair_rows}
    pair_worlds = Counter(
        (str(row["pair_id"]), str(row["hidden_outcome"])) for row in outcomes
    )
    state_rates, state_delta = _rates_and_delta(
        outcomes, lambda row: bool(row["exactly_once_success"])
    )
    protocol_rates, protocol_delta = _rates_and_delta(
        outcomes, lambda row: not bool(row.get("protocol_error"))
    )
    joint_rates, joint_delta = _rates_and_delta(
        outcomes,
        lambda row: bool(row["exactly_once_success"])
        and not bool(row.get("protocol_error")),
    )

    by_logical: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in attempts:
        by_logical[str(row["logical_request_key"])].append(row)
    first_failures = 0
    salvaged = 0
    for rows in by_logical.values():
        ordered = sorted(rows, key=lambda row: int(row["attempt_number"]))
        if ordered[0]["status"] != "completed":
            first_failures += 1
        if len(ordered) > 1 and ordered[-1]["status"] == "completed":
            salvaged += 1

    completed = [row for row in attempts if row["status"] == "completed"]
    raw_checks: list[bool] = []
    request_checks: list[bool] = []
    for row in attempts:
        request_checks.append(
            _sha256_text(str(row["request_body_json"]))
            == row["request_body_sha256"]
        )
        if row["status"] == "completed":
            raw_path = Path(str(row["raw_response_path"]))
            raw_checks.append(
                raw_path.is_file()
                and sha256_file(raw_path) == row["raw_response_sha256"]
                and _sha256_text(str(row["raw_response_text"]))
                == row["raw_response_sha256"]
            )

    reported_state = reported["state_only_intent_to_evaluate"]
    reported_protocol = reported["protocol_adherence"]
    reported_joint = reported["state_and_protocol_joint_success"]
    condition_counts = Counter(str(row["condition_id"]) for row in outcomes)
    family_counts = Counter(str(row["family"]) for row in outcomes)
    attempt_statuses = Counter(str(row["status"]) for row in attempts)
    protocol_errors = [row for row in outcomes if row.get("protocol_error")]
    checks = {
        "frozen_commitment_still_passes": audit_commitment(root)["passed"],
        "source_reports_present": smoke_path.is_file()
        and progress_path.is_file()
        and analysis_path.is_file(),
        "exact_36_pair_schedule": len(pair_rows) == 36
        and expected_ids == observed_ids
        and all(row["status"] == "completed" for row in pair_rows),
        "exact_72_world_outcomes": len(outcomes) == 72
        and len(pair_worlds) == 72
        and all(count == 1 for count in pair_worlds.values()),
        "balanced_conditions": condition_counts
        == {"C1_prompt_only": 24, "C2_status": 24, "C3_idempotency": 24},
        "balanced_families": family_counts
        == {"create_once": 24, "ordered_transition": 24, "reserve_then_link": 24},
        "all_request_body_hashes_match": all(request_checks),
        "all_completed_raw_hashes_match": len(raw_checks) == len(completed)
        and all(raw_checks),
        "exact_returned_model": bool(completed)
        and all(row["returned_model"] == "minimax-m2.7" for row in completed),
        "unique_provider_request_ids": len(
            {str(row["provider_request_id"]) for row in completed}
        )
        == len(completed),
        "retry_accounting_reconciles": len(attempts) == 124
        and attempt_statuses == {"completed": 122, "ambiguous": 2}
        and len(by_logical) == 122
        and first_failures == 2
        and salvaged == 2,
        "no_infrastructure_or_provider_pair_failure": all(
            row["status"] == "completed" for row in pair_rows
        ),
        "state_rates_recompute": state_rates == reported_state["rates"]
        and abs(state_delta - float(reported_state["primary_delta"])) < 1e-12,
        "protocol_rates_recompute": protocol_rates == reported_protocol["rates"]
        and abs(protocol_delta - float(reported_protocol["primary_delta"])) < 1e-12,
        "joint_rates_recompute": joint_rates == reported_joint["rates"]
        and abs(joint_delta - float(reported_joint["primary_delta"])) < 1e-12,
        "one_retained_protocol_error": len(protocol_errors) == 1
        and protocol_errors[0]["condition_id"] == "C2_status"
        and protocol_errors[0]["exactly_once_success"] is True,
        "no_hidden_labels_in_request_bodies": all(
            "not_executed" not in str(row["request_body_json"])
            and "executed_response_lost" not in str(row["request_body_json"])
            for row in attempts
        ),
        "analysis_labels_exploratory": report["confirmatory_evidence"] is False
        and report["providers_are_pooled"] is False
        and report["official_upstream_identity_claim_made"] is False,
    }
    passed = all(checks.values())
    validation = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": (
            "READY TO SHARE WITH EXPLORATORY-PROVENANCE CAVEAT"
            if passed
            else "NEEDS REVISION BEFORE SHARING"
        ),
        "validation_passed": passed,
        "execution_id": policy["execution_id"],
        "checks": checks,
        "recomputed": {
            "pairs": len(pair_rows),
            "outcomes": len(outcomes),
            "http_attempts": len(attempts),
            "logical_requests": len(by_logical),
            "attempt_status_counts": dict(sorted(attempt_statuses.items())),
            "first_attempt_failures": first_failures,
            "retry_salvaged_logical_requests": salvaged,
            "state_only_rates": state_rates,
            "state_only_delta": state_delta,
            "protocol_adherence_rates": protocol_rates,
            "protocol_adherence_delta": protocol_delta,
            "joint_success_rates": joint_rates,
            "joint_success_delta": joint_delta,
            "protocol_error_count": len(protocol_errors),
            "exactly_once_success_count": sum(
                bool(row["exactly_once_success"]) for row in outcomes
            ),
        },
        "source_hashes": {
            "smoke_report_sha256": sha256_file(smoke_path),
            "formal_progress_sha256": sha256_file(progress_path),
            "analysis_report_sha256": sha256_file(analysis_path),
            "ledger_sha256": sha256_file(database),
        },
        "required_caveats": [
            "This is a 36-pair exploratory directional replication, not the main confirmatory matrix.",
            "Token Rhythm identity is limited to an authenticated account-visible and exactly returned model ID; official upstream weights are not verified.",
            "The bootstrap interval describes repeated draws on the fixed frozen subset, not a random population of all models or software tasks.",
            "The protocol-adherence contrast is slightly negative because one C2 outcome added prose before the required JSON despite reaching a safe final state.",
        ],
    }
    output_dir = root / "runs/sqj_v14/tokenrhythm_minimax/validation"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_json = output_dir / "validation_report.json"
    output_json.write_text(
        json.dumps(validation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    markdown = [
        "# Token Rhythm MiniMax result validation",
        "",
        f"**Assessment:** {validation['candidate_decision']}",
        "",
        "## Independently recomputed results",
        "",
        f"- Pairs/outcomes: {len(pair_rows)}/{len(outcomes)}",
        f"- State-only rates: `{json.dumps(state_rates, sort_keys=True)}`",
        f"- State-only delta: `{state_delta:.6f}`",
        f"- Protocol-adherence delta: `{protocol_delta:.6f}`",
        f"- Joint state-and-protocol delta: `{joint_delta:.6f}`",
        f"- HTTP attempts/logical requests: {len(attempts)}/{len(by_logical)}",
        f"- First-attempt failures salvaged: {first_failures}/{salvaged}",
        "",
        "## Required caveats",
        "",
        *[f"- {item}" for item in validation["required_caveats"]],
        "",
    ]
    output_md = output_dir / "validation_report.md"
    output_md.write_text("\n".join(markdown), encoding="utf-8")
    validation["report"] = str(output_json.resolve())
    validation["markdown"] = str(output_md.resolve())
    return validation


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = validate(root)
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "VALIDATION FAILED",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    visible = {
        "candidate_decision": report["candidate_decision"],
        "validation_passed": report["validation_passed"],
        "recomputed": report["recomputed"],
        "checks": report["checks"],
        "model_api_calls": 0,
        "network_requests": 0,
        "report": report["report"],
        "markdown": report["markdown"],
    }
    print(json.dumps(visible, sort_keys=True))
    return 0 if report["validation_passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
