from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from validator_coverage.config import load_config  # noqa: E402
from validator_coverage.hashing import sha256_file  # noqa: E402
from validator_coverage.io_utils import read_jsonl  # noqa: E402
from validator_coverage.leakage import audit_prompt  # noqa: E402
from validator_coverage.models import PublicItem  # noqa: E402
from validator_coverage.prompts import initial_prompt  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "configs/dry_run.toml")
    args = parser.parse_args()
    config = load_config(args.config)
    items = [
        PublicItem.from_dict(value) for value in read_jsonl(config.path("public_items"))
    ]
    gold_records = {
        value["item_id"]: value for value in read_jsonl(config.path("gold_items"))
    }
    protocol_text = config.path("protocol").read_text(encoding="utf-8")
    checks: dict[str, bool] = {
        "offline_fixture_config_is_draft": config.study["protocol_status"] == "draft",
        "rejected_research_protocol_is_marked": "REJECTED protocol" in protocol_text,
        "fake_provider_only": config.provider["kind"] == "fake",
        "network_disabled": config.safety["allow_network"] is False,
        "real_provider_disabled": config.safety["allow_real_provider"] is False,
        "public_gold_ids_match": {item.item_id for item in items} == set(gold_records),
        "at_least_three_visible_worlds": all(
            sum(world["visibility"] == "visible" for world in record["worlds"]) >= 3
            for record in gold_records.values()
        ),
        "at_least_one_hidden_world": all(
            any(world["visibility"] == "hidden" for world in record["worlds"])
            for record in gold_records.values()
        ),
    }
    for item in items:
        prompt = initial_prompt(config.path("prompts_dir"), item)
        audit_prompt(prompt, gold_records[item.item_id]["leakage_markers"])
    checks["initial_prompts_pass_leakage_audit"] = True
    report = {
        "pass": all(checks.values()),
        "checks": checks,
        "protocol_sha256": sha256_file(config.path("protocol")),
        "public_data_sha256": sha256_file(config.path("public_items")),
        "gold_data_sha256": sha256_file(config.path("gold_items")),
        "message": (
            "Audit only. Offline fixtures remain usable, but the research protocol "
            "is rejected and was not frozen."
        ),
    }
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
