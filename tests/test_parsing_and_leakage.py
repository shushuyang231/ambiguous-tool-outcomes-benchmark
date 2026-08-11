from __future__ import annotations

import unittest

from validator_coverage.leakage import LeakageError, audit_prompt
from validator_coverage.models import PublicItem
from validator_coverage.parsing import ParseError, parse_candidate


class ParsingAndLeakageTests(unittest.TestCase):
    def test_strict_candidate_json(self) -> None:
        self.assertEqual(parse_candidate('{"candidate":"SELECT 1"}'), "SELECT 1")
        with self.assertRaises(ParseError):
            parse_candidate("```json\n{\"candidate\":\"SELECT 1\"}\n```")
        with self.assertRaises(ParseError):
            parse_candidate('{"candidate":"SELECT 1","explanation":"extra"}')

    def test_gold_marker_is_blocked(self) -> None:
        with self.assertRaises(LeakageError):
            audit_prompt("task GOLD_SQL_SENTINEL_3M8", ["GOLD_SQL_SENTINEL_3M8"])
        with self.assertRaises(LeakageError):
            audit_prompt(r"read data\gold\answers.json", [])

    def test_public_item_rejects_gold_fields(self) -> None:
        value = {
            "item_id": "x",
            "domain": "sql",
            "instruction": "query",
            "schema": "table x(a)",
            "gold_answer": "SELECT a FROM x",
        }
        with self.assertRaises(ValueError):
            PublicItem.from_dict(value)


if __name__ == "__main__":
    unittest.main()

