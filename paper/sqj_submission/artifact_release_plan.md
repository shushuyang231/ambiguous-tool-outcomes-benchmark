# Reproducibility artifact release plan

The journal is single-blind, so the manuscript is not anonymized. The artifact
is nevertheless **review-safe**: it must contain no API key, billing credential,
private gateway URL, machine-specific absolute path, or claim that an
aggregator-returned alias proves upstream weights.

## Include in the public artifact

- frozen protocol and amendments;
- public task templates and public prompts without hidden-world labels;
- deterministic simulator and scorer;
- frozen schedules and sample-selection rules;
- runner code with environment-variable credential loading;
- a curated public verification suite whose complete inputs are redistributed;
- aggregate result JSON/CSV files used in every table and figure;
- the required SJTU Zhiyuan No. 1 service-attribution statement;
- analysis and figure-generation scripts;
- dependency lock files and one-command offline validation;
- request/returned model identifiers, serving source, UTC time, latency, token
  counts, parser status, error class, code hash, and file hashes.

## Raw-response release decision

Raw model response bodies, final-state payloads, model-input audit text, and
provider request identifiers will not be redistributed. Publish cryptographic
hashes, sanitized outcome rows, aggregate evidence, schemas, and the complete
request-generation/evaluation code, and state the restriction plainly.

## Always exclude

- `.env` files and all secret environment values;
- API keys, account identifiers, invoices, and screenshots with credentials;
- private Prism or Token Rhythm operational details beyond the evidence labels
  needed to interpret the retained serving cell;
- cached Python environments and transient retry databases;
- gold fields from generation-facing inputs.

Internal authenticated-smoke, transport, and live-ledger tests that require
nonredistributed raw provider records are not part of the runnable public test
set. The public artifact instead supplies the tests whose complete inputs can
be released, plus hashes and aggregate evidence for the retained experiments.

## Unresolved release fields

- `[ARCHIVE_DOI]`

These are legitimate pre-submission placeholders. They are not experimental
gaps and must be filled before final upload or described as an availability
restriction.

The public repository is
`https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark`. The author
currently has no Zenodo account. See
`github_zenodo_release_plan_2026-08-11.md` for the controlled publication
sequence.
