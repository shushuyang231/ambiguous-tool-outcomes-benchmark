from __future__ import annotations

import unittest
from pathlib import Path

from tools.build_sqj_artifact_release_candidate import ROOT, collect_files, secret_hits


class SqjArtifactReleaseCandidateTests(unittest.TestCase):
    def test_release_metadata_is_included(self) -> None:
        relatives = {path.relative_to(ROOT).as_posix() for path in collect_files()}
        self.assertIn("CITATION.cff", relatives)
        self.assertIn(
            "paper/sqj_submission/github_zenodo_release_plan_2026-08-11.md",
            relatives,
        )

    def test_citation_metadata_names_public_version_doi(self) -> None:
        citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        self.assertIn('version: 0.1.0', citation)
        self.assertIn('doi: "10.5281/zenodo.21888869"', citation)

    def test_public_tests_do_not_require_nonredistributed_live_ledgers(self) -> None:
        relatives = {path.relative_to(ROOT).as_posix() for path in collect_files()}
        self.assertIn("tests/test_counterfactual_engine.py", relatives)
        self.assertIn("tests/test_sqj_v14_external_validity_audit.py", relatives)
        self.assertNotIn("tests/test_authenticated_smoke.py", relatives)
        self.assertNotIn("tests/test_live_runtime.py", relatives)
        self.assertNotIn("tests/test_zhiyuan_quota_reset_continuation.py", relatives)

    def test_allowlist_excludes_raw_ledgers_and_archives(self) -> None:
        relatives = [path.as_posix().lower() for path in collect_files()]
        self.assertFalse(any("raw_responses" in path for path in relatives))
        self.assertFalse(any(path.endswith((".zip", ".whl", ".pyc")) for path in relatives))
        self.assertFalse(
            any(path.startswith("runs/") and "/authenticated_smoke/" in path for path in relatives)
        )

    def test_secret_shaped_payload_is_rejected(self) -> None:
        fake = b"sk-" + b"x" * 24
        self.assertTrue(secret_hits(Path("fixture.txt"), fake))


if __name__ == "__main__":
    unittest.main()
