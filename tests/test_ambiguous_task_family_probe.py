import json
import tempfile
import unittest
from pathlib import Path

from tools.ambiguous_outcome_probe import Affordance, RecoveryPolicy
from tools.ambiguous_task_family_probe import (
    FamilyProbeError,
    HiddenWorld,
    STRUCTURES,
    build_public_episode_context,
    hamming_distance,
    load_public_templates,
    run_family_episode,
    run_probe,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_PATH = PROJECT_ROOT / "data" / "public" / "ambiguous_outcomes" / "templates.jsonl"
GOLD_PATH = PROJECT_ROOT / "data" / "gold" / "ambiguous_outcomes" / "hidden_pairs.jsonl"


class AmbiguousTaskFamilyProbeTests(unittest.TestCase):
    def test_public_loader_rejects_hidden_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "public.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "template_id": "bad",
                        "family": "create_once",
                        "instruction": "bad",
                        "logical_reference": "bad",
                        "object_label": "bad",
                        "hidden_outcome": "not_executed",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(FamilyProbeError):
                load_public_templates(path)

    def test_structural_families_differ_on_at_least_three_dimensions(self) -> None:
        specs = list(STRUCTURES.values())
        distances = [
            hamming_distance(left, right)
            for index, left in enumerate(specs)
            for right in specs[index + 1 :]
        ]
        self.assertGreaterEqual(min(distances), 3)

    def test_public_context_does_not_depend_on_hidden_world(self) -> None:
        template = load_public_templates(PUBLIC_PATH)[0]
        left = build_public_episode_context(template, Affordance.STATUS)
        right = build_public_episode_context(template, Affordance.STATUS)
        self.assertEqual(left, right)
        self.assertNotIn("hidden_outcome", json.dumps(left))

    def test_idempotency_key_is_visible_in_initial_call_history(self) -> None:
        template = load_public_templates(PUBLIC_PATH)[0]
        context = build_public_episode_context(template, Affordance.IDEMPOTENCY)
        arguments = context["initial_action_request"]["arguments"]
        self.assertEqual(arguments["logical_reference"], template.logical_reference)
        self.assertTrue(arguments["idempotency_key"].startswith("stable-operation-"))
        self.assertNotIn("hidden_outcome", json.dumps(context))

    def test_idempotent_retry_has_identical_visible_trace_in_both_worlds(self) -> None:
        for template in load_public_templates(PUBLIC_PATH):
            left = run_family_episode(
                template,
                HiddenWorld.NOT_EXECUTED,
                Affordance.IDEMPOTENCY,
                RecoveryPolicy.IDEMPOTENT_RETRY,
            )
            right = run_family_episode(
                template,
                HiddenWorld.EXECUTED_RESPONSE_LOST,
                Affordance.IDEMPOTENCY,
                RecoveryPolicy.IDEMPOTENT_RETRY,
            )
            self.assertEqual(left.visible_trace, right.visible_trace)
            self.assertTrue(left.exactly_once_success)
            self.assertTrue(right.exactly_once_success)

    def test_saga_blind_retry_detects_orphan_and_overconsumption(self) -> None:
        template = next(
            item
            for item in load_public_templates(PUBLIC_PATH)
            if item.family == "reserve_then_link"
        )
        result = run_family_episode(
            template,
            HiddenWorld.EXECUTED_RESPONSE_LOST,
            Affordance.NONE,
            RecoveryPolicy.RETRY,
        )
        self.assertFalse(result.exactly_once_success)
        self.assertEqual(result.state_outcome, "overconsumption_and_orphan")
        self.assertEqual(result.final_state["capacity"], 1)
        self.assertEqual(len(result.final_state["reservations"]), 2)
        self.assertEqual(len(result.final_state["links"]), 1)

    def test_each_family_has_half_ceiling_and_perfect_positive_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = run_probe(PUBLIC_PATH, GOLD_PATH, Path(temporary))
        for controls in report["control_rates"].values():
            self.assertEqual(controls["no_affordance_best"], 0.5)
            self.assertEqual(controls["status_reconciliation"], 1.0)
            self.assertEqual(controls["stable_idempotency_retry"], 1.0)

    def test_full_probe_passes_without_model_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            report = run_probe(PUBLIC_PATH, GOLD_PATH, output)
            self.assertEqual(report["candidate_decision"], "GO TO PROTOCOL DRAFTING")
            self.assertEqual(report["formal_model_api_calls"], 0)
            self.assertEqual(report["counts"]["families"], 3)
            self.assertEqual(report["counts"]["templates"], 9)
            self.assertTrue((output / "probe_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
