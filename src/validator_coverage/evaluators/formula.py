from __future__ import annotations

import math
import re
from typing import Any


FORMULA_PATTERN = re.compile(
    r"^=\s*(SUM|MAX|MIN|AVERAGE)\s*\(\s*([A-Z]+)([1-9][0-9]*)\s*:\s*"
    r"([A-Z]+)([1-9][0-9]*)\s*\)\s*$",
    re.IGNORECASE,
)


class FormulaSafetyError(ValueError):
    pass


def evaluate_formula(candidate: str, cells: dict[str, Any]) -> float:
    match = FORMULA_PATTERN.fullmatch(candidate.strip())
    if not match:
        raise FormulaSafetyError(
            "Unsupported formula syntax; allowed functions are SUM, MAX, MIN and AVERAGE "
            "over one same-column contiguous range."
        )
    function, start_column, start_row, end_column, end_row = match.groups()
    start_column = start_column.upper()
    end_column = end_column.upper()
    if start_column != end_column:
        raise FormulaSafetyError("Only a same-column range is allowed in the dry run.")
    start = int(start_row)
    end = int(end_row)
    if end < start or end - start > 1000:
        raise FormulaSafetyError("Invalid or excessive formula range.")
    values: list[float] = []
    for row in range(start, end + 1):
        key = f"{start_column}{row}"
        value = cells.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FormulaSafetyError(f"Missing or non-numeric cell: {key}")
        values.append(float(value))
    function = function.upper()
    if function == "SUM":
        return sum(values)
    if function == "MAX":
        return max(values)
    if function == "MIN":
        return min(values)
    if function == "AVERAGE":
        return sum(values) / len(values)
    raise AssertionError("Regex admitted an unhandled function")


def values_equal(observed: Any, expected: Any) -> bool:
    if isinstance(observed, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(float(observed), float(expected), rel_tol=1e-9, abs_tol=1e-9)
    return observed == expected

