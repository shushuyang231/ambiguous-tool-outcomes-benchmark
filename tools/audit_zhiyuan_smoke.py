#!/usr/bin/env python3
"""Audit the retained authenticated Zhiyuan smoke without making network calls."""

from __future__ import annotations

import json
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import PROVIDER_ID


ROOT = Path(__file__).resolve().parents[1]
RUN_ROOT = ROOT / "runs/sqj_v14/zhiyuan_addition_sjtu_live"
REPORT_PATH = RUN_ROOT / "authenticated_smoke" / PROVIDER_ID / "smoke_report.json"
EXPECTED_ENDPOINT = "https://models.sjtu.edu.cn/api/v1"


def audit(root: Path = ROOT) -> dict[str, object]:
    if not REPORT_PATH.is_file():
        return {"passed": False, "error": f"Missing smoke report: {REPORT_PATH}"}
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    checks = report.get("checks") or {}
    code_hashes = report.get("code_file_hashes") or {}
    current_hashes = {
        str(relative): sha256_file(root / str(relative))
        for relative in code_hashes
        if (root / str(relative)).is_file()
    }
    hash_match = current_hashes == {str(k): str(v) for k, v in code_hashes.items()}
    expected_checks = {
        "decision_is_go": report.get("candidate_decision")
        == "GO TO FROZEN ZHIYUAN FORMAL BLOCK",
        "nonconfirmatory": report.get("confirmatory_evidence") is False,
        "provider_exact": report.get("provider_id") == PROVIDER_ID,
        "endpoint_exact": report.get("endpoint_url") == EXPECTED_ENDPOINT,
        "requested_model_exact": report.get("requested_model") == "deepseek-reasoner",
        "returned_model_exact": report.get("returned_models") == ["deepseek-reasoner"],
        "new_authenticated_attempts": int(report.get("new_http_attempts_this_process", 0)) > 0,
        "new_pair_not_reused": report.get("pair_execution_mode") == "new",
        "all_behavioral_checks_pass": set(checks) >= {
            "returned_model_identity_exact",
            "wire_contract_exact",
            "valid_multi_turn_tool_followup",
            "two_hidden_worlds_observed",
            "one_completed_pair",
        }
        and all(bool(value) for value in checks.values()),
        "api_key_not_persisted": report.get("api_key_persisted") is False,
        "code_hashes_match": hash_match,
    }
    return {
        "passed": all(expected_checks.values()),
        "checks": expected_checks,
        "report": str(REPORT_PATH.resolve()),
        "model_api_calls": 0,
        "network_requests": 0,
    }


def main() -> int:
    result = audit()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["passed"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
