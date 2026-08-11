from __future__ import annotations

import unittest

from validator_coverage.evaluators.formula import (
    FormulaSafetyError,
    evaluate_formula,
)
from validator_coverage.evaluators.sql import SqlSafetyError, evaluate_sql


class SafeEvaluatorTests(unittest.TestCase):
    def test_formula_allowlist(self) -> None:
        cells = {"A1": 1, "A2": 2, "A3": 3}
        self.assertEqual(evaluate_formula("=SUM(A1:A3)", cells), 6)
        with self.assertRaises(FormulaSafetyError):
            evaluate_formula("=WEBSERVICE(A1)", cells)

    def test_sql_read_only_and_single_statement(self) -> None:
        tables = {
            "employees": {
                "columns": ["id", "salary"],
                "rows": [[1, 10], [2, 20]],
            }
        }
        self.assertEqual(
            evaluate_sql(
                "SELECT SUM(salary) FROM employees",
                tables,
                max_virtual_machine_steps=10000,
            ),
            [[30]],
        )
        for unsafe in (
            "DROP TABLE employees",
            "SELECT 1; SELECT 2",
            "PRAGMA database_list",
            "ATTACH DATABASE 'x' AS y",
        ):
            with self.subTest(unsafe=unsafe), self.assertRaises(SqlSafetyError):
                evaluate_sql(
                    unsafe, tables, max_virtual_machine_steps=10000
                )


if __name__ == "__main__":
    unittest.main()

