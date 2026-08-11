from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .models import Feedback, PublicItem


def _template(prompts_dir: Path, condition: str) -> str:
    return (prompts_dir / f"{condition}.txt").read_text(encoding="utf-8").strip()


def initial_prompt(prompts_dir: Path, item: PublicItem) -> str:
    public_payload = {
        "item_id": item.item_id,
        "domain": item.domain,
        "instruction": item.instruction,
        "schema": item.schema,
    }
    return (
        f"{_template(prompts_dir, 'c0_initial')}\n\n"
        "PUBLIC_TASK:\n"
        f"{json.dumps(public_payload, ensure_ascii=False, sort_keys=True)}"
    )


def revision_prompt(
    prompts_dir: Path,
    condition: str,
    item: PublicItem,
    initial_candidate: str,
    feedback: Iterable[Feedback],
) -> str:
    payload = {
        "item_id": item.item_id,
        "domain": item.domain,
        "instruction": item.instruction,
        "schema": item.schema,
        "initial_candidate": initial_candidate,
        "visible_validator_feedback": [entry.public_dict() for entry in feedback],
    }
    return (
        f"{_template(prompts_dir, condition)}\n\n"
        "PUBLIC_TASK_AND_ALLOWED_FEEDBACK:\n"
        f"{json.dumps(payload, ensure_ascii=False, sort_keys=True)}"
    )

