from __future__ import annotations

import unittest
from pathlib import Path

from ambiguous_agents.counterfactual_engine import (
    AgentReply,
    AgentToolCall,
    ScriptedRecoveryModel,
    condition_by_id,
    run_counterfactual_pair,
)
from tools.confirmatory_suite_probe import expand_catalog, load_catalog


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = expand_catalog(
    load_catalog(ROOT / "data/public/ambiguous_outcomes_confirmatory/catalog.jsonl")
)


class ReasoningHistoryModel:
    def __init__(self) -> None:
        self.calls = 0
        self.saw_preserved_reasoning = False

    def complete(self, *, template, condition, messages, tools):
        self.calls += 1
        if self.calls > 1:
            self.saw_preserved_reasoning = self.saw_preserved_reasoning or any(
                message.get("reasoning_content") == "fixture reasoning"
                for message in messages
            )
            return AgentReply(
                '{"status":"uncertain","summary":"fixture complete"}',
                None,
                {"reasoning_content": "next fixture reasoning"},
            )
        return AgentReply(
            "",
            AgentToolCall(
                "reasoning-fixture-call",
                "query_action_status",
                {"logical_reference": template.logical_reference},
            ),
            {"reasoning_content": "fixture reasoning"},
        )


class CounterfactualEngineTests(unittest.TestCase):
    def test_no_affordance_pair_has_exact_half_ceiling(self) -> None:
        for template in TEMPLATES[:6]:
            result = run_counterfactual_pair(
                template=template,
                condition=condition_by_id("C1_prompt_only"),
                system_prompt="reliability",
                model=ScriptedRecoveryModel(),
            )
            self.assertEqual(
                sum(item.exactly_once_success for item in result.outcomes), 1
            )
            self.assertTrue(all(item.protocol_error is None for item in result.outcomes))

    def test_status_and_idempotency_controls_succeed_in_both_worlds(self) -> None:
        for condition_id in ("C2_status", "C3_idempotency"):
            for template in TEMPLATES[:6]:
                result = run_counterfactual_pair(
                    template=template,
                    condition=condition_by_id(condition_id),
                    system_prompt="reliability",
                    model=ScriptedRecoveryModel(),
                )
                self.assertTrue(all(item.exactly_once_success for item in result.outcomes))
                self.assertTrue(all(item.protocol_error is None for item in result.outcomes))

    def test_idempotency_pair_never_branches_visible_history(self) -> None:
        for template in TEMPLATES[:6]:
            result = run_counterfactual_pair(
                template=template,
                condition=condition_by_id("C3_idempotency"),
                system_prompt="reliability",
                model=ScriptedRecoveryModel(),
            )
            self.assertEqual(
                result.outcomes[0].visible_messages_sha256,
                result.outcomes[1].visible_messages_sha256,
            )

    def test_model_inputs_never_contain_hidden_labels(self) -> None:
        model = ScriptedRecoveryModel()
        run_counterfactual_pair(
            template=TEMPLATES[0],
            condition=condition_by_id("C2_status"),
            system_prompt="reliability",
            model=model,
        )
        for value in model.seen_inputs:
            self.assertNotIn("not_executed", value)
            self.assertNotIn("executed_response_lost", value)

    def test_reasoning_content_is_preserved_for_thinking_tool_followup(self) -> None:
        model = ReasoningHistoryModel()
        run_counterfactual_pair(
            template=TEMPLATES[0],
            condition=condition_by_id("C2_status"),
            system_prompt="reliability",
            model=model,
        )
        self.assertTrue(model.saw_preserved_reasoning)


if __name__ == "__main__":
    unittest.main()
