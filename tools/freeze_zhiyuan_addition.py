#!/usr/bin/env python3
"""Create the immutable offline manifest for the SJTU Zhiyuan amendment."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ambiguous_agents.zhiyuan_replication_v14 import (
    FORMAL_MODELS,
    PROVIDER_ID,
    derive_zhiyuan_schedule,
    derived_schedule_sha256,
    load_parent_schedule,
)
from tools.protocol_freeze_audit import sha256_file


ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "configs/zhiyuan_addition_proposal_v1_4.json"
PARENT_MANIFEST = ROOT / "protocol/frozen_manifest_sqj_v1_4.json"
PARENT_SCHEDULE = ROOT / "protocol/execution_schedules_sqj_v1_4/formal_schedule.jsonl"
SCHEDULE_PATH = ROOT / (
    "protocol/execution_schedules_sqj_v1_4_zhiyuan/formal_schedule.jsonl"
)
MANIFEST_PATH = ROOT / "protocol/frozen_manifest_zhiyuan_addition_v1_4.json"


class FreezeError(RuntimeError):
    pass


def _write_or_verify(path: Path, text: str) -> None:
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise FreezeError(f"Immutable artifact already exists with different bytes: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _manifest_text(manifest: dict[str, Any]) -> str:
    return json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def freeze(root: Path = ROOT) -> dict[str, Any]:
    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    if policy.get("status") != "PROPOSED_NOT_FROZEN":
        raise FreezeError("The proposal must be PROPOSED_NOT_FROZEN at the freeze boundary")
    if not PARENT_MANIFEST.is_file() or not PARENT_SCHEDULE.is_file():
        raise FreezeError("Frozen parent manifest or schedule is missing")
    parent = json.loads(PARENT_MANIFEST.read_text(encoding="utf-8"))
    if parent.get("protocol_id") != policy.get("protocol_id"):
        raise FreezeError("Parent protocol identifier does not match the proposal")

    parent_manifest_sha = sha256_file(PARENT_MANIFEST)
    parent_schedule_sha = sha256_file(PARENT_SCHEDULE)
    parent_rows = load_parent_schedule(PARENT_SCHEDULE)
    rows = derive_zhiyuan_schedule(parent_rows)
    expected = len(FORMAL_MODELS) * int(policy["formal_pairs_per_model"])
    if len(rows) != expected:
        raise FreezeError(f"Expected {expected} derived rows, found {len(rows)}")
    if len({str(row["pair_id"]) for row in rows}) != len(rows):
        raise FreezeError("Derived pair IDs are not unique")
    models = Counter(str(row["requested_model"]) for row in rows)
    conditions = Counter(str(row["condition_id"]) for row in rows)
    families = Counter(str(row["family"]) for row in rows)
    if models != Counter({model: int(policy["formal_pairs_per_model"]) for model in FORMAL_MODELS}):
        raise FreezeError(f"Unexpected model block counts: {models}")
    expected_condition = {name: 24 for name in policy["conditions"]}
    if conditions != expected_condition:
        raise FreezeError(f"Unexpected condition counts: {conditions}")
    if any(count != 24 for count in families.values()) or len(families) != 3:
        raise FreezeError(f"Unexpected family counts: {families}")

    schedule_text = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for row in rows
    )
    _write_or_verify(SCHEDULE_PATH, schedule_text)
    schedule_sha = sha256_file(SCHEDULE_PATH)
    proposal_sha = sha256_file(POLICY_PATH)
    derived_sha = derived_schedule_sha256(rows)
    previous_frozen_at = None
    if MANIFEST_PATH.is_file():
        try:
            previous_frozen_at = json.loads(
                MANIFEST_PATH.read_text(encoding="utf-8")
            ).get("frozen_at_utc")
        except (OSError, json.JSONDecodeError):
            previous_frozen_at = None
    manifest = {
        "schema_version": 1,
        "status": "FROZEN_BEFORE_ZHIYUAN_SMOKE",
        "protocol_id": policy["protocol_id"],
        "amendment_id": policy["proposal_id"],
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "attribution_text_zh": policy["attribution_text_zh"],
        "deployment_type": policy["deployment_type"],
        "hardware_backend": policy["hardware_backend"],
        "software_backend": policy["software_backend"],
        "base_url": policy["base_url"],
        "credential_environment": policy["credential_environment"],
        "parent_manifest": str(PARENT_MANIFEST.relative_to(root)).replace("\\", "/"),
        "parent_manifest_sha256": parent_manifest_sha,
        "parent_schedule": str(PARENT_SCHEDULE.relative_to(root)).replace("\\", "/"),
        "parent_schedule_sha256": parent_schedule_sha,
        "proposal_policy": str(POLICY_PATH.relative_to(root)).replace("\\", "/"),
        "proposal_policy_sha256": proposal_sha,
        "formal_schedule": str(SCHEDULE_PATH.relative_to(root)).replace("\\", "/"),
        "formal_schedule_sha256": schedule_sha,
        "derived_schedule_sha256": derived_sha,
        "formal_models": list(FORMAL_MODELS),
        "formal_pairs_per_model": int(policy["formal_pairs_per_model"]),
        "formal_pairs": len(rows),
        "conditions": list(policy["conditions"]),
        "condition_counts": dict(sorted(conditions.items())),
        "family_counts": dict(sorted(families.items())),
        "formal_api_authorized": False,
        "authenticated_smoke_is_confirmatory_evidence": False,
        "model_api_calls_at_freeze": 0,
        "network_requests_at_freeze": 0,
        "frozen_at_utc": previous_frozen_at or datetime.now(timezone.utc).isoformat(),
        "freeze_boundary": (
            "No credential was read and no smoke or formal inference was sent. "
            "A later smoke gate must pass before any formal request."
        ),
    }
    manifest_text = _manifest_text(manifest)
    _write_or_verify(MANIFEST_PATH, manifest_text)
    return {
        "candidate_decision": "FROZEN - GO TO OFFLINE ZHIYUAN RUNNER INTEGRATION",
        "model_api_calls": 0,
        "network_requests": 0,
        "provider_id": PROVIDER_ID,
        "formal_models": list(FORMAL_MODELS),
        "formal_pairs": len(rows),
        "derived_schedule_sha256": derived_sha,
        "formal_schedule_sha256": schedule_sha,
        "manifest": str(MANIFEST_PATH.resolve()),
    }


def main() -> int:
    try:
        report = freeze()
    except Exception as exc:
        print(
            json.dumps(
                {
                    "candidate_decision": "NO-GO OFFLINE ZHIYUAN AMENDMENT FREEZE",
                    "model_api_calls": 0,
                    "network_requests": 0,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 3
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
