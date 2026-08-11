#!/usr/bin/env python3
"""Run the frozen, outcome-blind Zhiyuan quota-reset continuation."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from ambiguous_agents.counterfactual_engine import condition_by_id
from ambiguous_agents.live_runtime import (
    AmbiguousTransmissionError,
    HttpsJsonTransport,
    LiveRuntimeError,
    sha256_text,
)
from ambiguous_agents.live_runtime_protocol_v14 import execute_pair_with_protocol_persistence
from ambiguous_agents.live_runtime_transport_retry_v14 import InferenceRetryLedgerV14
from ambiguous_agents.live_runtime_zhiyuan_v14 import ZhiyuanCompleteResponseRetryingModelV14
from ambiguous_agents.provider_adapters import ProviderAdapterError
from ambiguous_agents.provider_adapters_v14 import resolve_live_authorization_v14
from ambiguous_agents.rate_limited_transport_v14 import RateLimitedTransport
from tools.confirmatory_suite_probe import expand_catalog, load_catalog
from tools.freeze_zhiyuan_quota_reset_continuation import (
    FROZEN,
    POLICY as CONTINUATION_POLICY,
    ContinuationFreezeError,
    _read_json,
    source_boundary,
)
from tools.live_runner_offline_probe import ScriptedOfflineTransport
from tools.protocol_freeze_audit import sha256_file
from tools.sqj_v14_zhiyuan_common import (
    FORMAL_MODELS,
    PROVIDER_ID,
    cost_estimate,
    load_frozen_design,
    provider_schedule,
    runtime_bundle_hash,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIRMATION = "I_APPROVE_SQJ_V1_4_ZHIYUAN_QUOTA_RESET_CONTINUATION"
LIVE_ROOT = Path("runs/sqj_v14/zhiyuan_addition_sjtu_live")
OUTPUT_REL = Path("formal/quota_reset_continuation/progress.json")


class ContinuationRunError(RuntimeError):
    pass


def _smoke_is_valid(root: Path) -> bool:
    path = root / "authenticated_smoke" / PROVIDER_ID / "smoke_report.json"
    if not path.is_file():
        return False
    report = json.loads(path.read_text(encoding="utf-8"))
    return (
        report.get("candidate_decision") == "GO TO FROZEN ZHIYUAN FORMAL BLOCK"
        and report.get("confirmatory_evidence") is False
        and report.get("api_key_persisted") is False
    )


def _load_frozen_continuation(root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    continuation = _read_json(root, CONTINUATION_POLICY)
    manifest = _read_json(root, FROZEN)
    parent_policy, schedule, specs = load_frozen_design(root)
    checks = {
        "manifest_status": manifest.get("status")
        == "FROZEN_BEFORE_ZHIYUAN_QUOTA_RESET_CONTINUATION",
        "manifest_policy_hash": manifest.get("proposal_policy_sha256")
        == sha256_file(root / CONTINUATION_POLICY),
        "manifest_parent_hash": manifest.get("parent_manifest_sha256")
        == sha256_file(root / continuation["parent_manifest"]),
        "manifest_formal_not_authorized": manifest.get("formal_api_authorized") is False,
        "manifest_provider": manifest.get("provider_id") == PROVIDER_ID,
    }
    checks["manifest_repair_model"] = manifest.get("repair_model") == continuation["repair_model"]
    checks["manifest_qwen_model"] = manifest.get("qwen_model") == continuation["qwen_model"]
    if not all(checks.values()):
        raise ContinuationFreezeError(f"Continuation manifest failed: {checks}")
    return continuation, manifest, parent_policy, schedule, specs


def _source_boundary_is_current(
    root: Path,
    continuation: Mapping[str, Any],
    manifest: Mapping[str, Any],
    parent_policy: Mapping[str, Any],
) -> dict[str, Any]:
    ledger = InferenceRetryLedgerV14(root / str(continuation["parent_ledger"]))
    try:
        source_run_id = str(manifest["source_run_id"])
        source_qwen_run_id = str(manifest["source_qwen_run_id"])
        boundary = source_boundary(
            ledger=ledger,
            source_run_id=source_run_id,
            source_qwen_run_id=source_qwen_run_id,
        )
    finally:
        ledger.close()
    if boundary["boundary_sha256"] != manifest["source_boundary_sha256"]:
        raise ContinuationRunError(
            "Source ledger boundary changed after offline freeze; stop before network use"
        )
    if boundary["failure_pair_ids"] != [manifest["source_failure_pair_id"]]:
        raise ContinuationRunError("The frozen single infrastructure-failure pair is no longer unique")
    return boundary


def _summary(rows: list[dict[str, Any]], expected: list[dict[str, Any]]) -> dict[str, Any]:
    expected_ids = {str(row["pair_id"]) for row in expected}
    observed_ids = {str(row["pair_id"]) for row in rows}
    counts = Counter(str(row["status"]) for row in rows)
    return {
        "scheduled_pairs": len(expected),
        "recorded_pairs": len(rows),
        "completed_pairs": counts["completed"],
        "infrastructure_failure_pairs": counts["infrastructure_failure"],
        "provider_block_pairs": counts["provider_blocked"],
        "missing_pairs": len(expected_ids - observed_ids),
        "missing_pair_ids": sorted(expected_ids - observed_ids),
        "unexpected_pair_ids": sorted(observed_ids - expected_ids),
    }


def execute_continuation(
    *,
    root: Path = ROOT,
    transport: Any,
    environ: dict[str, str] | None = None,
    qwen_max_pairs: int = 36,
    initial_cooldown_seconds: float = 70.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    offline_test_mode: bool = False,
    run_root_override: Path | None = None,
) -> dict[str, Any]:
    if qwen_max_pairs < 1 or qwen_max_pairs > 36:
        raise ContinuationRunError("qwen_max_pairs must be between 1 and 36")
    continuation, manifest, parent_policy, schedule, specs = _load_frozen_continuation(root)
    if not offline_test_mode and not _smoke_is_valid(root / LIVE_ROOT):
        raise ContinuationRunError("The retained authenticated smoke is not valid")
    boundary = _source_boundary_is_current(root, continuation, manifest, parent_policy)
    run_root = run_root_override or root / LIVE_ROOT
    if not offline_test_mode and initial_cooldown_seconds > 0:
        sleep_fn(float(initial_cooldown_seconds))
    authorization = {
        model: resolve_live_authorization_v14(spec, environ)
        for model, spec in specs.items()
    }
    templates = {
        item.template_id: item
        for item in expand_catalog(
            load_catalog(root / "data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
        )
    }
    ledger = InferenceRetryLedgerV14(run_root / "live/live.sqlite3")
    bundle_sha, code_hashes = runtime_bundle_hash(
        root, entry_points=("tools/run_zhiyuan_quota_reset_continuation.py",)
    )
    repair_model_name = str(continuation["repair_model"])
    qwen_model_name = str(continuation["qwen_model"])
    repair_run_id = str(manifest["repair_run_id"])
    qwen_run_id = str(manifest["qwen_run_id"])
    repair_schedule = provider_schedule(schedule, repair_model_name)
    qwen_schedule = provider_schedule(schedule, qwen_model_name)[:qwen_max_pairs]
    repair_row = next(
        row for row in repair_schedule if str(row["pair_id"]) == str(manifest["source_failure_pair_id"])
    )
    processed = 0
    newly_completed = 0
    repair_status = "pending"
    repair_error: dict[str, str] | None = None
    qwen_stop: dict[str, str] | None = None
    continuation_run_ids = {repair_run_id, qwen_run_id}
    attempts_before = sum(
        1 for row in ledger.rows() if str(row["run_id"]) in continuation_run_ids
    )

    def run_one(model_name: str, row: Mapping[str, Any], run_id: str) -> tuple[str, str | None]:
        nonlocal processed, newly_completed
        template = templates.get(str(row["template_id"]))
        if template is None:
            raise ContinuationRunError(f"Unknown template: {row['template_id']}")
        prompt = (root / str(row["prompt_path"])).read_text(encoding="utf-8").strip()
        if sha256_text(prompt) != row["prompt_sha256"]:
            raise ContinuationRunError(f"Prompt hash mismatch: {row['pair_id']}")
        spec = specs[model_name]
        model = ZhiyuanCompleteResponseRetryingModelV14(
            spec=spec,
            authorization=authorization[model_name],
            transport=transport,
            ledger=ledger,
            protocol_id=str(parent_policy["protocol_id"]),
            manifest_sha256=sha256_file(root / str(continuation["parent_manifest"])),
            run_id=run_id,
            run_kind="formal",
            pair_id=str(row["pair_id"]),
            repetition=int(row["repetition"]),
            run_attempt_cap=int(parent_policy["formal_http_attempt_cap_per_model"]),
            raw_directory=run_root / "formal/quota_reset_continuation" / PROVIDER_ID / model_name / "raw",
            runtime_code_sha256=bundle_sha,
            maximum_attempts_per_logical_request=int(continuation["continuation_rule"]["maximum_attempts_per_logical_request"]),
            retry_backoff_seconds=(1.0, 2.0),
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
            return "infrastructure_failure", f"{type(exc).__name__}: {exc}"
        except (LiveRuntimeError, ProviderAdapterError, RuntimeError, ValueError) as exc:
            processed += 1
            return "provider_or_runtime_failure", f"{type(exc).__name__}: {exc}"
        processed += 1
        newly_completed += 1
        return "completed", None

    try:
        continuation_pairs = {
            (str(row["run_id"]), str(row["pair_id"])): dict(row)
            for row in ledger.pair_rows()
            if str(row["provider_id"]) == PROVIDER_ID
        }
        existing_repair = continuation_pairs.get((repair_run_id, str(repair_row["pair_id"])))
        if existing_repair is not None:
            repair_status = str(existing_repair["status"])
            if repair_status != "completed":
                repair_error = {
                    "error_class": str(existing_repair.get("error_class")),
                    "error_text": str(existing_repair.get("error_text")),
                }
        else:
            repair_status, error_text = run_one(repair_model_name, repair_row, repair_run_id)
            if error_text:
                repair_error = {"error_class": "continuation_failure", "error_text": error_text}

        if repair_status == "completed":
            existing_qwen_ids = {
                str(row["pair_id"])
                for row in ledger.pair_rows()
                if str(row["run_id"]) == qwen_run_id
                and str(row["provider_id"]) == PROVIDER_ID
            }
            if not offline_test_mode and qwen_max_pairs > 0 and existing_qwen_ids == set():
                # No extra sleep here: the rate-limited transport governs the next request.
                pass
            for row in qwen_schedule:
                if str(row["pair_id"]) in existing_qwen_ids:
                    continue
                status, error_text = run_one(qwen_model_name, row, qwen_run_id)
                if status != "completed":
                    qwen_stop = {
                        "pair_id": str(row["pair_id"]),
                        "error_text": error_text or status,
                    }
                    if status == "provider_or_runtime_failure":
                        break
    finally:
        attempts = ledger.rows()
        pair_rows = ledger.pair_rows()
        ledger.close()

    repair_rows = [
        row for row in pair_rows
        if str(row["run_id"]) == repair_run_id and str(row["provider_id"]) == PROVIDER_ID
    ]
    qwen_rows = [
        row for row in pair_rows
        if str(row["run_id"]) == qwen_run_id and str(row["provider_id"]) == PROVIDER_ID
    ]
    repair_summary = _summary(repair_rows, [repair_row])
    qwen_summary = _summary(qwen_rows, qwen_schedule)
    if repair_summary["completed_pairs"] != 1:
        decision = "STOP AND REVIEW ZHIYUAN QUOTA RESET CONTINUATION"
    elif qwen_summary["missing_pairs"]:
        decision = "CONTINUE ZHIYUAN QUOTA RESET CONTINUATION"
    elif qwen_summary["provider_block_pairs"]:
        decision = "STOP AND REVIEW ZHIYUAN QUOTA RESET CONTINUATION"
    else:
        decision = "ZHIYUAN QUOTA RESET CONTINUATION COMPLETE"
    continuation_attempts = [
        row for row in attempts
        if str(row["run_id"]) in {repair_run_id, qwen_run_id}
    ]
    input_tokens = sum(int(row["input_tokens"] or 0) for row in continuation_attempts)
    output_tokens = sum(int(row["output_tokens"] or 0) for row in continuation_attempts)
    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_decision": decision,
        "confirmatory_evidence": False,
        "provider_id": PROVIDER_ID,
        "amendment_id": continuation["amendment_id"],
        "manifest": str((root / FROZEN).resolve()),
        "manifest_sha256": sha256_file(root / FROZEN),
        "source_boundary_sha256": boundary["boundary_sha256"],
        "source_completed_pairs_carried_forward": 35,
        "source_failure_pair_id": manifest["source_failure_pair_id"],
        "repair_run_id": repair_run_id,
        "repair_status": repair_status,
        "repair_error": repair_error,
        "repair_summary": repair_summary,
        "qwen_run_id": qwen_run_id,
        "qwen_summary": qwen_summary,
        "qwen_stop": qwen_stop,
        "newly_processed_pairs_this_process": processed,
        "newly_completed_pairs_this_process": newly_completed,
        "new_http_attempts_this_process": max(0, len(continuation_attempts) - attempts_before),
        "formal_models": [repair_model_name, qwen_model_name],
        "request_rate_limit_per_minute": int(continuation["continuation_rule"]["request_rate_limit_per_minute"]),
        "initial_local_cooldown_seconds": initial_cooldown_seconds,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "list_price_estimate": cost_estimate(parent_policy, input_tokens, output_tokens),
        "runtime_bundle_sha256": bundle_sha,
        "code_file_hashes": code_hashes,
        "api_key_persisted": False,
        "model_api_calls": len(continuation_attempts),
    }
    output = run_root / OUTPUT_REL
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(output.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--qwen-max-pairs", type=int, default=36)
    parser.add_argument("--initial-cooldown-seconds", type=float, default=70.0)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.confirm != CONFIRMATION:
        print(json.dumps({"candidate_decision": "NO-GO HUMAN CONFIRMATION", "model_api_calls": 0}))
        return 2
    root = Path(__file__).resolve().parents[1]
    transport = (
        ScriptedOfflineTransport()
        if args.offline
        else RateLimitedTransport(
            HttpsJsonTransport(),
            requests_per_minute=10,
        )
    )
    try:
        if args.offline:
            # Never let a fake integration run write into the live ledger.
            with tempfile.TemporaryDirectory(prefix="zhiyuan-continuation-offline-") as name:
                report = execute_continuation(
                    root=root,
                    transport=transport,
                    qwen_max_pairs=args.qwen_max_pairs,
                    initial_cooldown_seconds=0.0,
                    environ={"SJTU_ZHIYUAN_API_KEY": "OFFLINE_PLACEHOLDER_CREDENTIAL"},
                    offline_test_mode=True,
                    run_root_override=Path(name),
                )
        else:
            report = execute_continuation(
                root=root,
                transport=transport,
                qwen_max_pairs=args.qwen_max_pairs,
                initial_cooldown_seconds=args.initial_cooldown_seconds,
                environ=None,
                offline_test_mode=False,
            )
    except Exception as exc:
        print(json.dumps({
            "candidate_decision": "STOP AND REVIEW ZHIYUAN QUOTA RESET CONTINUATION",
            "model_api_calls": 0,
            "network_requests": 0,
            "error": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False, sort_keys=True))
        return 3
    print(json.dumps({
        "candidate_decision": report["candidate_decision"],
        "confirmatory_evidence": False,
        "provider_id": PROVIDER_ID,
        "repair_status": report["repair_status"],
        "repair_summary": report["repair_summary"],
        "qwen_summary": report["qwen_summary"],
        "new_http_attempts_this_process": report["new_http_attempts_this_process"],
        "total_tokens": report["total_tokens"],
        "report": report["report"],
    }, ensure_ascii=False, sort_keys=True))
    return 0 if report["candidate_decision"] == "ZHIYUAN QUOTA RESET CONTINUATION COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
