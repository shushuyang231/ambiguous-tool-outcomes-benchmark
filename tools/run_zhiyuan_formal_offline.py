#!/usr/bin/env python3
"""Run the frozen Zhiyuan schedule with fake or authenticated transport."""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import AmbiguousTransmissionError, HttpsJsonTransport, LiveRuntimeError, sha256_text
from ambiguous_agents.live_runtime_complete_response_v14 import complete_protocol_violation_attempts
from ambiguous_agents.live_runtime_protocol_v14 import execute_pair_with_protocol_persistence
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.live_runtime_zhiyuan_v14 import ZhiyuanCompleteResponseRetryingModelV14
from ambiguous_agents.rate_limited_transport_v14 import RateLimitedTransport
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import (
    FORMAL_MODELS,
    MANIFEST,
    PROVIDER_ID,
    ZhiyuanReplicationError,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    runtime_bundle_hash,
)


CONFIRMATION = "I_APPROVE_SQJ_V1_4_ZHIYUAN_FORMAL_INFERENCE"


def _smoke_is_valid(run_root: Path) -> bool:
    path = run_root / "authenticated_smoke" / PROVIDER_ID / "smoke_report.json"
    if not path.is_file():
        return False
    report = json.loads(path.read_text(encoding="utf-8"))
    return (
        report.get("candidate_decision") == "GO TO OFFLINE RUNNER INTEGRATION"
        or report.get("candidate_decision") == "GO TO FROZEN ZHIYUAN FORMAL BLOCK"
    ) and report.get("confirmatory_evidence") is False


def execute_next_prefix(
    *,
    root: Path,
    max_pairs: int,
    transport: Any,
    environ: dict[str, str] | None = None,
    run_root_override: Path | None = None,
    offline_test_mode: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    policy, schedule_all, specs = load_frozen_design(root)
    if max_pairs <= 0 or max_pairs > int(policy["formal_pairs_default"]):
        raise ZhiyuanReplicationError(
            f"max_pairs must be between 1 and {policy['formal_pairs_default']}"
        )
    if offline_test_mode:
        if isinstance(transport, HttpsJsonTransport):
            raise ZhiyuanReplicationError("Offline mode cannot use live transport")
    else:
        default_live_root = root / "runs/sqj_v14/zhiyuan_addition_sjtu_live"
        if not _smoke_is_valid(run_root_override or default_live_root):
            raise ZhiyuanReplicationError("Technical smoke must pass before formal inference")

    authorization = {
        model: resolve_live_authorization_v14(spec, environ)
        for model, spec in specs.items()
    }
    run_root = run_root_override or root / (
        "runs/sqj_v14/zhiyuan_addition_sjtu_corrected_offline"
        if offline_test_mode
        else "runs/sqj_v14/zhiyuan_addition_sjtu_live"
    )
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    bundle_sha, code_hashes = runtime_bundle_hash(
        root, entry_points=("tools/run_zhiyuan_formal_offline.py",)
    )
    processed = 0
    completed_new = 0
    exhausted_new = 0
    stopped_error_class: str | None = None
    stopped_error_text: str | None = None
    model_summaries: dict[str, dict[str, Any]] = {}
    attempts_before = 0
    try:
        attempts_before = len(
            [
                row
                for row in ledger.rows()
                if str(row["run_id"]).startswith(
                    f"formal-{policy['proposal_id']}-{PROVIDER_ID}"
                )
            ]
        )
        for model_name in FORMAL_MODELS:
            if processed >= max_pairs:
                break
            spec = specs[model_name]
            schedule = provider_schedule(schedule_all, model_name)
            run_id = f"formal-{policy['proposal_id']}-{PROVIDER_ID}-{model_name}"
            existing_ids = {
                str(row["pair_id"])
                for row in ledger.pair_rows()
                if row["run_id"] == run_id and row["provider_id"] == PROVIDER_ID
            }
            for row in schedule:
                if processed >= max_pairs:
                    break
                pair_id = str(row["pair_id"])
                if pair_id in existing_ids:
                    continue
                template = templates.get(str(row["template_id"]))
                if template is None:
                    raise ZhiyuanReplicationError(f"Unknown template: {row['template_id']}")
                prompt = (root / str(row["prompt_path"])).read_text(encoding="utf-8").strip()
                if sha256_text(prompt) != row["prompt_sha256"]:
                    raise ZhiyuanReplicationError(f"Prompt hash mismatch: {pair_id}")
                prior_violations = complete_protocol_violation_attempts(
                    ledger, spec=spec, run_id=run_id
                )
                derived_invalid_tokens = sum(item.total_tokens for _, item in prior_violations)
                pair_spec = spec.__class__(
                    **{
                        **spec.__dict__,
                        "hard_total_token_cap": int(policy["hard_total_token_cap_default"])
                        - derived_invalid_tokens,
                    }
                )
                model = ZhiyuanCompleteResponseRetryingModelV14(
                    spec=pair_spec,
                    authorization=authorization[model_name],
                    transport=transport,
                    ledger=ledger,
                    protocol_id=str(policy["protocol_id"]),
                    manifest_sha256=sha256_file(root / MANIFEST),
                    run_id=run_id,
                    run_kind="formal",
                    pair_id=pair_id,
                    repetition=int(row["repetition"]),
                    run_attempt_cap=int(policy["formal_http_attempt_cap_per_model"]),
                    raw_directory=run_root / "formal" / PROVIDER_ID / model_name / "raw",
                    runtime_code_sha256=bundle_sha,
                    maximum_attempts_per_logical_request=int(policy["maximum_attempts_per_logical_request"]),
                    retry_backoff_seconds=tuple(policy["retry_backoff_seconds"]),
                    sleep_fn=sleep_fn,
                )
                try:
                    execute_pair_with_protocol_persistence(
                        ledger=ledger,
                        model=model,
                        template=template,
                        condition=condition_by_id(str(row["condition_id"])),
                        system_prompt=prompt,
                    )
                except AmbiguousTransmissionError as exc:
                    processed += 1
                    exhausted_new += 1
                    existing_ids.add(pair_id)
                    stopped_error_class = type(exc).__name__
                    stopped_error_text = str(exc)
                    continue
                except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
                    stopped_error_class = type(exc).__name__
                    stopped_error_text = str(exc)
                    break
                processed += 1
                completed_new += 1
                existing_ids.add(pair_id)
            if stopped_error_class and not isinstance(transport, ScriptedOfflineTransport):
                break

        attempts = [row for row in ledger.rows() if str(row["run_id"]).startswith(f"formal-{policy['proposal_id']}-{PROVIDER_ID}")]
        pairs = [row for row in ledger.pair_rows() if str(row["run_id"]).startswith(f"formal-{policy['proposal_id']}-{PROVIDER_ID}")]
    finally:
        ledger.close()

    input_tokens = sum(int(row["input_tokens"] or 0) for row in attempts)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in attempts)
    for model_name in FORMAL_MODELS:
        expected = {str(row["pair_id"]) for row in provider_schedule(schedule_all, model_name)}
        model_run_id = f"formal-{policy['proposal_id']}-{PROVIDER_ID}-{model_name}"
        model_rows = [row for row in pairs if row["run_id"] == model_run_id]
        observed = {str(row["pair_id"]) for row in model_rows}
        counts = Counter(str(row["status"]) for row in model_rows)
        model_summaries[model_name] = {
            "scheduled_pairs": len(expected),
            "recorded_pairs": len(model_rows),
            "completed_pairs": counts["completed"],
            "infrastructure_failure_pairs": counts["infrastructure_failure"],
            "provider_block_pairs": counts["provider_blocked"],
            "missing_pairs": len(expected - observed),
        }
    missing = sum(int(row["missing_pairs"]) for row in model_summaries.values())
    blocked = sum(int(row["provider_block_pairs"]) for row in model_summaries.values())
    if stopped_error_class or blocked:
        decision = "STOP AND REVIEW ZHIYUAN FORMAL PREFIX"
    elif missing:
        decision = "CONTINUE FROZEN ZHIYUAN FORMAL PREFIX"
    else:
        decision = "ZHIYUAN FORMAL BLOCK COMPLETE"
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "execution_id": policy["proposal_id"],
        "provider_id": PROVIDER_ID,
        "serving_source": policy["serving_source"],
        "attribution_text_zh": policy["attribution_text_zh"],
        "hardware_backend": policy["hardware_backend"],
        "software_backend": policy["software_backend"],
        "candidate_decision": decision,
        "confirmatory_evidence": False,
        "scheduled_pairs": int(policy["formal_pairs_default"]),
        "recorded_pairs": len(pairs),
        "completed_pairs": sum(int(item["completed_pairs"]) for item in model_summaries.values()),
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": completed_new,
        "newly_exhausted_pairs_this_process": exhausted_new,
        "model_summaries": model_summaries,
        "new_http_attempts_this_process": len(attempts) - attempts_before,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "request_rate_limit_per_minute": int(policy["request_rate_limit_per_minute"]),
        "minimum_request_interval_seconds": round(
            60.0 / int(policy["request_rate_limit_per_minute"]), 3
        ),
        "list_price_estimate": cost_estimate(policy, input_tokens, output_tokens),
        "stopped_error_class": stopped_error_class,
        "stopped_error_text": stopped_error_text,
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "api_key_persisted": False,
    }
    output = run_root / "formal" / PROVIDER_ID / "progress.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pairs", type=int, default=72)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"error": "Exact Zhiyuan formal confirmation is required"}))
        return 2
    root = Path(__file__).resolve().parents[1]
    policy_for_transport = json.loads(
        (root / "configs/zhiyuan_addition_proposal_v1_4.json").read_text(
            encoding="utf-8"
        )
    )
    transport = (
        ScriptedOfflineTransport()
        if args.offline
        else RateLimitedTransport(
            HttpsJsonTransport(),
            requests_per_minute=int(policy_for_transport["request_rate_limit_per_minute"]),
        )
    )
    try:
        report = execute_next_prefix(
            root=root,
            max_pairs=args.max_pairs,
            transport=transport,
            environ={"SJTU_ZHIYUAN_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"}
            if args.offline
            else None,
            offline_test_mode=args.offline,
            sleep_fn=lambda _seconds: None,
        )
    except Exception as exc:
        print(json.dumps({"candidate_decision": "STOP AND REVIEW ZHIYUAN FORMAL PREFIX", "error": f"{type(exc).__name__}: {exc}"}, sort_keys=True))
        return 2
    visible = {key: report[key] for key in ("candidate_decision", "confirmatory_evidence", "provider_id", "scheduled_pairs", "recorded_pairs", "completed_pairs", "new_http_attempts_this_process", "total_tokens", "model_summaries", "report")}
    print(json.dumps(visible, ensure_ascii=False, sort_keys=True))
    return 0 if not report["candidate_decision"].startswith("STOP") else 3


if __name__ == "__main__":
    raise SystemExit(main())
