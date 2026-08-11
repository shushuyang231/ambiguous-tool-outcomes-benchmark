#!/usr/bin/env python3
"""Audit the Qwen protocol-classification correction without network use."""

from __future__ import annotations

import json
from pathlib import Path

from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.provider_adapters_v14 import load_provider_specs_v14
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.protocol_freeze_audit import sha256_file
from tools.run_sqj_v14_qwen_formal_protocol_aware import (
    COMMITMENT,
    MANIFEST,
    POLICY,
    SCHEDULE,
    TRANSPORT_POLICY,
    _json,
    _rows,
    audit_protocol_commitment,
    historic_protocol_observation,
    retry_prefix_snapshot,
    verify_retry_prefix,
)
from tools.run_sqj_v14_qwen_formal_with_transport_retry import (
    audit_commitment as audit_transport_commitment,
    source_boundary_snapshot,
    verify_source_boundary,
)


ROOT = Path(__file__).resolve().parents[1]
DATABASE = Path("runs/sqj_v14/live/live.sqlite3")
TRANSPORT_COMMITMENT = Path(
    "protocol/execution_commitment_sqj_v1_4_transport_retry.json"
)


def audit(root: Path = ROOT, database_path: Path | None = None) -> dict:
    value = _json(root / COMMITMENT)
    policy = _json(root / POLICY)
    transport_policy = _json(root / TRANSPORT_POLICY)
    schedule = [
        row
        for row in _rows(root / SCHEDULE)
        if row["provider_id"] == policy["provider_id"]
    ]
    schedule_by_id = {str(row["pair_id"]): row for row in schedule}
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    spec = load_provider_specs_v14(
        root / "configs/provider_plan_sqj_v1_4.json"
    )[policy["provider_id"]]
    ledger = InferenceRetryLedgerV14(database_path or (root / DATABASE))
    try:
        source = source_boundary_snapshot(ledger, str(policy["source_run_id"]))
        verify_source_boundary(source, transport_policy)
        retry = retry_prefix_snapshot(ledger, policy)
        verify_retry_prefix(retry, policy)
        historic = historic_protocol_observation(
            root=root,
            ledger=ledger,
            policy=policy,
            spec=spec,
            templates=templates,
            schedule_by_id=schedule_by_id,
        )
        boundary_ok = True
    except Exception:
        source = {}
        retry = {}
        historic = {}
        boundary_ok = False
    finally:
        ledger.close()
    commitment = audit_protocol_commitment(root)
    transport = audit_transport_commitment(root)
    checks = {
        "status_frozen": value.get("status") == "frozen",
        "parent_manifest_matches": value.get("parent_manifest_sha256")
        == sha256_file(root / MANIFEST),
        "parent_transport_commitment_matches": value.get(
            "parent_transport_retry_commitment_sha256"
        )
        == sha256_file(root / TRANSPORT_COMMITMENT),
        "parent_transport_commitment_passes": transport["passed"],
        "amendment_matches": value.get("amendment_id")
        == policy.get("amendment_id"),
        "qwen_alias_exact": value.get("requested_model") == "qwen-plus",
        "frozen_prefix_exact": boundary_ok,
        "historic_response_retained": bool(historic)
        and historic.get("pair_id")
        == policy["frozen_historic_protocol_violation"]["pair_id"],
        "historic_response_not_retried": value.get("historic_response_retried")
        is False,
        "fail_closed_zero_tools": value.get("multi_tool_execution_rule")
        == "fail_closed_execute_zero_tools",
        "request_body_unchanged": value.get("request_body_is_changed") is False,
        "outcome_selection_absent": value.get("outcome_based_selection") is False,
        "all_committed_hashes_match": commitment["checks"][
            "all_committed_hashes_match"
        ],
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "file_checks": commitment["file_checks"],
        "source_boundary": {
            key: item for key, item in source.items() if key != "pair_rows"
        },
        "retry_prefix": retry,
    }


def main() -> int:
    try:
        report = audit()
    except (OSError, ValueError, KeyError) as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO PROTOCOL-CORRECTION AUDIT",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": str(exc),
                }
            )
        )
        return 2
    decision = (
        "PROTOCOL CORRECTION FROZEN - GO TO QWEN FORMAL CONTINUATION"
        if report["passed"]
        else "NO-GO PROTOCOL-CORRECTION AUDIT"
    )
    print(
        json.dumps(
            {
                "candidate_decision": decision,
                "model_api_calls": 0,
                "network_requests": 0,
                "checks": report["checks"],
                "commitment_sha256": (
                    sha256_file(ROOT / COMMITMENT)
                    if (ROOT / COMMITMENT).is_file()
                    else None
                ),
            },
            sort_keys=True,
        )
    )
    return 0 if report["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
