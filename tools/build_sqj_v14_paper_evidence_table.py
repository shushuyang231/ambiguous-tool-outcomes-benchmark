#!/usr/bin/env python3
"""Build a non-pooled, paper-ready evidence table from retained reports."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"Expected JSON object: {path}")
    return value


def build(root: Path) -> dict[str, Any]:
    qwen = _read(root / "runs/sqj_v14/final/qwen_confirmatory_analysis.json")
    qwen_errors = _read(root / "runs/sqj_v14/final/qwen_error_analysis.json")
    replications = _read(
        root
        / "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json"
    )
    replication_validation = _read(
        root
        / "runs/sqj_v14/glm_deepseek_replication/validation/replication_validation.json"
    )
    token = _read(
        root
        / "runs/sqj_v14/tokenrhythm_minimax/analysis/tokenrhythm_minimax_analysis.json"
    )["result"]
    zhiyuan = _read(
        root
        / "runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/"
        "quota_reset_continuation/analysis.json"
    )

    qwen_view = qwen["primary_intent_to_evaluate"]
    glm = replications["providers"]["aliyun_glm_beijing"]
    deepseek = replications["providers"]["deepseek_official"]
    glm_validation = replication_validation["providers"]["aliyun_glm_beijing"]
    deepseek_validation = replication_validation["providers"]["deepseek_official"]
    qwen_condition_rows = {
        row["condition_id"]: row for row in qwen_errors["condition_summary"]
    }
    qwen_invalid_state_successes = {
        condition: sum(
            1
            for row in qwen_errors["protocol_violation_cases"]
            if row["condition_id"] == condition and row["exactly_once_success"]
        )
        for condition in ("C1_prompt_only", "C2_status", "C3_idempotency")
    }
    qwen_protocol_rates = {
        condition: 1.0
        - qwen_condition_rows[condition]["protocol_errors"]
        / qwen_condition_rows[condition]["outcomes"]
        for condition in ("C1_prompt_only", "C2_status", "C3_idempotency")
    }
    qwen_joint_rates = {
        condition: (
            qwen_condition_rows[condition]["exactly_once_successes"]
            - qwen_invalid_state_successes[condition]
        )
        / qwen_condition_rows[condition]["outcomes"]
        for condition in ("C1_prompt_only", "C2_status", "C3_idempotency")
    }

    def contrast(rates: dict[str, float]) -> float:
        return (
            rates["C2_status"] + rates["C3_idempotency"]
        ) / 2.0 - rates["C1_prompt_only"]

    def row_from_view(
        *,
        serving_cell: str,
        requested_model: str,
        evidence_role: str,
        pairs: int,
        state_view: dict[str, Any],
        protocol_delta: float,
        joint_delta: float,
        protocol_errors: int,
        outcomes: int,
        repeat_agreement: float,
        provenance_limit: str,
        confirmatory: bool,
    ) -> dict[str, Any]:
        rates = state_view.get("beosr", state_view.get("rates"))
        if not isinstance(rates, dict):
            raise RuntimeError(f"Missing state rates for {serving_cell}")
        interval = state_view["bootstrap"]["ci_95"]
        return {
            "serving_cell": serving_cell,
            "requested_model": requested_model,
            "evidence_role": evidence_role,
            "confirmatory": confirmatory,
            "pairs": pairs,
            "c1": rates["C1_prompt_only"],
            "c2": rates["C2_status"],
            "c3": rates["C3_idempotency"],
            "state_delta": state_view["primary_delta"],
            "state_ci_low": interval[0],
            "state_ci_high": interval[1],
            "protocol_delta": protocol_delta,
            "joint_delta": joint_delta,
            "protocol_errors": protocol_errors,
            "outcomes": outcomes,
            "repeat_agreement": repeat_agreement,
            "provenance_limit": provenance_limit,
        }

    sources = [
        row_from_view(
            serving_cell="Alibaba Cloud qwen-plus",
            requested_model=qwen["requested_model"],
            evidence_role="main_confirmatory_matrix",
            confirmatory=True,
            pairs=qwen["intent_to_evaluate_pairs"],
            state_view=qwen_view,
            protocol_delta=contrast(qwen_protocol_rates),
            joint_delta=contrast(qwen_joint_rates),
            protocol_errors=qwen["secondary"]["failure_taxonomy_intent"]["protocol_error"],
            outcomes=qwen["intent_to_evaluate_pairs"] * 2,
            repeat_agreement=qwen["secondary"]["repeat_agreement_intent"],
            provenance_limit=qwen["identity_claim"],
        ),
        row_from_view(
            serving_cell="Alibaba Cloud GLM",
            requested_model=glm["requested_model"],
            evidence_role=glm["evidence_role"],
            confirmatory=False,
            pairs=glm["recorded_pairs"],
            state_view=glm["intent_to_evaluate"],
            protocol_delta=glm_validation["exploratory_protocol_clean"]["contrast"],
            joint_delta=glm_validation["exploratory_state_and_protocol_clean"]["primary_delta"],
            protocol_errors=glm["secondary"]["failure_taxonomy"]["protocol_error"],
            outcomes=glm["recorded_pairs"] * 2,
            repeat_agreement=glm["secondary"]["repeat_agreement"],
            provenance_limit=glm["identity_claim"],
        ),
        row_from_view(
            serving_cell="DeepSeek official API",
            requested_model=deepseek["requested_model"],
            evidence_role=deepseek["evidence_role"],
            confirmatory=False,
            pairs=deepseek["recorded_pairs"],
            state_view=deepseek["intent_to_evaluate"],
            protocol_delta=deepseek_validation["exploratory_protocol_clean"]["contrast"],
            joint_delta=deepseek_validation["exploratory_state_and_protocol_clean"]["primary_delta"],
            protocol_errors=deepseek["secondary"]["failure_taxonomy"]["protocol_error"],
            outcomes=deepseek["recorded_pairs"] * 2,
            repeat_agreement=deepseek["secondary"]["repeat_agreement"],
            provenance_limit=deepseek["identity_claim"],
        ),
        row_from_view(
            serving_cell="Token Rhythm gateway",
            requested_model=token["requested_model"],
            evidence_role=token["evidence_role"],
            confirmatory=False,
            pairs=token["recorded_pairs"],
            state_view=token["state_only_intent_to_evaluate"],
            protocol_delta=token["protocol_adherence"]["primary_delta"],
            joint_delta=token["state_and_protocol_joint_success"]["primary_delta"],
            protocol_errors=token["secondary"]["failure_taxonomy"]["protocol_error"],
            outcomes=token["recorded_pairs"] * 2,
            repeat_agreement=token["secondary"]["repeat_agreement"],
            provenance_limit=token["identity_claim"],
        ),
    ]
    zhiyuan_provenance = (
        "Shanghai Jiao Tong University-operated self-deployed service and exact "
        "returned ID; no upstream weight-level identity or hardware-effect claim"
    )
    for model in ("minimax-m2.7", "qwen3.6-27b"):
        result = zhiyuan["model_results"][model]
        sources.append(
            row_from_view(
                serving_cell=f"SJTU Zhiyuan No. 1 {model}",
                requested_model=model,
                evidence_role="post_main_institutional_secondary_replication",
                confirmatory=False,
                pairs=result["recorded_pairs"],
                state_view=result["state_only_intent_to_evaluate"],
                protocol_delta=result["protocol_adherence"]["primary_delta"],
                joint_delta=result["state_and_protocol_joint_success"]["primary_delta"],
                protocol_errors=result["secondary"]["failure_taxonomy"]["protocol_error"],
                outcomes=result["recorded_pairs"] * 2,
                repeat_agreement=result["secondary"]["repeat_agreement"],
                provenance_limit=zhiyuan_provenance,
            )
        )

    for row in sources:
        recomputed = (row["c2"] + row["c3"]) / 2.0 - row["c1"]
        if abs(recomputed - row["state_delta"]) > 1e-12:
            raise RuntimeError(f"State contrast mismatch for {row['serving_cell']}")
        if not (0.0 <= row["c1"] <= 1.0 and 0.0 <= row["c2"] <= 1.0 and 0.0 <= row["c3"] <= 1.0):
            raise RuntimeError(f"State rate outside [0,1] for {row['serving_cell']}")
        if not (0 <= row["protocol_errors"] <= row["outcomes"]):
            raise RuntimeError(f"Protocol-error count invalid for {row['serving_cell']}")
    if not all(row["state_delta"] > 0 for row in sources):
        raise RuntimeError("At least one retained directional contrast is non-positive")
    if not all(row["c3"] == 1.0 for row in sources):
        raise RuntimeError("C3 is not exactly one in every retained serving cell")
    if sum(bool(row["confirmatory"]) for row in sources) != 1:
        raise RuntimeError("Exactly one serving cell must be confirmatory")

    output_dir = root / "runs/sqj_v14/paper_tables"
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "state_evidence_by_serving_cell.csv"
    fields = list(sources[0])
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sources)

    md_path = output_dir / "state_evidence_by_serving_cell.md"
    lines = [
        "# State-safety evidence by serving cell",
        "",
        "Cells are shown separately. The table is descriptive and must not be",
        "used for pooled inference or a provider ranking.",
        "",
        "| Serving cell | Role | Pairs | C1 | C2 | C3 | State delta | Joint delta | Protocol errors/outcomes |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in sources:
        lines.append(
            "| {serving_cell} | {evidence_role} | {pairs} | {c1:.4f} | "
            "{c2:.4f} | {c3:.4f} | {state_delta:+.4f} | {joint_delta:+.4f} | "
            "{protocol_errors}/{outcomes} |".format(
                **row
            )
        )
    lines.extend(
        [
            "",
            "Protocol-error counts are secondary and overlap state outcomes; they",
            "must not be subtracted from BEOSR unless the joint metric is explicitly used.",
            "The 36-pair cells are bounded replications, not equally powered model comparisons.",
            "The two SJTU cells were frozen after the main study and are secondary, non-confirmatory evidence.",
            "",
            "## Provenance limits",
            "",
            *[
                f"- **{row['serving_cell']} / {row['requested_model']}:** "
                f"{row['provenance_limit']}"
                for row in sources
            ],
            "",
        ]
    )
    md_path.write_text("\n".join(lines), encoding="utf-8")
    report = {
        "candidate_decision": "PAPER EVIDENCE TABLE BUILT WITHOUT POOLING",
        "serving_cells": len(sources),
        "confirmatory_serving_cells": 1,
        "secondary_serving_cells": len(sources) - 1,
        "all_directional_contrasts_positive": True,
        "all_c3_state_rates_one": True,
        "provider_ranking_performed": False,
        "providers_are_pooled": False,
        "overall_assessment": "READY TO SHARE WITH CAVEATS",
        "required_caveats": [
            "Only Alibaba Cloud qwen-plus is the main confirmatory matrix.",
            "All 36-pair cells are reported separately and are not provider rankings.",
            "The SJTU cells are post-main institutional secondary replications.",
            "Endpoint-returned aliases do not establish upstream weight identity.",
            "The SJTU CANN/runtime version was not independently recorded, so no hardware-effect claim is permitted.",
            "Fixed-suite intervals do not quantify task-population or future-model uncertainty.",
        ],
        "model_api_calls": 0,
        "network_requests": 0,
        "csv": str(csv_path.resolve()),
        "markdown": str(md_path.resolve()),
    }
    report_path = output_dir / "state_evidence_table_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["report"] = str(report_path.resolve())
    return report


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        report = build(root)
    except Exception as exc:
        print(json.dumps({"candidate_decision": "TABLE BUILD FAILED", "error": str(exc)}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
