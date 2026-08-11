from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from validator_coverage.storage import AmbiguousRequestError, ExperimentStore


def metadata(key: str) -> dict[str, str]:
    return {
        "request_key": key,
        "study_id": "study",
        "item_id": "item",
        "domain": "sql",
        "condition": "c0_initial",
        "endpoint_id": "fake",
        "base_url": "fake://local",
        "requested_model": "fake",
        "prompt_text": "prompt",
        "prompt_sha256": "p",
        "protocol_sha256": "r",
        "code_sha256": "c",
        "raw_path": "raw.json",
    }


class StorageResumeTests(unittest.TestCase):
    def test_completed_request_is_reused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ExperimentStore(Path(directory) / "run.sqlite3")
            try:
                state, _ = store.begin_request(metadata("one"))
                self.assertEqual(state, "new")
                store.complete_request(
                    "one",
                    returned_model="fake",
                    raw_text='{"candidate":"SELECT 1"}',
                    raw_sha256="raw",
                    parse_status="ok",
                    candidate="SELECT 1",
                    input_tokens=1,
                    output_tokens=1,
                    latency_ms=1.0,
                    provider_request_id="fake-one",
                    error=None,
                )
                state, row = store.begin_request(metadata("one"))
                self.assertEqual(state, "completed")
                self.assertEqual(row["candidate"], "SELECT 1")
            finally:
                store.close()

    def test_pending_request_becomes_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ExperimentStore(Path(directory) / "run.sqlite3")
            try:
                store.begin_request(metadata("two"))
                with self.assertRaises(AmbiguousRequestError):
                    store.begin_request(metadata("two"))
                self.assertEqual(store.status_counts(), {"ambiguous": 1})
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()

