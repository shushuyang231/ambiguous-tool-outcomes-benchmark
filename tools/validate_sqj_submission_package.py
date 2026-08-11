"""Offline integrity audit for the SQJ submission package.

The validator makes no network requests and no model calls.  It checks journal
format requirements that can be tested mechanically, scientific numbers against
frozen aggregate evidence, citation integrity, figure provenance, protocol
hashes, and accidental secret/local-path leakage.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "paper/sqj_submission/package"
MANUSCRIPT = PACKAGE / "manuscript.tex"
BIB = PACKAGE / "references.bib"
FIGURES = ROOT / "paper/sqj_submission/figures"
QWEN = ROOT / "runs/sqj_v14/final/qwen_confirmatory_analysis.json"
REPLICATIONS = ROOT / "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json"
TOKEN = ROOT / "runs/sqj_v14/tokenrhythm_minimax/analysis/tokenrhythm_minimax_analysis.json"
ZHIYUAN = (
    ROOT
    / "runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/"
    "quota_reset_continuation/analysis.json"
)
MANIFEST = ROOT / "protocol/frozen_manifest_sqj_v1_4.json"
OUT = ROOT / "runs/sqj_v14/submission_validation"
ZHIYUAN_ATTRIBUTION = ROOT / "paper/sqj_submission/zhiyuan_service_attribution.txt"
NOVELTY_AUDIT = ROOT / "paper/novelty_reaudit_2026-08-11.md"
REALISM_AUDIT = ROOT / "paper/realism_audit_2026-08-11.md"
REALISM_DECLARATION = ROOT / "paper/external_validity_audit_v0_1.json"
REALISM_REPORT = ROOT / "runs/sqj_v14/external_validity_audit/report.json"
AUTHOR_METADATA = ROOT / "paper/sqj_submission/author_metadata.json"
VENUE_AUDIT = ROOT / "paper/sqj_submission/venue_policy_audit_2026-08-11.md"
SANITIZED_OUTCOMES = ROOT / "paper/sqj_submission/artifact_data/sanitized_outcomes.csv"
SANITIZED_OUTCOMES_REPORT = ROOT / "paper/sqj_submission/artifact_data/sanitized_outcomes_report.json"
SOFTWARE_LICENSE = ROOT / "LICENSE"
DATA_LICENSE = ROOT / "LICENSE-DATA.md"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", text))


def approx_present(text: str, value: float, digits: int = 4) -> bool:
    return f"{value:.{digits}f}" in text


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    checks: dict[str, bool] = {}
    warnings: list[str] = []

    required_files = [
        MANUSCRIPT,
        BIB,
        PACKAGE / "sn-jnl.cls",
        PACKAGE / "sn-apacite.bst",
        PACKAGE / "Fig1_qwen_beosr_by_topology.pdf",
        PACKAGE / "Fig1_qwen_beosr_by_topology.eps",
        PACKAGE / "Fig2_serving_cell_contrasts.pdf",
        PACKAGE / "Fig2_serving_cell_contrasts.eps",
        PACKAGE / "Fig3_status_use_vs_success.pdf",
        PACKAGE / "Fig3_status_use_vs_success.eps",
        ZHIYUAN_ATTRIBUTION,
        NOVELTY_AUDIT,
        REALISM_AUDIT,
        REALISM_DECLARATION,
        REALISM_REPORT,
        AUTHOR_METADATA,
        VENUE_AUDIT,
        SANITIZED_OUTCOMES,
        SANITIZED_OUTCOMES_REPORT,
        SOFTWARE_LICENSE,
        DATA_LICENSE,
    ]
    checks["all_required_package_files_exist"] = all(path.is_file() for path in required_files)
    if not checks["all_required_package_files_exist"]:
        missing = [str(path.relative_to(ROOT)) for path in required_files if not path.is_file()]
        warnings.append(f"Missing package files: {missing}")

    manuscript = MANUSCRIPT.read_text(encoding="utf-8")
    bib_text = BIB.read_text(encoding="utf-8")
    checks["official_sn_apa_class_selected"] = (
        "\\documentclass[pdflatex,sn-apa]{sn-jnl}" in manuscript
    )
    checks["single_blind_author_block_present"] = "\\author*" in manuscript and "\\affil*" in manuscript
    author_metadata = read_json(AUTHOR_METADATA)
    checks["author_orcid_present_and_checksum_valid"] = (
        author_metadata.get("orcid") == "0009-0008-9175-8226"
        and author_metadata.get("orcid_checksum_valid") is True
        and "https://orcid.org/0009-0008-9175-8226" in manuscript
    )
    checks["verified_author_metadata_substituted"] = all(
        value in manuscript
        for value in (
            author_metadata.get("given_name", ""),
            author_metadata.get("family_name", ""),
            author_metadata.get("email", ""),
            author_metadata.get("department", ""),
            author_metadata.get("institution", ""),
            author_metadata.get("postal_code", ""),
        )
    ) and all(
        author_metadata.get(key) is True
        for key in (
            "orcid_checksum_valid",
            "funding_statement_confirmed",
            "competing_interests_statement_confirmed",
            "author_contribution_statement_confirmed",
        )
    )
    checks["public_archive_doi_substituted"] = (
        author_metadata.get("release_identity", {}).get("archive_doi_status") == "public"
        and author_metadata.get("release_identity", {}).get("archive_doi")
        == "10.5281/zenodo.21888869"
        and manuscript.count("https://doi.org/10.5281/zenodo.21888869") >= 2
        and "[ARCHIVE_DOI]" not in manuscript
    )
    checks["release_licenses_are_explicit_and_scoped"] = (
        "MIT License" in SOFTWARE_LICENSE.read_text(encoding="utf-8")
        and "Copyright (c) 2026 Shengyao Sun" in SOFTWARE_LICENSE.read_text(encoding="utf-8")
        and "Creative Commons Attribution 4.0 International" in DATA_LICENSE.read_text(encoding="utf-8")
        and "Raw model response bodies" in DATA_LICENSE.read_text(encoding="utf-8")
        and "sn-jnl.cls" in DATA_LICENSE.read_text(encoding="utf-8")
    )
    venue_audit = VENUE_AUDIT.read_text(encoding="utf-8")
    checks["venue_policy_rechecked_on_2026_08_11"] = all(
        phrase in venue_audit
        for phrase in (
            "Audit date: **2026-08-11**",
            "traditional subscription route",
            "Single-blind",
            "12-day median",
            "currently presents **2025** as its latest list",
        )
    )
    sanitized_report = read_json(SANITIZED_OUTCOMES_REPORT)
    checks["sanitized_outcome_level_evidence_reconciles"] = (
        sanitized_report.get("candidate_decision")
        == "SANITIZED OUTCOME DATASET COMPLETE"
        and sanitized_report.get("rows") == 1872
        and sanitized_report.get("raw_model_text_included") is False
        and sanitized_report.get("provider_request_ids_included") is False
        and sanitized_report.get("serving_cells")
        == {
            "alibaba_qwen_plus_main": 1512,
            "aliyun_glm_5_2_directional": 72,
            "deepseek_v4_pro_directional": 72,
            "tokenrhythm_minimax_m2_7_exploratory": 72,
            "sjtu_zhiyuan_minimax_m2_7_secondary": 72,
            "sjtu_zhiyuan_qwen3_6_27b_secondary": 72,
        }
        and sha256(SANITIZED_OUTCOMES) == sanitized_report.get("csv_sha256")
    )
    realism_report = read_json(REALISM_REPORT)
    checks["external_validity_audit_passed"] = (
        realism_report.get("candidate_decision")
        == "PASS WITH EXPLICIT SYNTHETIC-REALISM BOUNDARY"
        and realism_report.get("model_api_calls") == 0
        and realism_report.get("network_requests") == 0
    )
    checks["external_validity_boundary_present"] = all(
        phrase in manuscript
        for phrase in (
            "They are not 81 endpoint conformance tests",
            "simulator-provided experimental contracts",
            "not 27 independent empirical domains",
        )
    )

    abstract_match = re.search(r"\\abstract\{(.*?)\}\s*\\keywords", manuscript, re.DOTALL)
    abstract_words = word_count(abstract_match.group(1)) if abstract_match else 0
    checks["abstract_is_150_to_250_words"] = 150 <= abstract_words <= 250
    checks["abstract_has_no_citation"] = bool(abstract_match) and "\\cite" not in abstract_match.group(1)

    keyword_match = re.search(r"\\keywords\{([^}]*)\}", manuscript)
    keyword_count = len([item for item in keyword_match.group(1).split(",") if item.strip()]) if keyword_match else 0
    checks["keyword_count_is_4_to_6"] = 4 <= keyword_count <= 6

    required_sections = [
        "Introduction",
        "Related work",
        "Research questions and hypotheses",
        "Method",
        "Experimental setup",
        "Results",
        "Error analysis",
        "Discussion",
        "Threats to validity and limitations",
        "Reproducibility and research integrity",
        "Conclusion",
    ]
    checks["required_scientific_sections_present"] = all(
        f"\\section{{{section}}}" in manuscript for section in required_sections
    )
    checks["declarations_present"] = "\\section*{Declarations}" in manuscript
    checks["data_availability_present"] = "\\bmhead{Data availability}" in manuscript
    checks["generative_ai_disclosure_present"] = "\\bmhead{Generative AI disclosure}" in manuscript
    checks["latex_braces_are_balanced"] = (
        len(re.findall(r"(?<!\\)\{", manuscript))
        == len(re.findall(r"(?<!\\)\}", manuscript))
    )

    citation_groups = re.findall(r"\\cite[pt]?\{([^}]*)\}", manuscript)
    cited_keys = {key.strip() for group in citation_groups for key in group.split(",") if key.strip()}
    bib_keys = set(re.findall(r"@[A-Za-z]+\s*\{\s*([^,\s]+)", bib_text))
    unknown_citations = sorted(cited_keys - bib_keys)
    uncited_bib = sorted(bib_keys - cited_keys)
    checks["all_citations_resolve_to_bib"] = not unknown_citations
    checks["journal_scale_reference_coverage"] = len(bib_keys) >= 25 and len(cited_keys) >= 20
    if unknown_citations:
        warnings.append(f"Unknown citation keys: {unknown_citations}")
    if uncited_bib:
        warnings.append(f"BibTeX entries not cited in manuscript: {uncited_bib}")

    qwen = read_json(QWEN)
    reps = read_json(REPLICATIONS)
    token = read_json(TOKEN)
    zhiyuan = read_json(ZHIYUAN)
    primary = qwen["primary_intent_to_evaluate"]
    main_values = primary["beosr"]
    expected_numbers = [
        (main_values["C0_standard"], 4),
        (main_values["C1_prompt_only"], 4),
        (main_values["C2_status"], 4),
        (main_values["C3_idempotency"], 4),
        (primary["primary_delta"], 4),
        (primary["bootstrap"]["ci_95"][0], 4),
        (primary["bootstrap"]["ci_95"][1], 4),
        (reps["providers"]["aliyun_glm_beijing"]["intent_to_evaluate"]["primary_delta"], 4),
        (reps["providers"]["deepseek_official"]["intent_to_evaluate"]["primary_delta"], 4),
        (token["result"]["state_only_intent_to_evaluate"]["primary_delta"], 4),
        (
            zhiyuan["model_results"]["minimax-m2.7"]["state_only_intent_to_evaluate"][
                "primary_delta"
            ],
            4,
        ),
        (
            zhiyuan["model_results"]["qwen3.6-27b"]["state_only_intent_to_evaluate"][
                "primary_delta"
            ],
            4,
        ),
        (
            zhiyuan["model_results"]["minimax-m2.7"][
                "state_and_protocol_joint_success"
            ]["primary_delta"],
            4,
        ),
    ]
    checks["core_reported_numbers_match_frozen_evidence"] = all(
        approx_present(manuscript, value, digits) for value, digits in expected_numbers
    )
    checks["main_pair_count_matches"] = (
        qwen["intent_to_evaluate_pairs"] == 756 and "756-pair" in manuscript
    )
    checks["missingness_bounds_reported"] = all(
        literal in manuscript for literal in ("0.4012", "0.4074", "two exhausted pairs")
    )
    checks["zhiyuan_cells_are_secondary_and_unpooled"] = all(
        phrase in manuscript
        for phrase in (
            "post-main SJTU MiniMax-labeled cell",
            "post-main SJTU Qwen3.6-27B cell",
            "do not retroactively enter H4",
        )
    )
    checks["zhiyuan_hardware_effect_claim_blocked"] = "no hardware-effect claim" in manuscript

    figure_report_path = FIGURES / "figure_build_report.json"
    figure_report = read_json(figure_report_path)
    figure_hash_checks: list[bool] = []
    for relative, metadata in figure_report["outputs"].items():
        source = ROOT / relative
        figure_hash_checks.append(source.is_file() and sha256(source) == metadata["sha256"])
    for stem in (
        "Fig1_qwen_beosr_by_topology",
        "Fig2_serving_cell_contrasts",
        "Fig3_status_use_vs_success",
    ):
        for suffix in (".pdf", ".eps"):
            figure_hash_checks.append(
                sha256(PACKAGE / f"{stem}{suffix}") == sha256(FIGURES / f"{stem}{suffix}")
            )
    checks["figure_sources_and_package_copies_match_hashes"] = all(figure_hash_checks)
    checks["figure_build_was_offline"] = (
        figure_report.get("model_api_calls") == 0 and figure_report.get("network_requests") == 0
    )

    frozen_manifest = read_json(MANIFEST)
    frozen_hash_checks = []
    frozen_mismatches: list[str] = []
    for relative, expected in frozen_manifest["frozen_files"].items():
        path = ROOT / relative
        valid = path.is_file() and sha256(path) == expected
        frozen_hash_checks.append(valid)
        if not valid:
            frozen_mismatches.append(relative)
    checks["original_frozen_protocol_files_unchanged"] = all(frozen_hash_checks)
    if frozen_mismatches:
        warnings.append(f"Frozen protocol hash mismatches: {frozen_mismatches}")

    package_text = manuscript + "\n" + bib_text
    checks["no_machine_specific_absolute_path_in_manuscript_or_bib"] = not re.search(
        r"(?:[A-Za-z]:\\Users\\|/home/|/Users/)", package_text
    )
    secret_patterns = [
        r"\bsk-[A-Za-z0-9_-]{16,}\b",
        r"\b(?:DASHSCOPE|DEEPSEEK|TOKENRHYTHM)_API_KEY\s*=\s*\S+",
        r"\bBearer\s+[A-Za-z0-9._~-]{20,}\b",
    ]
    checks["no_common_secret_pattern_in_manuscript_or_bib"] = not any(
        re.search(pattern, package_text, re.IGNORECASE) for pattern in secret_patterns
    )
    checks["identity_boundaries_are_explicit"] = all(
        phrase in manuscript
        for phrase in (
            "not verified weights",
            "aggregator-served identifier",
            "not verify official MiniMax weights",
            "provider-ranking claim",
            "no hardware-effect claim",
        )
    )

    placeholder_tokens = sorted(set(re.findall(r"\[[A-Z][A-Z _-]+\]", manuscript)))
    if placeholder_tokens:
        warnings.append(f"Author/repository placeholders requiring human completion: {placeholder_tokens}")

    latex_tools = {name: shutil.which(name) for name in ("pdflatex", "bibtex", "latexmk")}
    if not latex_tools["pdflatex"]:
        warnings.append("No local pdflatex found; compile the flat package in Overleaf before submission.")

    hard_failures = sorted(name for name, passed in checks.items() if not passed)
    decision = (
        "PASS WITH AUTHOR/REPOSITORY PLACEHOLDERS AND NO LOCAL TEX ENGINE"
        if not hard_failures and placeholder_tokens and not latex_tools["pdflatex"]
        else "PASS STRUCTURAL SUBMISSION AUDIT"
        if not hard_failures
        else "FAIL SUBMISSION AUDIT"
    )
    report = {
        "candidate_decision": decision,
        "model_api_calls": 0,
        "network_requests": 0,
        "checks": checks,
        "hard_failures": hard_failures,
        "warnings": warnings,
        "abstract_words": abstract_words,
        "keywords": keyword_count,
        "bib_entries": len(bib_keys),
        "cited_entries": len(cited_keys),
        "unresolved_placeholders": placeholder_tokens,
        "latex_tools": latex_tools,
        "package_files": {
            path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in required_files
            if path.is_file()
        },
    }

    release_sources = [
        ROOT / "protocol/frozen_manifest_sqj_v1_4.json",
        ROOT / "runs/sqj_v14/final/qwen_condition_family_summary.csv",
        QWEN,
        REPLICATIONS,
        TOKEN,
        ZHIYUAN,
        ZHIYUAN_ATTRIBUTION,
        NOVELTY_AUDIT,
        REALISM_AUDIT,
        REALISM_DECLARATION,
        REALISM_REPORT,
        AUTHOR_METADATA,
        VENUE_AUDIT,
        SANITIZED_OUTCOMES,
        SANITIZED_OUTCOMES_REPORT,
        SOFTWARE_LICENSE,
        DATA_LICENSE,
        ROOT / "tools/build_sqj_v14_submission_figures.py",
        ROOT / "tools/validate_sqj_submission_package.py",
        MANUSCRIPT,
        BIB,
        FIGURES / "figure_data.json",
        FIGURES / "figure_build_report.json",
    ]
    artifact_manifest = {
        "schema_version": 1,
        "status": "PUBLIC V0.1.0 ARCHIVE AVAILABLE; HUMAN REVIEW PENDING",
        "model_api_calls": 0,
        "network_requests": 0,
        "release_sources": {
            str(path.relative_to(ROOT)).replace("\\", "/"): {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
            for path in release_sources
        },
        "include_categories": [
            "frozen protocol, schedules, and amendments",
            "public task templates and prompts",
            "deterministic simulator, scorer, analyses, and tests",
            "aggregate evidence used by tables and figures",
            "dependency locks and offline validation instructions",
        ],
        "excluded_category": "raw model response bodies, final-state payloads, model-input audit text, and provider request identifiers",
        "always_exclude": ["API keys", ".env files", "account identifiers", "billing screenshots", "local virtual environments"],
        "archive_version": "v0.1.0",
        "archive_doi": "10.5281/zenodo.21888869",
        "archive_doi_url": "https://doi.org/10.5281/zenodo.21888869",
        "unresolved_release_fields": ["completed independent human review"],
    }
    (ROOT / "paper/sqj_submission/artifact_release_manifest.json").write_text(
        json.dumps(artifact_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    json_path = OUT / "validation_report.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md_lines = [
        "# SQJ submission package offline validation",
        "",
        f"Decision: **{decision}**",
        "",
        f"- Abstract words: {abstract_words}",
        f"- Keywords: {keyword_count}",
        f"- BibTeX entries: {len(bib_keys)}",
        f"- Cited entries: {len(cited_keys)}",
        f"- Model API calls: 0",
        f"- Network requests: 0",
        "",
        "## Checks",
        "",
    ]
    md_lines.extend(f"- {'PASS' if passed else 'FAIL'}: `{name}`" for name, passed in checks.items())
    md_lines.extend(["", "## Warnings", ""])
    md_lines.extend(f"- {warning}" for warning in warnings)
    (OUT / "validation_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not hard_failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
