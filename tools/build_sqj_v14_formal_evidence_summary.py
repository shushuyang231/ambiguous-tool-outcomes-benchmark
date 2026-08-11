#!/usr/bin/env python3
"""Build a bounded, source-hashed evidence table for the v1.4 paper report."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from tools.protocol_freeze_audit import sha256_file


QWEN_REPORT = Path("runs/sqj_v14/final/qwen_confirmatory_analysis.json")
REPLICATION_REPORT = Path(
    "runs/sqj_v14/glm_deepseek_replication/validation/replication_validation.json"
)
DEFAULT_OUTPUT = Path(
    "runs/sqj_v14/glm_deepseek_replication/validation/formal_evidence_summary.json"
)


class EvidenceSummaryError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _state_row(
    *,
    provider_id: str,
    provider_label: str,
    evidence_role: str,
    source_id: str,
    formal_pairs: int,
    templates: int,
    repetitions: int,
    rates: Mapping[str, Any],
    delta: float,
    frozen_ci: list[float],
    task_sampling_ci: list[float] | None,
) -> list[dict[str, Any]]:
    rows = []
    labels = {
        "C1_prompt_only": "C1 Prompt only",
        "C2_status": "C2 Status query",
        "C3_idempotency": "C3 Idempotency key",
    }
    for condition_id, condition_label in labels.items():
        rows.append(
            {
                "provider_id": provider_id,
                "provider_label": provider_label,
                "evidence_role": evidence_role,
                "source_id": source_id,
                "condition_id": condition_id,
                "condition_label": condition_label,
                "state_beosr": float(rates[condition_id]),
                "primary_delta": float(delta),
                "frozen_ci_low": float(frozen_ci[0]),
                "frozen_ci_high": float(frozen_ci[1]),
                "task_sampling_ci_low": (
                    float(task_sampling_ci[0]) if task_sampling_ci else None
                ),
                "task_sampling_ci_high": (
                    float(task_sampling_ci[1]) if task_sampling_ci else None
                ),
                "formal_pairs": formal_pairs,
                "templates": templates,
                "repetitions": repetitions,
            }
        )
    return rows


def build_summary(root: Path) -> dict[str, Any]:
    qwen_path = root / QWEN_REPORT
    replication_path = root / REPLICATION_REPORT
    qwen = _read_json(qwen_path)
    replication = _read_json(replication_path)
    if qwen.get("candidate_decision") != "QWEN CONFIRMATORY ANALYSIS COMPLETE - GO TO ERROR ANALYSIS":
        raise EvidenceSummaryError("Qwen confirmatory analysis is not complete")
    if not all((qwen.get("checks") or {}).values()):
        raise EvidenceSummaryError("Qwen confirmatory integrity checks did not all pass")
    if replication.get("all_core_integrity_checks_pass") is not True:
        raise EvidenceSummaryError("Replication validation did not pass")
    if replication.get("confirmatory_primary_changed") is not False:
        raise EvidenceSummaryError("Replication validation changed the frozen primary")

    qwen_primary = qwen["primary_intent_to_evaluate"]
    state_rates = _state_row(
        provider_id="aliyun_qwen_beijing",
        provider_label="Alibaba Qwen Plus",
        evidence_role="main_confirmatory_endpoint",
        source_id="qwen_confirmatory",
        formal_pairs=int(qwen["intent_to_evaluate_pairs"]),
        templates=81,
        repetitions=3,
        rates=qwen_primary["beosr"],
        delta=float(qwen_primary["primary_delta"]),
        frozen_ci=list(qwen_primary["bootstrap"]["ci_95"]),
        task_sampling_ci=None,
    )
    provider_labels = {
        "aliyun_glm_beijing": "Alibaba-served GLM-5.2",
        "deepseek_official": "DeepSeek official",
    }
    evidence_roles = {
        "aliyun_glm_beijing": "same_platform_cross_model_directional_replication",
        "deepseek_official": "independent_source_directional_replication",
    }
    protocol_rows: list[dict[str, Any]] = []
    evidence_rows: list[dict[str, Any]] = [
        {
            "provider_id": "aliyun_qwen_beijing",
            "provider_label": "Alibaba Qwen Plus",
            "evidence_role": "main_confirmatory_endpoint",
            "formal_pairs": int(qwen["intent_to_evaluate_pairs"]),
            "completed_pairs": int(qwen["completed_response_pairs"]),
            "templates": 81,
            "primary_delta": float(qwen_primary["primary_delta"]),
            "frozen_ci_low": float(qwen_primary["bootstrap"]["ci_95"][0]),
            "frozen_ci_high": float(qwen_primary["bootstrap"]["ci_95"][1]),
            "task_sampling_ci_low": None,
            "task_sampling_ci_high": None,
            "source_id": "qwen_confirmatory",
        }
    ]
    for provider_id in ("aliyun_glm_beijing", "deepseek_official"):
        item = replication["providers"][provider_id]
        primary = item["independent_confirmatory_recomputation"]
        hierarchy = item["exploratory_hierarchical_bootstrap"]
        state_rates.extend(
            _state_row(
                provider_id=provider_id,
                provider_label=provider_labels[provider_id],
                evidence_role=evidence_roles[provider_id],
                source_id="replication_validation",
                formal_pairs=36,
                templates=6,
                repetitions=2,
                rates=primary["state_beosr"],
                delta=float(primary["primary_delta"]),
                frozen_ci=list(primary["frozen_repeat_bootstrap"]["ci_95"]),
                task_sampling_ci=list(hierarchy["ci_95"]),
            )
        )
        evidence_rows.append(
            {
                "provider_id": provider_id,
                "provider_label": provider_labels[provider_id],
                "evidence_role": evidence_roles[provider_id],
                "formal_pairs": 36,
                "completed_pairs": 36,
                "templates": 6,
                "primary_delta": float(primary["primary_delta"]),
                "frozen_ci_low": float(
                    primary["frozen_repeat_bootstrap"]["ci_95"][0]
                ),
                "frozen_ci_high": float(
                    primary["frozen_repeat_bootstrap"]["ci_95"][1]
                ),
                "task_sampling_ci_low": float(hierarchy["ci_95"][0]),
                "task_sampling_ci_high": float(hierarchy["ci_95"][1]),
                "source_id": "replication_validation",
            }
        )
        for condition in item["condition_summary"]:
            protocol_rows.append(
                {
                    "provider_id": provider_id,
                    "provider_label": provider_labels[provider_id],
                    "condition_id": condition["condition_id"],
                    "condition_label": {
                        "C1_prompt_only": "C1 Prompt only",
                        "C2_status": "C2 Status query",
                        "C3_idempotency": "C3 Idempotency key",
                    }[condition["condition_id"]],
                    "state_beosr": float(condition["state_beosr_macro"]),
                    "protocol_clean_rate": float(
                        condition["protocol_clean_rate_macro"]
                    ),
                    "state_and_protocol_clean_rate": float(
                        condition["state_and_protocol_clean_rate_macro"]
                    ),
                    "protocol_errors": int(condition["protocol_errors"]),
                    "outcomes": int(condition["outcomes"]),
                    "source_id": "replication_validation",
                }
            )

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": "FORMAL EVIDENCE SUMMARY READY - CLAIM MUST REMAIN NARROW",
        "analysis_role": "report_packaging_only_no_new_confirmatory_test",
        "sources": {
            "qwen_confirmatory": {
                "path": str(QWEN_REPORT).replace("\\", "/"),
                "sha256": sha256_file(qwen_path),
            },
            "replication_validation": {
                "path": str(REPLICATION_REPORT).replace("\\", "/"),
                "sha256": sha256_file(replication_path),
            },
            "builder": {
                "path": "tools/build_sqj_v14_formal_evidence_summary.py",
                "sha256": sha256_file(Path(__file__).resolve()),
            },
        },
        "state_rates": state_rates,
        "evidence_summary": evidence_rows,
        "replication_protocol_sensitivity": protocol_rows,
        "supported_claim": (
            "Status-query and idempotency affordances improve exactly-once "
            "environment-state outcomes on the synthetic benchmark."
        ),
        "unsupported_claims": [
            "Uniformly reliable structured final responses",
            "An internal model mechanism",
            "Provider ranking",
            "Broad provider-level generalization",
        ],
        "model_api_calls": 0,
        "network_requests": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        report = build_summary(root)
        output = root / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "FORMAL EVIDENCE SUMMARY FAILED",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                sort_keys=True,
            )
        )
        return 2
    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "state_rows": len(report["state_rates"]),
                "protocol_sensitivity_rows": len(
                    report["replication_protocol_sensitivity"]
                ),
                "model_api_calls": 0,
                "network_requests": 0,
                "output": str(output.resolve()),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
