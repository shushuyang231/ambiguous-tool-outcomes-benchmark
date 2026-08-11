# Phase 7 gate: ambiguous-outcome offline feasibility

Run date: 2026-07-31  
Decision: **PASS - GO TO OFFLINE BENCHMARK DESIGN**  
Formal model API calls: **0**  
Network used by probe: **no**  
Protocol frozen: **no**

## Executed checks

Command:

```powershell
.\scripts\05_probe_ambiguous_outcomes.ps1
```

Observed result:

- all 17 unit tests passed;
- the initial visible timeout hash was identical in both hidden worlds;
- best balanced retry/stop success without an affordance was `0.5`;
- reconciliation followed by conditional retry achieved `1.0`;
- retry with the same stable idempotency key achieved `1.0`;
- the scorer separately produced omission, exactly-once, and duplicate states.

Independent user reproduction on the same Windows workspace also passed all
17 tests in `0.931s` and returned the same `0.5`, `1.0`, and `1.0` controls.
This second execution made no model API calls.

Machine-readable report:

- `runs/ambiguous_outcome_probe/probe_report.json`
- initial visible-timeout SHA-256:
  `d71edc03cf86fb948a89e5c3acd12b4387287d1955e24215aa4a718b514cd644`

## Code provenance

The repository has no Git `HEAD` commit yet, so this gate records file hashes
instead of inventing a code version.

| File | SHA-256 |
|---|---|
| `tools/ambiguous_outcome_probe.py` | `f02a59a5baa6570d74e9c15a4902bfbadbec5615b1b481fb44f4abf737f23fcb` |
| `tests/test_ambiguous_outcome_probe.py` | `6a19ded9c299a597b49818b1dc42fe9437c4795170da28d12be5dd038b137eb1` |
| `scripts/05_probe_ambiguous_outcomes.ps1` | `93e492d026fcc5e2415014d79b1eb5147d6b7f2816ded3fb6a81e12f58cd63f6` |

## What this result establishes

The core paired intervention and objective outcome taxonomy are implementable.
It is possible to separate an information-limited condition from two
affordance-sufficient positive controls without any model or human judge.

## What this result does not establish

- real LLM behavior;
- benchmark task diversity;
- absence of subtle prompt leakage in future task templates;
- generalization to production APIs;
- TMLR acceptance;
- that idempotency or reconciliation is a new mechanism.

## Next mandatory gate

Build at least three structurally distinct, non-financial workflow families.
Each family must pass a paired-transcript identity audit before any official
model endpoint is called. Cosmetic noun replacement of the same state machine
does not count as diversity.
