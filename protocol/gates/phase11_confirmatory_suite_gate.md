# Phase 11 gate: independent confirmatory suite

Run date: 2026-07-31  
Decision: **PASS - RUN THE FULL FAKE-AGENT MATRIX**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite: 30 tests passed;
- source contexts: 27;
- generated templates: 81, exactly 27 per task family;
- hidden pairs: 162;
- paired initial contexts checked: 243;
- deterministic control episodes: 648;
- minimum structural distance among task families: 4 of 6 dimensions;
- no-affordance ceiling: 0.5 in every family;
- status and stable-idempotency positive controls: 1.0 in every family;
- development and confirmatory template IDs are disjoint;
- formal model API calls: 0.

Machine-readable report:

- `runs/confirmatory_suite_probe/probe_report.json`

## Interpretation and limitation

The suite has enough balanced cells for the precision design and preserves the
identical-observation causal contrast. It is a controlled synthetic benchmark,
not a sample of production incidents. Results can establish behavior under the
frozen construct and compare recovery affordances; they cannot estimate real
failure prevalence or expose a model-internal mechanism.
