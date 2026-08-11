from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from validator_coverage.hashing import sha256_file  # noqa: E402
from validator_coverage.io_utils import atomic_write_json  # noqa: E402


CONFIRMATION = "I_HAVE_REVIEWED_AND_FREEZE_THIS_PROTOCOL"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create a hash manifest only after human protocol review."
    )
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--public-data", type=Path, required=True)
    parser.add_argument("--gold-data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()

    if args.confirm != CONFIRMATION:
        raise SystemExit("Refusing freeze: exact confirmation phrase was not supplied.")
    protocol_text = args.protocol.read_text(encoding="utf-8")
    config_text = args.config.read_text(encoding="utf-8")
    blocked = ("NOT FROZEN", "Status: **DRAFT", 'protocol_status = "draft"')
    found = [value for value in blocked if value in protocol_text or value in config_text]
    if found:
        raise SystemExit(f"Refusing freeze: draft markers remain: {found}")

    manifest = {
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol_sha256": sha256_file(args.protocol),
        "config_sha256": sha256_file(args.config),
        "public_data_sha256": sha256_file(args.public_data),
        "gold_data_sha256": sha256_file(args.gold_data),
        "confirmation": args.confirm,
    }
    atomic_write_json(args.output, manifest)
    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

