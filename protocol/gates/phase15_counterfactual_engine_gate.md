# Phase 15 gate: shared-response counterfactual execution

Run date: 2026-07-31  
Decision: **PASS - PROTOCOL FREEZE AUDIT**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite after correction: 46 tests passed;
- paired executions/outcomes: 2,025/4,050;
- scripted local model decisions: 7,155;
- C0/C1 BEOSR: 0.5/0.5;
- C2/C3/C4 BEOSR: 1.0/1.0/1.0;
- all C3 visible traces are identical across hidden worlds;
- protocol errors, network calls, and formal model calls: zero.

The first model response is reused across the two hidden worlds, and later
responses remain shared until a visible tool result causes histories to
diverge. This is a design requirement: otherwise independent model randomness
could correlate the recovery choice with a hidden state the model never saw.

Machine-readable report:
`runs/counterfactual_engine_probe/counterfactual_report.json`.

## Retained failed run

An intermediate run produced 3,510 protocol errors because the scripted local
control emitted the superseded final JSON shape without the required `summary`
field. The strict real-model parser and frozen prompt were not weakened. Only
the local scripted control was updated to obey the already-selected schema,
after which all 46 tests and 4,050 outcomes passed.

