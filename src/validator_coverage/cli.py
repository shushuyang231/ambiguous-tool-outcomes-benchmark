from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .config import load_config
from .runner import run_dry_study


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline validator-coverage research scaffold"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    dry = subparsers.add_parser("dry-run", help="Run fake responses only; no network")
    dry.add_argument("--config", type=Path, default=Path("configs/dry_run.toml"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "dry-run":
        report = run_dry_study(load_config(args.config))
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 0 if report["pass"] else 1
    raise AssertionError(f"Unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
