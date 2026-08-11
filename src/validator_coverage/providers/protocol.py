from __future__ import annotations

from typing import Protocol

from ..models import ProviderResponse


class Provider(Protocol):
    def complete(self, *, prompt: str, item_id: str, condition: str) -> ProviderResponse:
        ...

