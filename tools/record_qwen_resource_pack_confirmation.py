#!/usr/bin/env python3
"""Record a human-verified Alibaba resource-pack deduction for the v1.4 smoke."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from tools.protocol_freeze_audit import sha256_file


CONFIRMATION = "I_VERIFIED_QWEN_PLUS_RESOURCE_PACK_DEDUCTION_IN_ALIBABA_CONSOLE"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observed-deduction-tokens", type=int, required=True)
    parser.add_argument("--confirm", required=True)
    args = parser.parse_args()
    if args.confirm != CONFIRMATION or args.observed_deduction_tokens <= 0:
        print(json.dumps({"candidate_decision": "NO-GO", "error": "Exact confirmation and a positive observed deduction are required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    smoke_path = root / "runs/sqj_v14/authenticated_smoke/aliyun_qwen_beijing/smoke_report.json"
    audit_path = root / "runs/sqj_v14/authenticated_smoke/aliyun_qwen_beijing/smoke_audit.json"
    smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    reported = int(smoke["total_tokens"])
    tolerance = max(10, round(reported * 0.02))
    difference = abs(args.observed_deduction_tokens - reported)
    checks = {
        "smoke_waited_for_manual_confirmation": str(smoke.get("candidate_decision", "")).startswith("WAIT"),
        "smoke_audit_passed": str(audit.get("audit_decision", "")).startswith("PASS"),
        "model_exact": smoke.get("requested_model") == "qwen-plus"
        and smoke.get("returned_models") == ["qwen-plus"],
        "deduction_matches_reported_tokens_within_tolerance": difference <= tolerance,
        "pilot_and_formal_still_not_authorized": smoke.get("pilot_authorized") is False
        and smoke.get("formal_authorized") is False,
    }
    report = {
        "schema_version": 1,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": "RESOURCE PACK CONFIRMED - GO TO PILOT EXECUTION-LAYER DESIGN"
        if all(checks.values())
        else "NO-GO: BILLING EVIDENCE DOES NOT RECONCILE",
        "human_attestation": True,
        "attestation_scope": "manual observation of Alibaba Cloud billing/resource-plan console for this smoke only",
        "provider_id": "aliyun_qwen_beijing",
        "requested_model": "qwen-plus",
        "api_reported_total_tokens": reported,
        "console_observed_resource_pack_deduction_tokens": args.observed_deduction_tokens,
        "absolute_difference_tokens": difference,
        "allowed_tolerance_tokens": tolerance,
        "smoke_report_sha256": sha256_file(smoke_path),
        "smoke_audit_sha256": sha256_file(audit_path),
        "pilot_authorized": False,
        "formal_authorized": False,
        "checks": checks,
    }
    output = root / "runs/sqj_v14/billing/qwen_smoke_resource_pack_confirmation.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        existing = json.loads(output.read_text(encoding="utf-8"))
        if existing != report:
            print(json.dumps({"candidate_decision": "NO-GO", "error": "Existing billing attestation differs; refusing overwrite"}))
            return 2
    else:
        output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    print(json.dumps(report, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("RESOURCE") else 3


if __name__ == "__main__":
    raise SystemExit(main())
