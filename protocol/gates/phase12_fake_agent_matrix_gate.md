# Phase 12 gate: full fake-agent C0-C4 matrix

Run date: 2026-07-31  
Decision: **PASS - AUDIT OFFICIAL PROVIDER ACCESS**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite after correction: 32 tests passed;
- intended/completed local episodes: 4,050/4,050;
- paired hidden-world groups checked: 2,025;
- C0/C1 BEOSR: 0.5/0.5;
- C2/C3/C4 BEOSR: 1.0/1.0/1.0;
- interruption after 37 episodes resumed to completion without duplicates;
- a third run reused all 4,050 records and made zero new fake-provider calls;
- formal model API calls: 0.

Machine-readable report: `runs/fake_agent_matrix/matrix_report.json`.

## Retained failed run

The first implementation failed the control-rate gate: C1 BEOSR was 1/3, not
1/2. The cause was a fake-policy mapping of `STOP`. Stopping can succeed in the
executed world for create-once and ordered-transition tasks, but it cannot
complete the required downstream link in reserve-then-link. The correction
changed only the fake C1 policy to blind `RETRY`; no data, scorer, threshold, or
expected rate changed. The failed diagnostic remains at
`runs/fake_agent_matrix_debug/matrix_report.json`.

This validates task execution, state scoring, provenance fields, content-addressed
storage, and checkpoint reuse. It does not predict how any LLM will behave.
