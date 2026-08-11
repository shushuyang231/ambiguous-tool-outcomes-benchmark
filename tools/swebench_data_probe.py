#!/usr/bin/env python3
"""Offline candidate gate for a SWE-bench leaderboard reanalysis.

This script does not run SWE-bench, Docker, or any model API.  It reads the
public ``results.json`` files from SWE-bench/experiments and asks two separate
questions:

1. Are per-submission binary outcomes reconstructable for the fixed 500-item
   SWE-bench Verified benchmark?
2. Is the repository composition rich and balanced enough to support a
   stand-alone cross-repository inference paper?

The second question is intentionally strict.  A fixed benchmark score is a
descriptive population quantity; uncertainty intervals only become meaningful
after an external target population (for example, new repositories) is stated.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


SOURCE_URL = "https://github.com/SWE-bench/experiments"
RESULT_KEYS = (
    "no_generation",
    "generated",
    "with_logs",
    "install_fail",
    "reset_failed",
    "no_apply",
    "applied",
    "test_errored",
    "test_timeout",
    "no_logs",
    "resolved",
)
INSTANCE_ID = re.compile(r"^[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-[0-9]+$")
TIE_TOLERANCE = 1e-12


@dataclass(frozen=True)
class Submission:
    name: str
    path: Path
    resolved: frozenset[str]
    explicit_status_ids: frozenset[str]
    schema: tuple[str, ...]
    duplicate_entries: int
    no_generation: frozenset[str]
    no_logs: frozenset[str]
    attempts: str | None
    modern_three_key_schema: bool
    modern_statuses_disjoint: bool

    @property
    def is_formally_comparable(self) -> bool:
        return (
            self.modern_three_key_schema
            and self.modern_statuses_disjoint
            and self.duplicate_entries == 0
            and self.attempts == "1"
            and len(self.no_logs) <= 10
        )


class ProbeError(RuntimeError):
    """Raised when public result files cannot support the data probe."""


def _string_list(value: Any, *, field: str, path: Path) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ProbeError(f"{path}: field {field!r} is not a list")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ProbeError(f"{path}: field {field!r} contains a non-string")
        if not INSTANCE_ID.fullmatch(item):
            raise ProbeError(f"{path}: invalid instance id {item!r}")
        result.append(item)
    return result


def load_submission(path: Path) -> Submission:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProbeError(f"Cannot parse {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ProbeError(f"{path}: top-level JSON value is not an object")

    explicit: set[str] = set()
    duplicate_entries = 0
    parsed_lists: dict[str, list[str]] = {}
    for key in RESULT_KEYS:
        values = _string_list(payload.get(key), field=key, path=path)
        parsed_lists[key] = values
        duplicate_entries += len(values) - len(set(values))
        explicit.update(values)

    resolved_values = parsed_lists["resolved"]
    resolved = frozenset(resolved_values)
    if not resolved:
        # Zero resolved tasks is a valid scientific outcome.  The field itself,
        # however, must be present so that a malformed file is not silently
        # interpreted as an all-failure system.
        if "resolved" not in payload:
            raise ProbeError(f"{path}: missing required field 'resolved'")

    no_generation = frozenset(parsed_lists["no_generation"])
    no_logs = frozenset(parsed_lists["no_logs"])
    modern_schema = set(payload) == {"no_generation", "no_logs", "resolved"}
    modern_statuses_disjoint = not (
        (resolved & no_generation)
        or (resolved & no_logs)
        or (no_generation & no_logs)
    )

    attempts: str | None = None
    submission_root = path.parent.parent
    metadata_candidates = (
        submission_root / "metadata.yaml",
        submission_root / "metadata.yml",
    )
    attempts_pattern = re.compile(
        r"^\s*attempts:\s*['\"]?([^\s'\"#]+)",
        flags=re.MULTILINE,
    )
    for metadata_path in metadata_candidates:
        if not metadata_path.is_file():
            continue
        metadata_text = metadata_path.read_text(encoding="utf-8")
        match = attempts_pattern.search(metadata_text)
        if match:
            attempts = match.group(1)
        break

    return Submission(
        name=path.parent.parent.name,
        path=path,
        resolved=resolved,
        explicit_status_ids=frozenset(explicit),
        schema=tuple(payload.keys()),
        duplicate_entries=duplicate_entries,
        no_generation=no_generation,
        no_logs=no_logs,
        attempts=attempts,
        modern_three_key_schema=modern_schema,
        modern_statuses_disjoint=modern_statuses_disjoint,
    )


def discover_submissions(repo_root: Path) -> tuple[list[Submission], list[str]]:
    verified_root = repo_root / "evaluation" / "verified"
    if not verified_root.is_dir():
        raise ProbeError(f"Missing directory: {verified_root}")

    paths = sorted(verified_root.glob("*/results/results.json"))
    if not paths:
        raise ProbeError(f"No results.json files found below {verified_root}")

    submissions: list[Submission] = []
    errors: list[str] = []
    for path in paths:
        try:
            submissions.append(load_submission(path))
        except ProbeError as exc:
            errors.append(str(exc))
    return submissions, errors


def repository_of(instance_id: str) -> str:
    if not INSTANCE_ID.fullmatch(instance_id):
        raise ProbeError(f"Invalid instance id: {instance_id!r}")
    return instance_id.rsplit("-", 1)[0]


def effective_cluster_count(cluster_sizes: Mapping[str, int]) -> float:
    total = sum(cluster_sizes.values())
    if total <= 0:
        raise ProbeError("Cannot compute effective clusters for an empty universe")
    concentration = sum((size / total) ** 2 for size in cluster_sizes.values())
    return 1.0 / concentration


def competition_ranks(scores: Mapping[str, float]) -> dict[str, int]:
    """Return rank 1 + number of systems with a materially larger score."""

    return {
        name: 1
        + sum(
            1
            for other, other_score in scores.items()
            if other != name and other_score > score + TIE_TOLERANCE
        )
        for name, score in scores.items()
    }


def _git_commit(repo_root: Path) -> str | None:
    safe_path = str(repo_root.resolve()).replace("\\", "/")
    command = [
        "git",
        "-c",
        f"safe.directory={safe_path}",
        "-C",
        str(repo_root),
        "rev-parse",
        "HEAD",
    ]
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = completed.stdout.strip()
    return value or None


def _corpus_sha256(paths: Iterable[Path], root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        content = path.read_bytes()
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def analyse_rank_sensitivity(
    submissions: Sequence[Submission],
    universe: frozenset[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    repo_sizes = Counter(repository_of(item) for item in universe)
    repositories = sorted(repo_sizes)
    n_items = len(universe)

    micro_scores: dict[str, float] = {}
    macro_scores: dict[str, float] = {}
    repo_resolved: dict[str, dict[str, int]] = {}
    for submission in submissions:
        unknown = submission.resolved - universe
        if unknown:
            raise ProbeError(
                f"{submission.path}: resolved ids are outside the reconstructed universe"
            )
        per_repo = Counter(repository_of(item) for item in submission.resolved)
        repo_resolved[submission.name] = dict(per_repo)
        micro_scores[submission.name] = len(submission.resolved) / n_items
        macro_scores[submission.name] = sum(
            per_repo.get(repo, 0) / repo_sizes[repo] for repo in repositories
        ) / len(repositories)

    micro_ranks = competition_ranks(micro_scores)
    macro_ranks = competition_ranks(macro_scores)

    loo_ranks: dict[str, list[int]] = {item.name: [] for item in submissions}
    loo_winners: dict[str, list[str]] = {}
    for omitted_repo in repositories:
        remaining_n = n_items - repo_sizes[omitted_repo]
        scores = {
            submission.name: (
                len(submission.resolved)
                - repo_resolved[submission.name].get(omitted_repo, 0)
            )
            / remaining_n
            for submission in submissions
        }
        ranks = competition_ranks(scores)
        winners = sorted(name for name, rank in ranks.items() if rank == 1)
        loo_winners[omitted_repo] = winners
        for name, rank in ranks.items():
            loo_ranks[name].append(rank)

    rows: list[dict[str, Any]] = []
    for submission in submissions:
        name = submission.name
        ranks = loo_ranks[name]
        rows.append(
            {
                "submission": name,
                "micro_accuracy": micro_scores[name],
                "macro_repository_accuracy": macro_scores[name],
                "micro_rank": micro_ranks[name],
                "macro_rank": macro_ranks[name],
                "rank_shift_macro_minus_micro": macro_ranks[name] - micro_ranks[name],
                "loo_rank_best": min(ranks),
                "loo_rank_worst": max(ranks),
                "loo_max_absolute_rank_shift": max(
                    abs(rank - micro_ranks[name]) for rank in ranks
                ),
                "resolved": len(submission.resolved),
                "explicit_status_ids": len(submission.explicit_status_ids),
                "result_schema": ",".join(submission.schema),
                "duplicate_entries": submission.duplicate_entries,
                "attempts": submission.attempts,
                "no_generation": len(submission.no_generation),
                "no_logs": len(submission.no_logs),
                "modern_three_key_schema": submission.modern_three_key_schema,
                "modern_statuses_disjoint": submission.modern_statuses_disjoint,
            }
        )
    rows.sort(key=lambda row: (row["micro_rank"], row["submission"]))

    micro_winners = sorted(name for name, rank in micro_ranks.items() if rank == 1)
    macro_winners = sorted(name for name, rank in macro_ranks.items() if rank == 1)
    top_ten_micro = {name for name, rank in micro_ranks.items() if rank <= 10}
    top_ten_macro = {name for name, rank in macro_ranks.items() if rank <= 10}
    summary = {
        "micro_winners": micro_winners,
        "macro_winners": macro_winners,
        "winner_changes_under_macro_weighting": micro_winners != macro_winners,
        "loo_winner_sets": loo_winners,
        "distinct_loo_winner_sets": len({tuple(value) for value in loo_winners.values()}),
        "top_ten_symmetric_difference_count": len(top_ten_micro ^ top_ten_macro),
        "max_macro_rank_shift": max(
            abs(row["rank_shift_macro_minus_micro"]) for row in rows
        ),
        "max_loo_rank_shift": max(row["loo_max_absolute_rank_shift"] for row in rows),
    }
    return rows, summary


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    if not rows:
        raise ProbeError("Cannot write an empty ranking table")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _write_markdown(path: Path, report: Mapping[str, Any]) -> None:
    counts = report["counts"]
    gates = report["gates"]
    repo_rows = "\n".join(
        f"| {name} | {size} | {size / counts['instances']:.1%} |"
        for name, size in report["repository_distribution"].items()
    )
    text = f"""# SWE-bench candidate data gate

Generated: {report['generated_at_utc']}

## Outcome

- Public-data availability: **{gates['data_availability']['status']}**
- Cross-repository inference: **{gates['cross_repository_inference']['status']}**
- Stand-alone TMLR candidate: **{gates['candidate_decision']}**

This is an exploratory topic-selection audit, not a confirmatory experiment.
No model API, Docker image, or SWE-bench execution was used.

## What was measured

- Result files parsed: {counts['valid_result_files']} / {counts['result_files_found']}
- Reconstructed benchmark instances: {counts['instances']}
- All parsed submissions: {counts['all_parsed_systems']}
- Formally comparable pass@1 systems: {counts['systems']}
- Repositories: {counts['repositories']}
- Largest repository share: {report['cluster_diagnostics']['largest_repository_share']:.1%}
- Size-based effective repository count: {report['cluster_diagnostics']['effective_repository_count']:.3f}

The effective count is `1 / sum((n_g / N)^2)`.  It is a composition
diagnostic, not an estimate of the number of statistically independent samples.

## Repository composition

| Repository | Tasks | Share |
|---|---:|---:|
{repo_rows}

## Strict interpretation

The fixed 500-item leaderboard score is descriptive and has no task-sampling
error.  Any interval intended to generalize to unseen repositories needs a
declared target population.  The repository set is not a random sample, and a
resampling method cannot repair that design limitation.

## Gate reasons

Data gate:
{chr(10).join(f"- {item}" for item in gates['data_availability']['reasons'])}

Cross-repository inference gate:
{chr(10).join(f"- {item}" for item in gates['cross_repository_inference']['reasons'])}

## Provenance

- Source: {report['source']['url']}
- Git commit: `{report['source']['commit']}`
- Result corpus SHA-256: `{report['source']['result_corpus_sha256']}`
"""
    path.write_text(text, encoding="utf-8")


def run_probe(
    repo_root: Path,
    output_dir: Path,
    *,
    expected_instances: int = 500,
    minimum_systems: int = 20,
    minimum_repositories: int = 10,
    minimum_effective_repositories: float = 8.0,
    maximum_largest_repository_share: float = 0.25,
) -> dict[str, Any]:
    submissions, errors = discover_submissions(repo_root)
    if not submissions:
        raise ProbeError("No valid submissions were parsed")

    universe = frozenset(
        instance_id
        for submission in submissions
        for instance_id in submission.explicit_status_ids
    )
    if not universe:
        raise ProbeError("The result corpus did not expose any instance ids")

    repo_sizes = Counter(repository_of(item) for item in universe)
    repo_distribution = dict(
        sorted(repo_sizes.items(), key=lambda item: (-item[1], item[0]))
    )
    n_items = len(universe)
    comparable_submissions = [
        submission for submission in submissions if submission.is_formally_comparable
    ]
    n_systems = len(comparable_submissions)
    n_repositories = len(repo_sizes)
    largest_share = max(repo_sizes.values()) / n_items
    effective_repositories = effective_cluster_count(repo_sizes)

    if not comparable_submissions:
        raise ProbeError(
            "No modern pass@1 submissions survived the comparability filter"
        )
    ranking_rows, ranking_summary = analyse_rank_sensitivity(
        comparable_submissions,
        universe,
    )
    result_paths = [submission.path for submission in submissions]

    data_checks = {
        "expected_instance_count": n_items == expected_instances,
        "minimum_system_count": n_systems >= minimum_systems,
        "minimum_repository_count": n_repositories >= minimum_repositories,
        "no_parse_errors": not errors,
    }
    data_reasons = [
        f"instance universe is {n_items}; required {expected_instances}",
        (
            f"{n_systems} modern, pass@1, mutually exclusive submissions with "
            f"no_logs <= 10; required at least {minimum_systems}"
        ),
        f"{n_repositories} repositories; required at least {minimum_repositories}",
        f"{len(errors)} malformed result files",
        (
            "The official get_results procedure iterates the full benchmark and "
            "records resolved ids; every other universe id is scored as unresolved."
        ),
    ]
    data_status = "PASS" if all(data_checks.values()) else "FAIL"

    inference_checks = {
        "effective_repository_count": (
            effective_repositories >= minimum_effective_repositories
        ),
        "largest_repository_share": (
            largest_share <= maximum_largest_repository_share
        ),
    }
    inference_reasons = [
        (
            f"effective repository count is {effective_repositories:.3f}; "
            f"required at least {minimum_effective_repositories:.3f}"
        ),
        (
            f"largest repository share is {largest_share:.1%}; "
            f"allowed at most {maximum_largest_repository_share:.1%}"
        ),
        (
            "Only the fixed-benchmark estimand is directly identified. "
            "The 12 repositories are not a random sample of future repositories."
        ),
        (
            "A 2026 paper already studies ranking uncertainty in LLM benchmarks "
            "(arXiv:2607.16259), raising the novelty bar above a single-case bootstrap."
        ),
    ]
    inference_status = "PASS" if all(inference_checks.values()) else "FAIL"

    # Passing data availability is deliberately separate from approving a paper
    # topic.  A public matrix can be perfectly usable while the proposed
    # generalization claim remains unidentified.
    if data_status == "PASS" and inference_status == "PASS":
        candidate_decision = "CONDITIONAL-GO; NOVELTY REVIEW STILL REQUIRED"
    else:
        candidate_decision = "NO-GO AS A STAND-ALONE TMLR TOPIC"

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "probe_type": "exploratory_topic_selection",
        "model_api_calls": 0,
        "docker_used": False,
        "source": {
            "url": SOURCE_URL,
            "commit": _git_commit(repo_root),
            "result_corpus_sha256": _corpus_sha256(result_paths, repo_root),
        },
        "counts": {
            "result_files_found": len(submissions) + len(errors),
            "valid_result_files": len(submissions),
            "malformed_result_files": len(errors),
            "systems": n_systems,
            "all_parsed_systems": len(submissions),
            "modern_three_key_systems": sum(
                item.modern_three_key_schema for item in submissions
            ),
            "metadata_attempts_1_systems": sum(
                item.attempts == "1" for item in submissions
            ),
            "formally_comparable_systems": n_systems,
            "instances": n_items,
            "repositories": n_repositories,
            "systems_with_at_least_95_percent_explicit_status_ids": sum(
                len(item.explicit_status_ids) >= math.ceil(0.95 * n_items)
                for item in comparable_submissions
            ),
        },
        "repository_distribution": repo_distribution,
        "cluster_diagnostics": {
            "largest_repository": next(iter(repo_distribution)),
            "largest_repository_share": largest_share,
            "effective_repository_count": effective_repositories,
            "effective_repository_formula": "1 / sum_g((n_g / N)^2)",
            "minimum_effective_repository_gate": minimum_effective_repositories,
            "maximum_largest_repository_share_gate": (
                maximum_largest_repository_share
            ),
        },
        "ranking_sensitivity": ranking_summary,
        "parse_errors": errors,
        "gates": {
            "data_availability": {
                "status": data_status,
                "checks": data_checks,
                "reasons": data_reasons,
            },
            "cross_repository_inference": {
                "status": inference_status,
                "checks": inference_checks,
                "reasons": inference_reasons,
            },
            "candidate_decision": candidate_decision,
        },
        "interpretation_limits": [
            "Leaderboard entries are complete systems, not isolated base models.",
            "The public files contain one recorded evaluation per submission and do not estimate run-to-run generation variance.",
            "Micro, repository-macro, and leave-one-repository-out scores answer different questions.",
            "This exploratory screen cannot be reported later as a preregistered confirmatory analysis.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "probe_report.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _write_csv(output_dir / "system_sensitivity.csv", ranking_rows)
    _write_markdown(output_dir / "README.md", report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root",
        type=Path,
        required=True,
        help="Local sparse clone of SWE-bench/experiments",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("runs/swebench_probe"),
    )
    parser.add_argument("--expected-instances", type=int, default=500)
    parser.add_argument("--minimum-systems", type=int, default=20)
    parser.add_argument("--minimum-repositories", type=int, default=10)
    parser.add_argument("--minimum-effective-repositories", type=float, default=8.0)
    parser.add_argument("--maximum-largest-repository-share", type=float, default=0.25)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = run_probe(
            args.repo_root.resolve(),
            args.output_dir.resolve(),
            expected_instances=args.expected_instances,
            minimum_systems=args.minimum_systems,
            minimum_repositories=args.minimum_repositories,
            minimum_effective_repositories=args.minimum_effective_repositories,
            maximum_largest_repository_share=(
                args.maximum_largest_repository_share
            ),
        )
    except ProbeError as exc:
        print(
            json.dumps(
                {
                    "probe_complete": False,
                    "error": str(exc),
                    "model_api_calls": 0,
                },
                ensure_ascii=True,
            ),
            file=sys.stderr,
        )
        return 2

    concise = {
        "probe_complete": True,
        "model_api_calls": 0,
        "data_availability": report["gates"]["data_availability"]["status"],
        "cross_repository_inference": report["gates"][
            "cross_repository_inference"
        ]["status"],
        "candidate_decision": report["gates"]["candidate_decision"],
        "systems": report["counts"]["systems"],
        "instances": report["counts"]["instances"],
        "repositories": report["counts"]["repositories"],
        "effective_repositories": round(
            report["cluster_diagnostics"]["effective_repository_count"], 3
        ),
        "largest_repository_share": round(
            report["cluster_diagnostics"]["largest_repository_share"], 4
        ),
        "report": str((args.output_dir / "probe_report.json").resolve()),
    }
    print(json.dumps(concise, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
