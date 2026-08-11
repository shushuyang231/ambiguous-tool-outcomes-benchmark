# Phase 18 gate: execution-schedule prompt-hash scope correction

Run date: 2026-07-31  
Decision: **RETAIN OLD ARTIFACT; GENERATE V2 DERIVATIVE SCHEDULE**  
Formal model API calls: **0**

The first materialized schedule used the SHA-256 of each prompt file's bytes,
including its trailing newline. The request ledger correctly hashed the exact
stripped system-message text actually sent to a model. Consequently, equal
prompt content produced different hashes and the analysis gate could not prove
request-to-schedule identity.

The failed analysis dry run is retained at
`runs/pilot_analysis_dry_run/pilot_analysis_report.json`. The old schedule is
retained under `protocol/execution_schedules/` with hashes:

- pilot: `94f5cf13b3490d8b5b592b406bdcc1a6f4301bb4efd6ed1651684ef77f5738f6`;
- formal: `c71b70d733b2d9080e8f2d796e5126e3ad3818c707c5036cfe0d9990ec1971a6`.

The replacement under `protocol/execution_schedules_v2/` defines
`prompt_sha256` as the hash of the exact stripped UTF-8 system-message text and
records that scope in every row. Pair membership, ordering, models, conditions,
repetitions, and hidden-world pairing are unchanged. No model output existed,
so this is a provenance correction rather than outcome-responsive redesign.

