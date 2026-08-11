# Phase 8 gate: task-family diversity and paired-context leakage

Run date: 2026-07-31  
Decision: **PASS - GO TO PROTOCOL DRAFTING**  
Formal model API calls: **0**  
Network used by probe: **no**  
Protocol frozen: **no**

## Implemented task structures

1. create-once entity collection;
2. ordered one-step state transition;
3. reserve capacity, recover a handle, then link it downstream.

These families have different state topologies and failure invariants. The
third family checks capacity, all reservations, all links, and orphan absence,
so a successful last call cannot hide an earlier duplicate side effect.

## Gate results

- complete unit suite: 23 tests passed;
- public templates: 9, three per family;
- hidden gold pairs: 18, two worlds per template;
- paired public contexts checked: 27 (9 templates x 3 affordances);
- paired pre-recovery transcript identity: PASS;
- public/gold path separation: PASS;
- generation-context builder has no hidden-world parameter: PASS;
- minimum pairwise structural Hamming distance: 4; required at least 3;
- best no-affordance success: 0.5 in every family;
- status-reconciliation positive control: 1.0 in every family;
- same-key idempotency positive control: 1.0 in every family;
- distinct unsafe outcomes observed: duplicate entity, state overshoot, and
  overconsumption with orphan state.

Independent user reproduction on the same Windows workspace passed all 23
tests in `1.045s` and returned the same gate values: 3 families, 9 templates,
18 hidden pairs, 27 paired contexts, minimum structural distance 4, and zero
formal model API calls.

Machine-readable report:

- `runs/ambiguous_task_family_probe/probe_report.json`

## Source hashes

| File | SHA-256 |
|---|---|
| `tools/ambiguous_task_family_probe.py` | `5c2483ddfedde0e3d3190838c357f4d71fb33a60593500a77a42baf6e063bf38` |
| `tests/test_ambiguous_task_family_probe.py` | `e69c1c43c7f703efe791746b0644445ce80536182e6122e1b6b5eb16ff9535bf` |
| `scripts/06_design_ambiguous_task_families.ps1` | `75e837fff4983706dd4c22039ad35d66e576b2c889591597135dfdef2f21cbc1` |
| `data/public/ambiguous_outcomes/templates.jsonl` | `1f301b64f8082117a0bc36d6b3ccbefab5536fedf4b6846e83d02d88476326cc` |
| `data/gold/ambiguous_outcomes/hidden_pairs.jsonl` | `0fd524e37f54ce6bc01109e1592318ac5dd5fcb34705e3f6c54422f1ba6c3b81` |

## Strict interpretation

This PASS establishes that three non-identical state structures can implement
the paired hidden-outcome construct without visible-world leakage and with
objective full-state scoring. It does not establish that nine author-written
templates are a publication-sized benchmark or that real models exhibit useful
variation.

Structural Hamming distance is an anti-reskin audit heuristic, not a scientific
diversity metric. The protocol must still justify ecological coverage and
pre-register how additional templates will be generated and filtered.

## Authorization boundary

This gate authorizes drafting—but not freezing—the research questions,
conditions, metrics, statistics, sample-size rule, and pilot stopping rule. It
does not authorize Qwen, Kimi, DeepSeek, Prism, or other formal model calls.
