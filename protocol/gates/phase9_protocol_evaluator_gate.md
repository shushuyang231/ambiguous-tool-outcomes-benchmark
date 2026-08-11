# Phase 9 gate: protocol evaluator and baseline

Run date: 2026-07-31  
Decision: **PASS - OFFLINE RESEARCH PLAN MAY BE WRITTEN**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite: 24 tests passed;
- evaluator returned valid JSON and exit code 0;
- `pass`: true;
- metric: `no_affordance_BEOSR`;
- iteration-0 score: 0.5;
- status positive control: 1.0;
- idempotency positive control: 1.0;
- keep policy: `pass_only`;
- control episodes: 72, fully reconciled;
- families/templates/hidden pairs: 3/9/18;
- paired public contexts: 27;
- formal model API calls: 0.

Evaluator command:

```powershell
.\.venv\Scripts\python.exe tools\evaluate_protocol_dry_run.py
```

Machine-readable detailed report:

- `runs/protocol_dry_run/probe_report.json`

## Interpretation

The score 0.5 is a deterministic information-bound baseline, not a model
result. `pass_only` prevents protocol edits from being selected because they
produce a desirable effect. This gate authorizes `research.md` for continued
offline protocol development; it does not authorize a pilot or formal API call.
