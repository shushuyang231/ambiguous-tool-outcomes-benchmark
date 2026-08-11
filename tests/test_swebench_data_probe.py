import json
import tempfile
import unittest
from pathlib import Path

from tools.swebench_data_probe import (
    competition_ranks,
    effective_cluster_count,
    load_submission,
    run_probe,
)


class SwebenchDataProbeTests(unittest.TestCase):
    def _write_result(
        self,
        root: Path,
        name: str,
        *,
        resolved: list[str],
        unresolved: list[str],
    ) -> Path:
        path = root / "evaluation" / "verified" / name / "results" / "results.json"
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps(
                {
                    "no_generation": unresolved,
                    "no_logs": [],
                    "resolved": resolved,
                }
            ),
            encoding="utf-8",
        )
        (path.parent.parent / "metadata.yaml").write_text(
            "tags:\n  system:\n    attempts: '1'\n",
            encoding="utf-8",
        )
        return path

    def test_effective_cluster_count_penalizes_imbalance(self) -> None:
        self.assertAlmostEqual(
            effective_cluster_count({"large": 3, "small": 1}),
            1.6,
        )

    def test_competition_ranks_preserve_ties(self) -> None:
        ranks = competition_ranks({"a": 0.8, "b": 0.8, "c": 0.5})
        self.assertEqual(ranks, {"a": 1, "b": 1, "c": 3})

    def test_duplicate_entries_are_recorded_not_double_counted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = self._write_result(
                root,
                "system-a",
                resolved=["org__large-1", "org__large-1"],
                unresolved=["org__small-2"],
            )
            submission = load_submission(path)
            self.assertEqual(submission.resolved, frozenset({"org__large-1"}))
            self.assertEqual(submission.duplicate_entries, 1)
            self.assertEqual(submission.attempts, "1")

    def test_probe_separates_data_and_inference_gates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ids = [
                "org__large-1",
                "org__large-2",
                "org__large-3",
                "org__small-4",
            ]
            self._write_result(
                root,
                "system-a",
                resolved=ids[:3],
                unresolved=ids[3:],
            )
            self._write_result(
                root,
                "system-b",
                resolved=ids[1:],
                unresolved=ids[:1],
            )
            report = run_probe(
                root,
                root / "output",
                expected_instances=4,
                minimum_systems=2,
                minimum_repositories=2,
                minimum_effective_repositories=2.0,
                maximum_largest_repository_share=0.60,
            )
            self.assertEqual(report["gates"]["data_availability"]["status"], "PASS")
            self.assertEqual(
                report["gates"]["cross_repository_inference"]["status"],
                "FAIL",
            )
            self.assertEqual(report["counts"]["instances"], 4)
            self.assertEqual(report["counts"]["systems"], 2)
            self.assertTrue((root / "output" / "system_sensitivity.csv").is_file())


if __name__ == "__main__":
    unittest.main()
