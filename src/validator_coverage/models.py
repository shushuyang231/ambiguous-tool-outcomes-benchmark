from __future__ import annotations

from dataclasses import dataclass
from typing import Any


PUBLIC_FORBIDDEN_KEYS = {
    "expected",
    "gold_answer",
    "leakage_markers",
    "visibility",
    "worlds",
}


@dataclass(frozen=True)
class PublicItem:
    item_id: str
    domain: str
    instruction: str
    schema: str

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "PublicItem":
        leaked = PUBLIC_FORBIDDEN_KEYS.intersection(value)
        if leaked:
            raise ValueError(f"Public item contains forbidden gold keys: {sorted(leaked)}")
        required = {"item_id", "domain", "instruction", "schema"}
        missing = required.difference(value)
        if missing:
            raise ValueError(f"Public item is missing keys: {sorted(missing)}")
        extra = set(value).difference(required)
        if extra:
            raise ValueError(f"Unreviewed public item keys: {sorted(extra)}")
        if value["domain"] not in {"sql", "formula"}:
            raise ValueError(f"Unsupported domain: {value['domain']!r}")
        return cls(**{key: str(value[key]) for key in required})


@dataclass(frozen=True)
class Feedback:
    world_id: str
    passed: bool
    diagnostic: str

    def public_dict(self) -> dict[str, Any]:
        return {
            "validator_case": self.world_id,
            "passed": self.passed,
            "diagnostic": self.diagnostic,
        }


@dataclass(frozen=True)
class ProviderResponse:
    raw_text: str
    returned_model: str
    input_tokens: int
    output_tokens: int
    provider_request_id: str


@dataclass(frozen=True)
class Evaluation:
    world_id: str
    visibility: str
    passed: bool
    diagnostic: str

