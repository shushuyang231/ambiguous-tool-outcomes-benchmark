from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def combined_hash(paths: Iterable[Path], root: Path) -> str:
    entries: list[dict[str, str]] = []
    for path in sorted((p.resolve() for p in paths), key=lambda p: str(p).lower()):
        entries.append(
            {
                "path": path.relative_to(root.resolve()).as_posix(),
                "sha256": sha256_file(path),
            }
        )
    return sha256_text(canonical_json(entries))


def request_key(parts: dict[str, Any]) -> str:
    return sha256_text(canonical_json(parts))

