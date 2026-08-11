from __future__ import annotations

import json


class ParseError(ValueError):
    pass


def parse_candidate(raw_text: str) -> str:
    try:
        value = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Response is not valid JSON: {exc}") from exc
    if not isinstance(value, dict) or set(value) != {"candidate"}:
        raise ParseError("Response must be an object with exactly one key: candidate")
    candidate = value["candidate"]
    if not isinstance(candidate, str) or not candidate.strip():
        raise ParseError("candidate must be a non-empty string")
    return candidate.strip()

