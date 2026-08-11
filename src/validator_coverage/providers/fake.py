from __future__ import annotations

from .protocol import Provider
from ..hashing import sha256_text
from ..models import ProviderResponse


class FakeProvider(Provider):
    """Deterministic fixture provider. It never opens a network connection."""

    _candidates = {
        ("formula_001", "c0_initial"): "=MAX(A1:A3)",
        ("formula_001", "c1_blind"): "=MAX(A1:A3)",
        ("formula_001", "c2_one_visible"): "=MAX(A1:A3)",
        ("formula_001", "c3_three_visible"): "=SUM(A1:A3)",
        ("sql_001", "c0_initial"): "SELECT MAX(salary) FROM employees",
        ("sql_001", "c1_blind"): "SELECT MAX(salary) FROM employees",
        ("sql_001", "c2_one_visible"): "SELECT MAX(salary) FROM employees",
        ("sql_001", "c3_three_visible"): "SELECT SUM(salary) FROM employees",
    }

    def __init__(self, returned_model: str = "fake-deterministic-v1") -> None:
        self.returned_model = returned_model
        self.calls = 0

    def complete(self, *, prompt: str, item_id: str, condition: str) -> ProviderResponse:
        self.calls += 1
        try:
            candidate = self._candidates[(item_id, condition)]
        except KeyError as exc:
            raise RuntimeError(f"No fake response for {(item_id, condition)!r}") from exc
        raw_text = '{"candidate":' + _json_string(candidate) + "}"
        return ProviderResponse(
            raw_text=raw_text,
            returned_model=self.returned_model,
            input_tokens=max(1, len(prompt.encode("utf-8")) // 4),
            output_tokens=max(1, len(raw_text.encode("utf-8")) // 4),
            provider_request_id=f"fake-{sha256_text(prompt)[:16]}",
        )


def _json_string(value: str) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)

