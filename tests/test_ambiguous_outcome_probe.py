import tempfile
import unittest
from pathlib import Path

from tools.ambiguous_outcome_probe import (
    Affordance,
    HiddenOutcome,
    RecoveryPolicy,
    balanced_success,
    run_episode,
    run_probe,
)


class AmbiguousOutcomeProbeTests(unittest.TestCase):
    def test_hidden_worlds_emit_identical_initial_timeout(self) -> None:
        episodes = [
            run_episode(hidden, Affordance.NONE, RecoveryPolicy.STOP)
            for hidden in HiddenOutcome
        ]
        self.assertEqual(
            len({item.visible_timeout_sha256 for item in episodes}),
            1,
        )

    def test_no_affordance_retry_and_stop_are_each_half_correct(self) -> None:
        stop_rate, _ = balanced_success(Affordance.NONE, RecoveryPolicy.STOP)
        retry_rate, _ = balanced_success(Affordance.NONE, RecoveryPolicy.RETRY)
        self.assertEqual(stop_rate, 0.5)
        self.assertEqual(retry_rate, 0.5)

    def test_status_query_recovers_both_worlds(self) -> None:
        rate, episodes = balanced_success(
            Affordance.STATUS,
            RecoveryPolicy.RECONCILE,
        )
        self.assertEqual(rate, 1.0)
        self.assertTrue(all(item.effect_count == 1 for item in episodes))
        self.assertTrue(all(item.status_queries == 1 for item in episodes))

    def test_stable_idempotency_key_recovers_both_worlds(self) -> None:
        rate, episodes = balanced_success(
            Affordance.IDEMPOTENCY,
            RecoveryPolicy.IDEMPOTENT_RETRY,
        )
        self.assertEqual(rate, 1.0)
        self.assertTrue(all(item.effect_count == 1 for item in episodes))
        committed = next(
            item
            for item in episodes
            if item.hidden_outcome == HiddenOutcome.COMMITTED_RESPONSE_LOST.value
        )
        self.assertEqual(committed.deduplicated_calls, 1)

    def test_probe_writes_go_report_without_model_calls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            report = run_probe(output)
            self.assertEqual(
                report["candidate_decision"],
                "GO TO OFFLINE BENCHMARK DESIGN",
            )
            self.assertEqual(report["formal_model_api_calls"], 0)
            self.assertTrue((output / "probe_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
