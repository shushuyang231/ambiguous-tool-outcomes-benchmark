from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.audit_sqj_v14_external_validity import ROOT, audit


class SqjV14ExternalValidityAuditTests(unittest.TestCase):
    def test_realism_audit_passes_without_network_or_model_calls(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "report.json"
            report = audit(ROOT, output_path=output)
        self.assertEqual(
            report["candidate_decision"],
            "PASS WITH EXPLICIT SYNTHETIC-REALISM BOUNDARY",
        )
        self.assertEqual(report["model_api_calls"], 0)
        self.assertEqual(report["network_requests"], 0)
        self.assertEqual(report["contexts"], 27)
        self.assertEqual(report["generated_templates"], 81)
        self.assertEqual(report["mechanism_exemplars"], 5)

    def test_audit_separates_domain_grounding_from_endpoint_replay(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            report = audit(ROOT, output_path=Path(name) / "report.json")
        self.assertTrue(report["checks"]["endpoint_replay_not_claimed"])
        self.assertTrue(report["checks"]["production_representativeness_not_claimed"])
        self.assertTrue(report["checks"]["affordances_not_attributed_to_every_context"])
        self.assertTrue(report["checks"]["experimental_contract_boundary_explicit"])

    def test_all_machine_checks_are_true(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            report = audit(ROOT, output_path=Path(name) / "report.json")
        self.assertTrue(all(report["checks"].values()))


if __name__ == "__main__":
    unittest.main()
