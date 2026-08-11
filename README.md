# Ambiguous side-effect outcomes in tool-using LLM agents

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21888869.svg)](https://doi.org/10.5281/zenodo.21888869)

This repository contains an offline-first, auditable empirical study of how
tool-using language-model agents recover after an ambiguous timeout. The same
visible timeout is generated from two hidden worlds: the side effect did not
execute, or it executed and only the response was lost.

## Scientific status

- Protocol: `ambiguous-se-outcomes-v1.4`.
- Main evidence: 756 paired tasks in an Alibaba Cloud `qwen-plus` serving cell.
- Secondary evidence: five separately reported serving cells; cells are not
  pooled or ranked.
- Primary result: status reconciliation and stable-key idempotency improve exact
  final-state recovery over prompt advice alone on the frozen suite.
- Important qualification: final-state safety and strict output-protocol
  adherence can diverge sharply.
- Target venue: Software Quality Journal, Original Paper, traditional
  subscription route.

The benchmark is synthetic and source-grounded. It does not estimate production
incident frequency, verify upstream model weights, rank providers, or support a
hardware-effect claim.

## Reproduce the offline paper audit

Windows PowerShell from the repository root:

```powershell
.\scripts\79_audit_sqj_novelty_realism_offline.ps1
```

This command reads no API key, sends no network request, and makes no model API
call. It checks the external-validity boundary, rebuilds evidence tables and
figures, and validates the manuscript package.

Build the private artifact release candidate separately:

```powershell
.\scripts\81_prepare_sqj_artifact_release_candidate.ps1
```

This second command exports 1,872 outcome-level rows without raw model text or
provider request IDs, then builds a deterministic allow-listed ZIP. It does not
publish the ZIP.

Verify the exact public artifact scope with:

```powershell
.\scripts\82_verify_public_artifact.ps1
```

This curated offline suite tests the counterfactual engine, ceiling and
positive controls, leakage protection, safe evaluators, sanitized evidence,
cross-source synthesis, and external-validity boundary. Historical live-run
tests that are cryptographically bound to nonredistributed raw provider ledgers
are intentionally not shipped as runnable public tests. The omission prevents
false test failures without publishing raw replies or provider request IDs; it
does not alter the frozen schedules, scores, or released aggregate evidence.

## Key files

- `paper/sqj_submission/package/manuscript.tex`: journal manuscript.
- `paper/draft_v0_1.md`: readable working draft.
- `paper/novelty_reaudit_2026-08-11.md`: submission-stage novelty boundary.
- `paper/realism_audit_2026-08-11.md`: construct-grounding audit.
- `protocol/frozen_manifest_sqj_v1_4.json`: frozen main protocol.
- `runs/sqj_v14/paper_tables/`: machine-generated serving-cell evidence.
- `paper/sqj_submission/artifact_data/sanitized_outcomes.csv`: outcome-level
  reproducibility data with raw text and request identifiers removed.
- `tests/`: leakage, schedule, scorer, resume, provenance, and paper checks.

## Data and credential boundaries

- Generation-facing inputs live under `data/public/`.
- Hidden outcomes and gold rules live under `data/gold/` and are not loaded into
  prompts.
- API credentials must be supplied only through hidden interactive input or
  process environment variables. Never commit `.env` files, credentials, or
  billing/account screenshots.
- Raw response redistribution remains subject to provider terms review. The
  frozen release policy excludes raw responses and includes
  outcome-level scores, trajectory counters, hashes, aggregate results, exact
  request-generation code, and the stated restriction.

## License

- Original software: MIT (`LICENSE`).
- Original data, documentation, tables, and figures: CC BY 4.0
  (`LICENSE-DATA.md`).
- Bundled Springer Nature template files retain their embedded third-party
  notices and are excluded from those grants.

## Submission blockers

The scientific package is locally validated, and author/affiliation, funding,
and competing-interest metadata are filled. The public reproducibility
repository is available at
https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark, and release
v0.1.0 is archived at https://doi.org/10.5281/zenodo.21888869. Journal upload
remains blocked until the author completes independent final review and
visually checks the compiled PDF in Overleaf.
