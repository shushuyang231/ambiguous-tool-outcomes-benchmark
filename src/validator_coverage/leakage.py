from __future__ import annotations

from collections.abc import Iterable


FORBIDDEN_PROMPT_FRAGMENTS = {
    "data/gold",
    "data\\gold",
    '"gold_answer"',
    '"leakage_markers"',
    "mock_gold.jsonl",
}


class LeakageError(RuntimeError):
    pass


def audit_prompt(prompt: str, markers: Iterable[str] = ()) -> None:
    folded = prompt.casefold()
    found = [
        fragment
        for fragment in sorted(FORBIDDEN_PROMPT_FRAGMENTS)
        if fragment.casefold() in folded
    ]
    found.extend(marker for marker in markers if marker and marker.casefold() in folded)
    if found:
        raise LeakageError(f"Prompt leakage audit failed: {found}")

