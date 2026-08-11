import tempfile
import unittest
from pathlib import Path

from tools.precision_design_probe import (
    contrast_half_width,
    maximum_supported_icc,
    run_probe,
)


class PrecisionDesignProbeTests(unittest.TestCase):
    def test_half_width_increases_with_repeat_correlation(self) -> None:
        independent = contrast_half_width(
            templates=81,
            worlds=2,
            repeats=5,
            intraclass_correlation=0.0,
        )
        correlated = contrast_half_width(
            templates=81,
            worlds=2,
            repeats=5,
            intraclass_correlation=0.1,
        )
        self.assertLess(independent, correlated)
        self.assertLessEqual(correlated, 0.05)

    def test_supported_icc_is_close_to_point_one(self) -> None:
        threshold = maximum_supported_icc(
            templates=81,
            worlds=2,
            repeats=5,
            target_half_width=0.05,
        )
        self.assertGreaterEqual(threshold, 0.10)
        self.assertLess(threshold, 0.11)

    def test_sample_matrix_fits_episode_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = run_probe(Path(temporary), simulations=200)
        self.assertEqual(
            report["candidate_decision"],
            "GO TO CONFIRMATORY TEMPLATE CONSTRUCTION",
        )
        self.assertEqual(report["episode_budget"]["official_with_deepseek"], 3060)
        self.assertLessEqual(
            report["episode_budget"]["official_with_deepseek"],
            report["episode_budget"]["formal_cap"],
        )


if __name__ == "__main__":
    unittest.main()
