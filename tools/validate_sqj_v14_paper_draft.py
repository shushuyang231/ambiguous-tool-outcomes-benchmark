from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "paper" / "draft_v0_1.md"
BIB = ROOT / "paper" / "references.bib"
LEDGER = ROOT / "paper" / "references_verified.md"
CLAIMS = ROOT / "paper" / "claim_contract_v0_1.md"
NOVELTY = ROOT / "paper" / "novelty_reaudit_2026-08-11.md"
REALISM_AUDIT = ROOT / "paper" / "realism_audit_2026-08-11.md"
REALISM_DECLARATION = ROOT / "paper" / "external_validity_audit_v0_1.json"
REALISM_REPORT = ROOT / "runs" / "sqj_v14" / "external_validity_audit" / "report.json"
ARTIFACT = ROOT / "paper" / "report_artifact_v0_1.json"
QWEN_WIDGET_SQL = ROOT / "paper" / "queries" / "qwen_family_condition.sql"
SERVING_WIDGET_SQL = ROOT / "paper" / "queries" / "serving_cells.sql"
CHART_MAP = ROOT / "paper" / "chart_map_v0_1.md"
ZHIYUAN_ATTRIBUTION = ROOT / "paper" / "sqj_submission" / "zhiyuan_service_attribution.txt"
QWEN = ROOT / "runs" / "sqj_v14" / "final" / "qwen_confirmatory_analysis.json"
QWEN_ERRORS = ROOT / "runs" / "sqj_v14" / "final" / "qwen_error_analysis.json"
REPLICATIONS = (
    ROOT
    / "runs"
    / "sqj_v14"
    / "glm_deepseek_replication"
    / "validation"
    / "replication_validation.json"
)
TOKENRHYTHM = (
    ROOT
    / "runs"
    / "sqj_v14"
    / "tokenrhythm_minimax"
    / "validation"
    / "validation_report.json"
)
ZHIYUAN = (
    ROOT
    / "runs"
    / "sqj_v14"
    / "zhiyuan_addition_sjtu_live"
    / "formal"
    / "quota_reset_continuation"
    / "analysis.json"
)
OUT_DIR = ROOT / "runs" / "sqj_v14" / "paper_draft_validation"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def close(actual: float, expected: float, tolerance: float = 5e-5) -> bool:
    return math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance)


def require_number(
    checks: dict[str, bool], name: str, actual: float, expected: float
) -> None:
    checks[name] = close(actual, expected)


def main() -> int:
    required_paths = [
        DRAFT,
        BIB,
        LEDGER,
        CLAIMS,
        NOVELTY,
        REALISM_AUDIT,
        REALISM_DECLARATION,
        REALISM_REPORT,
        ARTIFACT,
        QWEN_WIDGET_SQL,
        SERVING_WIDGET_SQL,
        CHART_MAP,
        ZHIYUAN_ATTRIBUTION,
        QWEN,
        QWEN_ERRORS,
        REPLICATIONS,
        TOKENRHYTHM,
        ZHIYUAN,
    ]
    missing = [str(path.relative_to(ROOT)) for path in required_paths if not path.exists()]
    if missing:
        raise SystemExit(f"Missing required files: {missing}")

    draft = DRAFT.read_text(encoding="utf-8")
    bib = BIB.read_text(encoding="utf-8")
    ledger = LEDGER.read_text(encoding="utf-8")
    qwen = load_json(QWEN)
    qwen_errors = load_json(QWEN_ERRORS)
    replications = load_json(REPLICATIONS)
    tokenrhythm = load_json(TOKENRHYTHM)
    zhiyuan = load_json(ZHIYUAN)
    artifact = load_json(ARTIFACT)

    checks: dict[str, bool] = {}
    errors: list[str] = []
    warnings: list[str] = []

    required_headings = [
        "# Abstract",
        "# 1 Introduction",
        "# 2 Related Work",
        "# 3 Research Questions and Hypotheses",
        "# 4 Method",
        "# 5 Experimental Setup",
        "# 6 Results",
        "# 7 Error Analysis",
        "# 8 Discussion",
        "# 9 Limitations and Threats to Validity",
        "# 10 Reproducibility and Artifact Availability",
        "# 11 Conclusion",
        "# References",
    ]
    for heading in required_headings:
        checks[f"heading::{heading}"] = heading in draft

    citation_keys = sorted(set(re.findall(r"@([A-Za-z][A-Za-z0-9_:-]+)", draft)))
    bib_keys = sorted(set(re.findall(r"@\w+\{([^,\s]+)", bib)))
    ledger_keys = sorted(set(re.findall(r"`([A-Za-z][A-Za-z0-9_:-]+)`", ledger)))
    unknown_bib = sorted(set(citation_keys) - set(bib_keys))
    unverified = sorted(set(citation_keys) - set(ledger_keys))
    checks["all_draft_citations_have_bib_entries"] = not unknown_bib
    checks["all_draft_citations_are_in_verified_ledger"] = not unverified
    if unknown_bib:
        errors.append(f"Draft citations missing from BibTeX: {unknown_bib}")
    if unverified:
        errors.append(f"Draft citations missing from verified ledger: {unverified}")

    checks["closest_new_work_is_cited"] = "@mansoor2026verified" in draft
    novelty_text = NOVELTY.read_text(encoding="utf-8")
    checks["closest_new_work_is_named_in_novelty_audit"] = "2608.02645" in novelty_text
    checks["submission_stage_novelty_boundary_present"] = all(
        fragment in novelty_text
        for fragment in (
            "2026-08-11",
            "ReliabilityBench",
            "TraceRoot",
            "observationally identical",
            "Revocation gate",
        )
    )
    realism_report = load_json(REALISM_REPORT)
    checks["external_validity_audit_passed"] = (
        realism_report.get("candidate_decision")
        == "PASS WITH EXPLICIT SYNTHETIC-REALISM BOUNDARY"
        and realism_report.get("model_api_calls") == 0
        and realism_report.get("network_requests") == 0
        and realism_report.get("contexts") == 27
        and realism_report.get("generated_templates") == 81
    )
    draft_flat = re.sub(r"\s+", " ", draft)
    checks["construct_grounding_boundary_in_draft"] = (
        "## 4.5 Construct-grounding boundary" in draft
        and all(
            fragment in draft_flat
            for fragment in (
                "not 81 endpoint conformance tests",
                "simulator-provided experimental contracts",
                "not 27 independent empirical domains",
            )
        )
    )
    checks["no_model_provider_pooling_claim"] = "No serving cells are pooled" in draft
    checks["fixed_suite_interval_caveat_present"] = (
        "not uncertainty over a random population" in draft
        or "not quantify uncertainty over all software-engineering tasks" in draft
    )
    checks["aggregator_identity_caveat_present"] = (
        "do not verify official MiniMax weights" in draft
        or "does not verify official MiniMax weights" in draft
    )
    checks["artifact_placeholder_is_explicit"] = "[PUBLIC REPOSITORY AND DOI TO BE ADDED]" in draft
    checks["zhiyuan_is_post_main_secondary"] = (
        "post-main institutional secondary" in draft
        and "do not retroactively enter H4" in draft
    )
    checks["zhiyuan_hardware_claim_is_blocked"] = (
        "no hardware-effect claim" in draft
        or "make no hardware-effect claim" in draft
    )
    checks["zhiyuan_required_attribution_retained"] = (
        "上海交通大学“致远一号”提供智算服务。"
        in ZHIYUAN_ATTRIBUTION.read_text(encoding="utf-8")
    )

    forbidden_positive_claims = [
        r"we (?:are|present) the first (?:work|study) on non-atomic",
        r"we introduce verify-before-retry",
        r"idempotency solves agent reliability",
        r"proves? universal generalization",
        r"best model",
    ]
    forbidden_hits = [
        pattern
        for pattern in forbidden_positive_claims
        if re.search(pattern, draft, flags=re.IGNORECASE)
    ]
    checks["no_forbidden_positive_claims"] = not forbidden_hits
    if forbidden_hits:
        errors.append(f"Forbidden headline claim patterns found: {forbidden_hits}")

    primary = qwen["primary_intent_to_evaluate"]
    require_number(checks, "qwen_c1", primary["beosr"]["C1_prompt_only"], 0.49794238683127573)
    require_number(checks, "qwen_c2", primary["beosr"]["C2_status"], 0.8065843621399177)
    require_number(checks, "qwen_c3", primary["beosr"]["C3_idempotency"], 1.0)
    require_number(checks, "qwen_delta", primary["primary_delta"], 0.40534979423868306)
    require_number(checks, "qwen_ci_low", primary["bootstrap"]["ci_95"][0], 0.3991769547325102)
    require_number(checks, "qwen_ci_high", primary["bootstrap"]["ci_95"][1], 0.41152263374485604)
    checks["qwen_pair_count"] = qwen["intent_to_evaluate_pairs"] == 756
    checks["qwen_missing_pair_count"] = qwen["infrastructure_missing_pairs"] == 2

    condition_rows = {row["condition_id"]: row for row in qwen_errors["condition_summary"]}
    checks["qwen_c1_exact_count"] = condition_rows["C1_prompt_only"]["exactly_once_successes"] == 242
    checks["qwen_c2_exact_count"] = condition_rows["C2_status"]["exactly_once_successes"] == 392
    checks["qwen_c3_exact_count"] = condition_rows["C3_idempotency"]["exactly_once_successes"] == 486
    checks["qwen_protocol_error_count"] = sum(
        row["protocol_errors"] for row in condition_rows.values()
    ) == 6
    checks["qwen_c2_status_utilization"] = close(
        condition_rows["C2_status"]["status_query_utilization"], 0.98559670781893
    )

    providers = replications["providers"]
    glm = providers["aliyun_glm_beijing"]["independent_confirmatory_recomputation"]
    deepseek = providers["deepseek_official"]["independent_confirmatory_recomputation"]
    require_number(checks, "glm_delta", glm["primary_delta"], 0.45833333333333326)
    require_number(checks, "deepseek_delta", deepseek["primary_delta"], 0.4375)
    checks["glm_pairs"] = providers["aliyun_glm_beijing"]["counts"]["recorded_pairs"] == 36
    checks["deepseek_pairs"] = providers["deepseek_official"]["counts"]["recorded_pairs"] == 36

    token = tokenrhythm["recomputed"]
    require_number(checks, "tokenrhythm_state_delta", token["state_only_delta"], 0.35416666666666674)
    require_number(checks, "tokenrhythm_protocol_delta", token["protocol_adherence_delta"], -0.02083333333333326)
    require_number(checks, "tokenrhythm_joint_delta", token["joint_success_delta"], 0.33333333333333326)
    checks["tokenrhythm_pairs"] = token["pairs"] == 36
    checks["tokenrhythm_protocol_errors"] = token["protocol_error_count"] == 1

    checks["zhiyuan_analysis_complete"] = (
        zhiyuan["candidate_decision"]
        == "ZHIYUAN QUOTA RESET CONTINUATION ANALYSIS COMPLETE"
    )
    checks["zhiyuan_is_nonconfirmatory"] = zhiyuan["confirmatory_evidence"] is False
    checks["zhiyuan_models_not_pooled"] = zhiyuan["models_are_not_pooled"] is True
    checks["zhiyuan_no_backend_effect_claim"] = zhiyuan["backend_effect_claim_made"] is False
    zhiyuan_expected = {
        "minimax-m2.7": {
            "state_delta": 0.41666666666666674,
            "protocol_delta": -0.3333333333333333,
            "joint_delta": -0.16666666666666666,
            "protocol_errors": 64,
        },
        "qwen3.6-27b": {
            "state_delta": 0.4375,
            "protocol_delta": 0.06250000000000011,
            "joint_delta": 0.4583333333333334,
            "protocol_errors": 3,
        },
    }
    for model, expected in zhiyuan_expected.items():
        result = zhiyuan["model_results"][model]
        checks[f"zhiyuan::{model}::pairs"] = result["recorded_pairs"] == 36
        checks[f"zhiyuan::{model}::completed"] = result["pair_status_counts"] == {
            "completed": 36
        }
        checks[f"zhiyuan::{model}::integrity"] = all(
            result["integrity_checks"].values()
        )
        require_number(
            checks,
            f"zhiyuan::{model}::state_delta",
            result["state_only_intent_to_evaluate"]["primary_delta"],
            expected["state_delta"],
        )
        require_number(
            checks,
            f"zhiyuan::{model}::protocol_delta",
            result["protocol_adherence"]["primary_delta"],
            expected["protocol_delta"],
        )
        require_number(
            checks,
            f"zhiyuan::{model}::joint_delta",
            result["state_and_protocol_joint_success"]["primary_delta"],
            expected["joint_delta"],
        )
        checks[f"zhiyuan::{model}::protocol_errors"] = (
            result["secondary"]["failure_taxonomy"]["protocol_error"]
            == expected["protocol_errors"]
        )

    def execute_sql(path: Path) -> list[dict[str, Any]]:
        connection = sqlite3.connect(":memory:")
        try:
            cursor = connection.execute(path.read_text(encoding="utf-8"))
            columns = [item[0] for item in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        finally:
            connection.close()

    def rows_equal(actual: list[dict[str, Any]], expected: list[dict[str, Any]]) -> bool:
        if len(actual) != len(expected):
            return False
        for actual_row, expected_row in zip(actual, expected):
            if set(actual_row) != set(expected_row):
                return False
            for field, expected_value in expected_row.items():
                actual_value = actual_row[field]
                if isinstance(expected_value, float):
                    if not close(actual_value, expected_value, tolerance=1e-12):
                        return False
                elif actual_value != expected_value:
                    return False
        return True

    artifact_datasets = artifact["snapshot"]["datasets"]
    checks["qwen_widget_sql_exactly_reproduces_snapshot"] = rows_equal(
        execute_sql(QWEN_WIDGET_SQL), artifact_datasets["qwen_family_condition"]
    )
    checks["serving_widget_sql_exactly_reproduces_snapshot"] = rows_equal(
        execute_sql(SERVING_WIDGET_SQL), artifact_datasets["serving_cells"]
    )
    checks["artifact_has_six_separate_serving_cells"] = (
        len(artifact_datasets["serving_cells"]) == 6
    )
    checks["artifact_title_heading_matches"] = artifact["manifest"]["blocks"][0][
        "body"
    ].startswith(f"# {artifact['manifest']['title']}")

    draft_number_fragments = [
        "0.4979",
        "0.8066",
        "1.0000",
        "+0.4053",
        "0.3992--0.4115",
        "+0.4583",
        "+0.4375",
        "+0.3542",
        "+0.4167",
        "-0.1667",
        "SJTU Zhiyuan No. 1",
        "151 logical requests",
        "149",
    ]
    for fragment in draft_number_fragments:
        checks[f"draft_contains::{fragment}"] = fragment in draft

    if "[AUTHOR NAME]" in draft:
        warnings.append("Author metadata is still a deliberate placeholder.")
    if "[PUBLIC REPOSITORY AND DOI TO BE ADDED]" in draft:
        warnings.append("Public repository and DOI are still deliberate placeholders.")

    for name, passed in checks.items():
        if not passed:
            errors.append(f"Failed check: {name}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "candidate_decision": (
            "PASS WITH EXPLICIT AUTHOR/ARTIFACT PLACEHOLDERS" if not errors else "FAIL PAPER DRAFT AUDIT"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "citation_keys": citation_keys,
        "source_hashes": {
            str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path)
            for path in required_paths
        },
    }
    report_path = OUT_DIR / "draft_validation_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    markdown = [
        "# SQJ draft v0.1 validation",
        "",
        f"**Decision:** {report['candidate_decision']}",
        "",
        f"- Checks: {sum(checks.values())}/{len(checks)} passed",
        f"- Verified citations used: {len(citation_keys)}",
        "- Model API calls: 0",
        "- Network requests: 0",
        "",
        "## Warnings",
        "",
    ]
    markdown.extend(f"- {warning}" for warning in warnings)
    if errors:
        markdown.extend(["", "## Errors", ""])
        markdown.extend(f"- {error}" for error in errors)
    (OUT_DIR / "draft_validation_report.md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )

    print(
        json.dumps(
            {
                "candidate_decision": report["candidate_decision"],
                "checks_passed": sum(checks.values()),
                "checks_total": len(checks),
                "verified_citations_used": len(citation_keys),
                "errors": len(errors),
                "warnings": len(warnings),
                "report": str(report_path),
                "model_api_calls": 0,
                "network_requests": 0,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
