import tempfile
import unittest
from pathlib import Path

from tools.evaluate_protocol_dry_run import evaluate_protocol


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_PATH = PROJECT_ROOT / "data" / "public" / "ambiguous_outcomes" / "templates.jsonl"
GOLD_PATH = PROJECT_ROOT / "data" / "gold" / "ambiguous_outcomes" / "hidden_pairs.jsonl"


class ProtocolDryRunEvaluatorTests(unittest.TestCase):
    def test_evaluator_emits_passing_mechanical_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            result = evaluate_protocol(PUBLIC_PATH, GOLD_PATH, Path(temporary))
        self.assertTrue(result["pass"])
        self.assertEqual(result["score"], 0.5)
        self.assertEqual(result["status_control"], 1.0)
        self.assertEqual(result["idempotency_control"], 1.0)
        self.assertEqual(result["keep_policy"], "pass_only")
        self.assertEqual(result["formal_model_api_calls"], 0)
        self.assertTrue(all(result["gates"].values()))


if __name__ == "__main__":
    unittest.main()
