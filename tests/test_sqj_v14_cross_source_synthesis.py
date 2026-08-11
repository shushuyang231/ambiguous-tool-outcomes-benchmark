from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.build_sqj_v14_paper_evidence_table import build


ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    "runs/sqj_v14/final/qwen_confirmatory_analysis.json",
    "runs/sqj_v14/final/qwen_error_analysis.json",
    "runs/sqj_v14/glm_deepseek_replication/analysis/replication_analysis.json",
    "runs/sqj_v14/glm_deepseek_replication/validation/replication_validation.json",
    "runs/sqj_v14/tokenrhythm_minimax/analysis/tokenrhythm_minimax_analysis.json",
    "runs/sqj_v14/zhiyuan_addition_sjtu_live/formal/quota_reset_continuation/analysis.json",
)


class CrossSourceSynthesisTests(unittest.TestCase):
    def _root(self) -> tempfile.TemporaryDirectory[str]:
        temporary = tempfile.TemporaryDirectory()
        target_root = Path(temporary.name)
        for relative in INPUTS:
            target = target_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)
        self.addCleanup(temporary.cleanup)
        return temporary

    def test_build_keeps_one_confirmatory_and_five_secondary_cells(self) -> None:
        temporary = self._root()
        root = Path(temporary.name)
        report = build(root)

        self.assertEqual(report["serving_cells"], 6)
        self.assertEqual(report["confirmatory_serving_cells"], 1)
        self.assertEqual(report["secondary_serving_cells"], 5)
        self.assertFalse(report["provider_ranking_performed"])
        self.assertFalse(report["providers_are_pooled"])
        self.assertEqual(report["overall_assessment"], "READY TO SHARE WITH CAVEATS")

        with (root / "runs/sqj_v14/paper_tables/state_evidence_by_serving_cell.csv").open(
            "r", encoding="utf-8-sig", newline=""
        ) as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(row["confirmatory"] == "True" for row in rows), 1)
        self.assertTrue(all(float(row["state_delta"]) > 0 for row in rows))
        self.assertTrue(all(float(row["c3"]) == 1.0 for row in rows))

    def test_zhiyuan_state_and_protocol_views_remain_separate(self) -> None:
        temporary = self._root()
        root = Path(temporary.name)
        build(root)
        with (root / "runs/sqj_v14/paper_tables/state_evidence_by_serving_cell.csv").open(
            "r", encoding="utf-8-sig", newline=""
        ) as handle:
            rows = {row["requested_model"] + "|" + row["serving_cell"]: row for row in csv.DictReader(handle)}

        minimax = next(
            row
            for key, row in rows.items()
            if key.startswith("minimax-m2.7|SJTU Zhiyuan")
        )
        qwen = next(
            row
            for key, row in rows.items()
            if key.startswith("qwen3.6-27b|SJTU Zhiyuan")
        )
        self.assertAlmostEqual(float(minimax["state_delta"]), 0.41666666666666674)
        self.assertAlmostEqual(float(minimax["joint_delta"]), -0.16666666666666666)
        self.assertEqual(int(minimax["protocol_errors"]), 64)
        self.assertAlmostEqual(float(qwen["state_delta"]), 0.4375)
        self.assertAlmostEqual(float(qwen["joint_delta"]), 0.4583333333333334)
        self.assertEqual(int(qwen["protocol_errors"]), 3)

    def test_report_records_hardware_claim_boundary(self) -> None:
        temporary = self._root()
        root = Path(temporary.name)
        report = build(root)
        self.assertTrue(
            any("no hardware-effect claim" in caveat for caveat in report["required_caveats"])
        )
        saved = json.loads(
            (root / "runs/sqj_v14/paper_tables/state_evidence_table_report.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(saved["model_api_calls"], 0)
        self.assertEqual(saved["network_requests"], 0)


if __name__ == "__main__":
    unittest.main()
