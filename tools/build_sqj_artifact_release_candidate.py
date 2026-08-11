"""Build a deterministic, private SQJ artifact candidate without raw responses.

This tool is deliberately allow-list based.  It never reads API credentials,
makes network requests, or copies live ledgers/raw provider responses.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "paper/sqj_submission/sqj_artifact_private_rc_2026-08-11.zip"

TREE_ROOTS = (
    "configs",
    "data",
    "prompts",
    "protocol",
    "scripts",
    "src",
    "tools",
    "paper/sqj_submission/package",
    "paper/sqj_submission/figures",
)

PUBLIC_TEST_FILES = (
    "tests/test_ambiguous_analysis.py",
    "tests/test_ambiguous_outcome_probe.py",
    "tests/test_ambiguous_task_family_probe.py",
    "tests/test_confirmatory_suite_probe.py",
    "tests/test_counterfactual_engine.py",
    "tests/test_end_to_end.py",
    "tests/test_parsing_and_leakage.py",
    "tests/test_precision_design_probe.py",
    "tests/test_protocol_dry_run_evaluator.py",
    "tests/test_provider_access_probe.py",
    "tests/test_safe_evaluators.py",
    "tests/test_sqj_artifact_release_candidate.py",
    "tests/test_sqj_v14_cross_source_synthesis.py",
    "tests/test_sqj_v14_external_validity_audit.py",
    "tests/test_storage_resume.py",
    "tests/test_swebench_data_probe.py",
)

EXPLICIT_FILES = (
    ".gitignore",
    ".env.example",
    "README.md",
    "CITATION.cff",
    "CHANGELOG.md",
    "LICENSE",
    "LICENSE-DATA.md",
    "pyproject.toml",
    "research_sqj_v1_4.md",
    "paper/draft_v0_1.md",
    "paper/claim_contract_v0_1.md",
    "paper/report_artifact_v0_1.json",
    "paper/queries/qwen_family_condition.sql",
    "paper/queries/serving_cells.sql",
    "paper/chart_map_v0_1.md",
    "paper/references.bib",
    "paper/references_verified.md",
    "paper/novelty_reaudit_2026-08-11.md",
    "paper/realism_audit_2026-08-11.md",
    "paper/external_validity_audit_v0_1.json",
    "paper/sqj_submission/author_action_checklist_zh.md",
    "paper/sqj_submission/author_metadata.json",
    "paper/sqj_submission/artifact_release_plan.md",
    "paper/sqj_submission/github_zenodo_release_plan_2026-08-11.md",
    "paper/sqj_submission/artifact_release_manifest.json",
    "paper/sqj_submission/pre_submission_readiness_2026-08-11.md",
    "paper/sqj_submission/venue_policy_audit_2026-08-11.md",
    "paper/sqj_submission/zhiyuan_service_attribution.txt",
    "paper/sqj_submission/artifact_data/sanitized_outcomes.csv",
    "paper/sqj_submission/artifact_data/sanitized_outcomes_report.json",
    "runs/sqj_v14/final/qwen_condition_family_summary.csv",
    "runs/sqj_v14/final/qwen_confirmatory_analysis.json",
    "runs/sqj_v14/final/qwen_error_analysis.json",
    "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json",
    "runs/sqj_v14/glm_deepseek_replication/validation/replication_validation.json",
    "runs/sqj_v14/tokenrhythm_minimax/analysis/tokenrhythm_minimax_analysis.json",
    "runs/sqj_v14/tokenrhythm_minimax/validation/validation_report.json",
    "runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/quota_reset_continuation/analysis.json",
    "runs/sqj_v14/external_validity_audit/report.json",
    "runs/sqj_v14/paper_tables/state_evidence_by_serving_cell.csv",
    "runs/sqj_v14/paper_tables/state_evidence_by_serving_cell.md",
) + PUBLIC_TEST_FILES

BLOCKED_PARTS = {".git", ".venv", "__pycache__", "raw", "raw_responses"}
BLOCKED_SUFFIXES = {".env", ".pyc", ".zip", ".whl"}
TEXT_SUFFIXES = {
    ".bib", ".cfg", ".csv", ".json", ".md", ".ps1", ".py", ".tex",
    ".toml", ".tsv", ".txt", ".yaml", ".yml",
}
SECRET_PATTERNS = (
    re.compile(rb"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(rb"\bBearer\s+[A-Za-z0-9._~-]{20,}\b", re.IGNORECASE),
    re.compile(
        rb"(?:DASHSCOPE|DEEPSEEK|TOKENRHYTHM|SJTU_ZHIYUAN)_API_KEY\s*=\s*[^<\s]",
        re.IGNORECASE,
    ),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def permitted(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    return (
        path.is_file()
        and not any(part in BLOCKED_PARTS for part in relative.parts)
        and path.name != ".env"
        and path.suffix.lower() not in BLOCKED_SUFFIXES
    )


def collect_files() -> list[Path]:
    files: set[Path] = set()
    for relative in TREE_ROOTS:
        base = ROOT / relative
        if not base.is_dir():
            raise FileNotFoundError(f"Missing release tree: {relative}")
        files.update(path for path in base.rglob("*") if permitted(path))
    for relative in EXPLICIT_FILES:
        path = ROOT / relative
        if not path.is_file():
            raise FileNotFoundError(f"Missing release file: {relative}")
        if not permitted(path):
            raise ValueError(f"Release file is blocked: {relative}")
        files.add(path)
    return sorted(files, key=lambda path: path.relative_to(ROOT).as_posix())


def secret_hits(path: Path, data: bytes) -> list[str]:
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return []
    return [pattern.pattern.decode("ascii") for pattern in SECRET_PATTERNS if pattern.search(data)]


def main() -> int:
    files = collect_files()
    entries: dict[str, dict[str, object]] = {}
    payloads: dict[str, bytes] = {}
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        data = path.read_bytes()
        hits = secret_hits(path, data)
        if hits:
            raise RuntimeError(f"Secret-like material blocks packaging: {relative}: {hits}")
        payloads[relative] = data
        entries[relative] = {"bytes": len(data), "sha256": sha256_bytes(data)}

    manifest = {
        "schema_version": 1,
        "status": "POST-ARCHIVE SUBMISSION CANDIDATE; HUMAN REVIEW PENDING",
        "generated_on": "2026-08-11",
        "model_api_calls": 0,
        "network_requests": 0,
        "contains_raw_model_responses": False,
        "contains_sanitized_outcome_level_evidence": True,
        "contains_api_credentials": False,
        "file_count_excluding_manifest": len(entries),
        "files": entries,
        "public_release": {
            "version": "v0.1.0",
            "repository": "https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark",
            "doi": "10.5281/zenodo.21888869",
            "doi_url": "https://doi.org/10.5281/zenodo.21888869",
        },
        "unresolved_before_journal_submission": [
            "complete independent human review of final compiled manuscript",
            "compile and visually inspect the final PDF",
        ],
    }
    payloads["ARTIFACT_CANDIDATE_MANIFEST.json"] = (
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in sorted(payloads):
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payloads[relative])

    result = {
        "candidate_decision": "PRIVATE ARTIFACT RELEASE CANDIDATE BUILT",
        "model_api_calls": 0,
        "network_requests": 0,
        "contains_raw_model_responses": False,
        "files_excluding_manifest": len(entries),
        "archive": str(OUT),
        "bytes": OUT.stat().st_size,
        "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
        "public_release_authorized": False,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
