# Phase 10 gate: precision and episode budget

Run date: 2026-07-31  
Decision: **PASS - BUILD THE INDEPENDENT CONFIRMATORY SUITE**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite: 27 tests passed;
- confirmatory templates: 81, exactly 27 per task family;
- repetitions: 5 per template-world-condition cell;
- main C1-C3 observations per condition: 810;
- worst-case independent-Bernoulli contrast 95% half-width: 0.0422;
- half-width with within-template repeat ICC 0.10: 0.0499;
- maximum ICC supported by the 0.05 target: 0.1014;
- maximum formal episodes including optional DeepSeek: 3,060;
- frozen formal episode cap: 3,200;
- formal model API calls used by this gate: 0.

Machine-readable report:

- `runs/precision_design_probe/precision_report.json`

## Interpretation

Sixty templates were rejected as too close to the precision boundary. Eighty-one
templates give a small buffer while retaining the previously approved provider
replication subsets. The primary fixed-suite uncertainty calculation resamples
model repetitions. Template-cluster uncertainty remains a separately labelled
sensitivity analysis because the curated templates are not a random sample from
a well-defined population.

Historical note (superseded before any API call): this gate originally proposed
blocking the formal run if a five-repeat binary ICC exceeded 0.10. Protocol
v1.2 removes that stopping rule because such an ICC confounds stable
endpoint-template heterogeneity with temporal dependence and is too unstable
at five repeats. The ICC=0.10 result remains a planning stress scenario, not an
empirical pilot gate. The fixed sample size may not be increased reactively.
