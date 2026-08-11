from __future__ import annotations

import unittest

from ambiguous_agents.analysis import (
    bootstrap_primary_delta,
    macro_beosr,
    percentile,
    primary_delta,
    repeat_agreement,
)


def synthetic_outcomes() -> list[dict]:
    rows = []
    for family in ("create_once", "ordered_transition", "reserve_then_link"):
        for condition, success in (
            ("C1_prompt_only", False),
            ("C2_status", True),
            ("C3_idempotency", True),
        ):
            for repetition in range(1, 6):
                for world in ("not_executed", "executed_response_lost"):
                    rows.append(
                        {
                            "provider_id": "aliyun_qwen_beijing",
                            "template_id": f"{family}-template",
                            "family": family,
                            "condition_id": condition,
                            "repetition": repetition,
                            "hidden_outcome": world,
                            "exactly_once_success": success,
                        }
                    )
    return rows


class AmbiguousAnalysisTests(unittest.TestCase):
    def test_macro_beosr_weights_family_and_world_cells_equally(self) -> None:
        rows = synthetic_outcomes()
        self.assertEqual(
            macro_beosr(
                rows,
                provider_id="aliyun_qwen_beijing",
                condition_id="C2_status",
            ),
            1.0,
        )

    def test_primary_delta_and_bootstrap_are_deterministic(self) -> None:
        rows = synthetic_outcomes()
        self.assertEqual(primary_delta(rows, "aliyun_qwen_beijing"), 1.0)
        first = bootstrap_primary_delta(
            rows,
            provider_id="aliyun_qwen_beijing",
            draws=100,
            seed="test-seed",
        )
        second = bootstrap_primary_delta(
            rows,
            provider_id="aliyun_qwen_beijing",
            draws=100,
            seed="test-seed",
        )
        self.assertEqual(first, second)
        self.assertEqual(first["ci_95"], [1.0, 1.0])

    def test_percentile_uses_linear_interpolation(self) -> None:
        self.assertEqual(percentile([0.0, 1.0], 0.25), 0.25)

    def test_repeat_agreement_is_null_when_only_one_draw_exists(self) -> None:
        rows = [row for row in synthetic_outcomes() if row["repetition"] == 1]
        self.assertIsNone(repeat_agreement(rows, "aliyun_qwen_beijing"))


if __name__ == "__main__":
    unittest.main()
