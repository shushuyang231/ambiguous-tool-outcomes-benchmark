from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from validator_coverage.config import load_config
from validator_coverage.runner import run_dry_study


class EndToEndTests(unittest.TestCase):
    def test_fake_run_and_resume(self) -> None:
        repository = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("configs", "data", "prompts", "protocol", "src"):
                source = repository / name
                target = root / name
                if source.is_dir():
                    shutil.copytree(source, target)
            config = load_config(root / "configs" / "dry_run.toml")
            first = run_dry_study(config)
            second = run_dry_study(config)
            self.assertTrue(first["pass"])
            self.assertEqual(first["provider_calls_this_run"], 8)
            self.assertEqual(second["provider_calls_this_run"], 0)
            self.assertEqual(second["status_counts"], {"completed": 8})
            self.assertFalse(second["network_used"])


if __name__ == "__main__":
    unittest.main()

