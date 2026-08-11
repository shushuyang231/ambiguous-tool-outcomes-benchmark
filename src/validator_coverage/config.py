from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StudyConfig:
    root: Path
    config_path: Path
    raw: dict[str, Any]

    @property
    def study(self) -> dict[str, Any]:
        return self.raw["study"]

    @property
    def provider(self) -> dict[str, Any]:
        return self.raw["provider"]

    @property
    def coverage(self) -> dict[str, int]:
        return self.raw["coverage"]

    @property
    def budget(self) -> dict[str, Any]:
        return self.raw["budget"]

    @property
    def safety(self) -> dict[str, Any]:
        return self.raw["safety"]

    def path(self, key: str) -> Path:
        return (self.root / self.raw["paths"][key]).resolve()


def load_config(path: Path) -> StudyConfig:
    path = path.resolve()
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    root = path.parent.parent.resolve()
    required_sections = {"study", "provider", "paths", "coverage", "budget", "safety"}
    missing = required_sections.difference(raw)
    if missing:
        raise ValueError(f"Config missing sections: {sorted(missing)}")
    if raw["provider"]["kind"] != "fake":
        raise ValueError("This pre-freeze scaffold permits only provider.kind='fake'.")
    if raw["safety"].get("allow_network") is not False:
        raise ValueError("Dry run requires safety.allow_network=false.")
    if raw["safety"].get("allow_real_provider") is not False:
        raise ValueError("Dry run requires safety.allow_real_provider=false.")
    if raw["study"].get("protocol_status") != "draft":
        raise ValueError("The offline config must remain in draft status.")
    return StudyConfig(root=root, config_path=path, raw=raw)
