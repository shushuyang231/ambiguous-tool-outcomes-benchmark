from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.provider_access_probe import load_plan, run_probe, select_by_hash


ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "configs/provider_plan.json"
CATALOG = ROOT / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl"


class ProviderAccessProbeTests(unittest.TestCase):
    def test_hash_subset_is_deterministic_and_balanced(self) -> None:
        templates = expand_catalog(load_catalog(CATALOG))
        first = select_by_hash(templates, per_family=2, seed="test-seed")
        second = select_by_hash(templates, per_family=2, seed="test-seed")
        self.assertEqual(first, second)
        lookup = {item.template_id: item.family for item in templates}
        self.assertEqual(set(Counter(lookup[item] for item in first).values()), {2})

    def test_plan_contains_no_secret_material(self) -> None:
        plan = load_plan(PLAN)
        self.assertFalse(plan["formal_api_authorized"])
        self.assertEqual(len(plan["providers"]), 4)

    def test_documented_provider_gate_passes_without_live_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = run_probe(PLAN, CATALOG, Path(temporary))
            self.assertEqual(report["candidate_decision"], "GO TO SECRET-FREE ADAPTER BUILD")
            self.assertFalse(report["live_account_access_verified"])
            self.assertEqual(report["formal_model_api_calls"], 0)
            self.assertEqual(len(report["pilot_smoke_template_ids"]), 3)
            self.assertTrue(all(report["checks"].values()))


if __name__ == "__main__":
    unittest.main()
