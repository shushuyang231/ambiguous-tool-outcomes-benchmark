#!/usr/bin/env python3
"""Audit the SQJ v1.4 construct-grounding boundary without network access."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
CATALOG = Path("data/public/ambiguous_outcomes_se_v1_4/catalog.jsonl")
PROVENANCE = Path("data/public/ambiguous_outcomes_se_v1_4/provenance.jsonl")
AUDIT = Path("paper/external_validity_audit_v0_1.json")
OUTPUT = Path("runs/sqj_v14/external_validity_audit/report.json")

EXPECTED_MECHANISMS = {
    "side_effecting_create_and_readback",
    "ordered_status_observation",
    "reserve_then_link",
    "stable_idempotency_key",
    "client_token_idempotency",
}
ALLOWED_EXEMPLAR_HOSTS = {
    "docs.github.com",
    "kubernetes.io",
    "docs.stripe.com",
    "docs.aws.amazon.com",
}


def _json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"{path}:{line_number} must contain an object")
        rows.append(value)
    return rows


def audit(root: Path = ROOT, output_path: Path | None = None) -> dict[str, Any]:
    catalog = _jsonl(root / CATALOG)
    provenance = _jsonl(root / PROVENANCE)
    declaration = _json(root / AUDIT)
    boundary = declaration["benchmark_boundary"]
    exemplars = declaration["mechanism_exemplars"]

    catalog_ids = [str(row.get("context_id", "")) for row in catalog]
    provenance_ids = [str(row.get("context_id", "")) for row in provenance]
    mechanism_ids = [str(row.get("mechanism_id", "")) for row in exemplars]
    source_groups = Counter(str(row.get("source_group", "")) for row in provenance)
    exemplar_hosts = [urlparse(str(row.get("source_url", ""))).hostname for row in exemplars]
    provenance_urls = [str(row.get("source_url", "")) for row in provenance]
    interpretation = " ".join(str(item) for item in declaration["interpretation_rules"]).lower()

    checks = {
        "schema_version_exact": declaration.get("schema_version") == 1,
        "contexts_exactly_27": len(catalog) == len(provenance) == 27,
        "context_ids_unique": len(set(catalog_ids)) == len(catalog_ids)
        and len(set(provenance_ids)) == len(provenance_ids),
        "context_ids_match": set(catalog_ids) == set(provenance_ids),
        "generated_templates_exactly_81": len(catalog) * 3 == 81
        and boundary.get("generated_templates") == 81,
        "all_context_sources_https": all(url.startswith("https://") for url in provenance_urls),
        "mechanism_set_exact": set(mechanism_ids) == EXPECTED_MECHANISMS
        and len(mechanism_ids) == len(EXPECTED_MECHANISMS),
        "mechanism_sources_official_allowlist": set(exemplar_hosts) <= ALLOWED_EXEMPLAR_HOSTS,
        "endpoint_replay_not_claimed": boundary.get("endpoint_replay_claimed") is False,
        "production_representativeness_not_claimed": boundary.get(
            "production_representativeness_claimed"
        )
        is False,
        "affordances_not_attributed_to_every_context": boundary.get(
            "every_context_supports_every_affordance_claimed"
        )
        is False,
        "experimental_contract_boundary_explicit": "experimental interface contracts"
        in interpretation,
        "no_provider_or_hardware_inference": "rank providers" in interpretation
        and "hardware" in interpretation,
    }
    report = {
        "candidate_decision": (
            "PASS WITH EXPLICIT SYNTHETIC-REALISM BOUNDARY"
            if all(checks.values())
            else "NO-GO EXTERNAL-VALIDITY AUDIT"
        ),
        "model_api_calls": 0,
        "network_requests": 0,
        "contexts": len(catalog),
        "source_groups": dict(sorted(source_groups.items())),
        "state_topologies": 3,
        "generated_templates": len(catalog) * 3,
        "mechanism_exemplars": len(exemplars),
        "checks": checks,
    }
    target = root / (output_path or OUTPUT)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["report"] = str(target.resolve())
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    report = audit(output_path=args.output)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["candidate_decision"].startswith("PASS") else 3


if __name__ == "__main__":
    raise SystemExit(main())
