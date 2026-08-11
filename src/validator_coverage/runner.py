from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .analysis import build_report
from .config import StudyConfig
from .evaluators import GoldStore
from .hashing import combined_hash, request_key, sha256_file, sha256_text
from .io_utils import atomic_write_json, read_jsonl
from .leakage import audit_prompt
from .models import Evaluation, Feedback, PublicItem
from .parsing import ParseError, parse_candidate
from .prompts import initial_prompt, revision_prompt
from .providers import FakeProvider
from .storage import ExperimentStore


EVALUATOR_VERSION = "dry-safe-evaluator-v1"


def run_dry_study(config: StudyConfig) -> dict[str, Any]:
    public_items = [
        PublicItem.from_dict(value) for value in read_jsonl(config.path("public_items"))
    ]
    if len({item.item_id for item in public_items}) != len(public_items):
        raise ValueError("Duplicate public item_id")

    gold = GoldStore(
        config.path("gold_items"),
        sql_max_virtual_machine_steps=int(
            config.safety["sql_max_virtual_machine_steps"]
        ),
    )
    public_ids = {item.item_id for item in public_items}
    if public_ids != gold.item_ids():
        raise ValueError("Public/gold item_id sets differ")

    code_files = [
        path
        for base in ("src", "prompts", "configs", "protocol")
        for path in (config.root / base).rglob("*")
        if path.is_file()
    ]
    code_hash = combined_hash(code_files, config.root)
    protocol_hash = sha256_file(config.path("protocol"))
    config_hash = sha256_file(config.config_path)
    public_data_hash = sha256_file(config.path("public_items"))
    gold_data_hash = sha256_file(config.path("gold_items"))
    evaluator_version = f"{EVALUATOR_VERSION}:{gold_data_hash[:16]}"
    provider = FakeProvider(config.provider["requested_model"])
    store = ExperimentStore(config.path("database"))
    try:
        max_requests = int(config.budget["max_requests"])
        for item in public_items:
            markers = gold.leakage_markers(item.item_id)
            initial_text = initial_prompt(config.path("prompts_dir"), item)
            initial_candidate = _execute_and_evaluate(
                config=config,
                store=store,
                gold=gold,
                provider=provider,
                item=item,
                condition="c0_initial",
                prompt=initial_text,
                leakage_markers=markers,
                protocol_hash=protocol_hash,
                code_hash=code_hash,
                config_hash=config_hash,
                public_data_hash=public_data_hash,
                gold_data_hash=gold_data_hash,
                evaluator_version=evaluator_version,
                max_requests=max_requests,
            )
            initial_results = gold.evaluate(item.item_id, item.domain, initial_candidate)
            visible = [result for result in initial_results if result.visibility == "visible"]
            for condition in config.study["conditions"]:
                if condition == "c0_initial":
                    continue
                feedback_count = int(config.coverage[condition])
                feedback = [
                    Feedback(
                        world_id=result.world_id,
                        passed=result.passed,
                        diagnostic=result.diagnostic,
                    )
                    for result in visible[:feedback_count]
                ]
                prompt = revision_prompt(
                    config.path("prompts_dir"),
                    condition,
                    item,
                    initial_candidate,
                    feedback,
                )
                _execute_and_evaluate(
                    config=config,
                    store=store,
                    gold=gold,
                    provider=provider,
                    item=item,
                    condition=condition,
                    prompt=prompt,
                    leakage_markers=markers,
                    protocol_hash=protocol_hash,
                    code_hash=code_hash,
                    config_hash=config_hash,
                    public_data_hash=public_data_hash,
                    gold_data_hash=gold_data_hash,
                    evaluator_version=evaluator_version,
                    max_requests=max_requests,
                )

        report = build_report(
            store,
            expected_items=len(public_items),
            expected_conditions=list(config.study["conditions"]),
            provider_calls_this_run=provider.calls,
        )
        report.update(
            {
                "study_id": config.study["study_id"],
                "protocol_status": config.study["protocol_status"],
                "protocol_sha256": protocol_hash,
                "config_sha256": config_hash,
                "public_data_sha256": public_data_hash,
                "gold_data_sha256": gold_data_hash,
                "code_snapshot_sha256": code_hash,
                "network_used": False,
                "provider_kind": "fake",
            }
        )
        atomic_write_json(config.path("report"), report)
        return report
    finally:
        store.close()


def _execute_and_evaluate(
    *,
    config: StudyConfig,
    store: ExperimentStore,
    gold: GoldStore,
    provider: FakeProvider,
    item: PublicItem,
    condition: str,
    prompt: str,
    leakage_markers: tuple[str, ...],
    protocol_hash: str,
    code_hash: str,
    config_hash: str,
    public_data_hash: str,
    gold_data_hash: str,
    evaluator_version: str,
    max_requests: int,
) -> str:
    audit_prompt(prompt, leakage_markers)
    prompt_hash = sha256_text(prompt)
    key = request_key(
        {
            "study_id": config.study["study_id"],
            "endpoint_id": config.provider["endpoint_id"],
            "item_id": item.item_id,
            "condition": condition,
            "prompt_sha256": prompt_hash,
            "protocol_sha256": protocol_hash,
        }
    )
    raw_path = config.path("raw_dir") / f"{key}.json"
    state, row = store.begin_request(
        {
            "request_key": key,
            "study_id": config.study["study_id"],
            "item_id": item.item_id,
            "domain": item.domain,
            "condition": condition,
            "endpoint_id": config.provider["endpoint_id"],
            "base_url": config.provider["base_url"],
            "requested_model": config.provider["requested_model"],
            "prompt_text": prompt,
            "prompt_sha256": prompt_hash,
            "protocol_sha256": protocol_hash,
            "code_sha256": code_hash,
            "raw_path": str(raw_path),
        }
    )
    if state == "completed":
        if row["parse_status"] != "ok" or not row["candidate"]:
            raise RuntimeError(f"Completed request {key} has no parseable candidate")
        candidate = str(row["candidate"])
        evaluations = gold.evaluate(item.item_id, item.domain, candidate)
        store.record_evaluations(
            key, evaluations, evaluator_version=evaluator_version
        )
        return candidate

    if store.completed_count() >= max_requests:
        store.fail_request(key, "budget:max_requests reached", 0.0)
        raise RuntimeError("Dry-run request ceiling reached")

    started = time.perf_counter()
    try:
        response = provider.complete(
            prompt=prompt, item_id=item.item_id, condition=condition
        )
    except Exception as exc:
        store.fail_request(
            key,
            f"provider:{type(exc).__name__}:{exc}",
            (time.perf_counter() - started) * 1000,
        )
        raise
    latency_ms = (time.perf_counter() - started) * 1000
    try:
        candidate = parse_candidate(response.raw_text)
        parse_status = "ok"
        parse_error = None
    except ParseError as exc:
        candidate = None
        parse_status = "error"
        parse_error = f"{type(exc).__name__}:{exc}"

    raw_record = {
        "request_key": key,
        "study_id": config.study["study_id"],
        "item_id": item.item_id,
        "domain": item.domain,
        "condition": condition,
        "endpoint_id": config.provider["endpoint_id"],
        "base_url": config.provider["base_url"],
        "requested_model": config.provider["requested_model"],
        "returned_model": response.returned_model,
        "provider_request_id": response.provider_request_id,
        "prompt_sha256": prompt_hash,
        "raw_response": response.raw_text,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "latency_ms": latency_ms,
        "parse_status": parse_status,
        "parse_error": parse_error,
        "protocol_sha256": protocol_hash,
        "config_sha256": config_hash,
        "public_data_sha256": public_data_hash,
        "gold_data_sha256": gold_data_hash,
        "code_sha256": code_hash,
    }
    atomic_write_json(raw_path, raw_record)
    raw_sha = sha256_file(raw_path)
    store.complete_request(
        key,
        returned_model=response.returned_model,
        raw_text=response.raw_text,
        raw_sha256=raw_sha,
        parse_status=parse_status,
        candidate=candidate,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        latency_ms=latency_ms,
        provider_request_id=response.provider_request_id,
        error=parse_error,
    )
    if candidate is None:
        raise RuntimeError(f"Unparseable response for {key}: {parse_error}")
    evaluations = gold.evaluate(item.item_id, item.domain, candidate)
    store.record_evaluations(
        key, evaluations, evaluator_version=evaluator_version
    )
    return candidate
