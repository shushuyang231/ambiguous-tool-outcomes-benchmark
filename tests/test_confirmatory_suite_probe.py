from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.confirmatory_suite_probe import (
    ConfirmatorySuiteError,
    expand_catalog,
    load_catalog,
    run_probe,
)


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"
GOLD_RULE = ROOT / "data/gold/ambiguous_outcomes_confirmatory/pairing_rule.json"
DEVELOPMENT = ROOT / "data/public/ambiguous_outcomes/templates.jsonl"


class ConfirmatorySuiteProbeTests(unittest.TestCase):
    def test_catalog_expands_to_balanced_unique_suite(self) -> None:
        templates = expand_catalog(load_catalog(CATALOG))
        self.assertEqual(len(templates), 81)
        self.assertEqual(len({item.template_id for item in templates}), 81)
        self.assertEqual(len({item.instruction for item in templates}), 81)
        for family in {item.family for item in templates}:
            self.assertEqual(sum(item.family == family for item in templates), 27)

    def test_public_catalog_rejects_hidden_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "catalog.jsonl"
            row = {key: "x" for key in (
                "context_id",
                "create_object",
                "transition_object",
                "transition_from",
                "transition_to",
                "reserve_resource",
                "link_target",
            )}
            row["world"] = "not_executed"
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaises(ConfirmatorySuiteError):
                load_catalog(path)

    def test_full_confirmatory_probe_passes_without_model_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = run_probe(CATALOG, GOLD_RULE, DEVELOPMENT, Path(temporary))
            self.assertEqual(report["candidate_decision"], "GO TO FAKE-AGENT MATRIX")
            self.assertEqual(report["formal_model_api_calls"], 0)
            self.assertTrue(all(report["checks"].values()))
            self.assertEqual(report["counts"]["gold_pairs"], 162)


if __name__ == "__main__":
    unittest.main()
