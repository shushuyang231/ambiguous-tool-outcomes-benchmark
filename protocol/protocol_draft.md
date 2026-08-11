# REJECTED protocol: Validator Coverage and LLM Self-Repair

Decision: **NO-GO on 2026-07-30**

This file is retained only as an audit trail. The planned `0/1/3 visible worlds`
study is not sufficiently novel for a TMLR-targeted main contribution after
reviewing 2025–2026 work on test-driven repair, hidden-test overfitting,
feedback exposure and test effectiveness. It must not be frozen or executed
with real model APIs.

Status: **REJECTED — NOT FROZEN — REAL API FORBIDDEN**

## Research questions

1. How does visible validator coverage affect hidden semantic correctness after one LLM revision?
2. How often does revision repair an initially wrong answer, and how often does it damage an initially correct answer?
3. Does the coverage effect have the same direction in text-to-SQL and spreadsheet-formula tasks?
4. Can a deterministic split-validator gate improve the risk/cost trade-off without another model call?

## Confirmatory estimand

The primary estimand is the paired difference in item-level hidden semantic correctness between `c3_three_visible` and `c2_one_visible`, computed within endpoint and then pooled with endpoint and domain explicitly represented.

An item is hidden-semantically-correct only if its candidate passes every predeclared hidden world. Visible outcomes never substitute for this metric.

## Conditions

- `c0_initial`: one initial generation.
- `c1_blind`: one revision from the same initial answer with no executor feedback.
- `c2_one_visible`: one revision from the same initial answer with feedback from the first predeclared visible world.
- `c3_three_visible`: one revision from the same initial answer with feedback from the first three predeclared visible worlds.

The three revision conditions share the exact same `c0_initial` response. There is no iterative repair beyond one revision.

## Intended confirmatory sample

- SQL: 120 predeclared items.
- Spreadsheet formulas: 120 predeclared items.
- Endpoints: official DeepSeek, official Kimi, and one explicitly opaque Prism endpoint.
- Main calls: 240 items × 3 endpoints × 4 calls = 2,880.
- Reliability repeats: at most 15% of a predeclared subset.
- Expected ceiling including repeats/retries: 3,300 completed calls.

The exact datasets and supported subsets will be frozen only after evaluator-fidelity checks. Public benchmark test answers that are not legitimately available will not be used.

## Outcomes

Primary:

- Hidden semantic correctness.

Secondary:

- Visible semantic correctness.
- Visible-minus-hidden optimism gap.
- Repair gain: initial incorrect, revised correct.
- Repair harm: initial correct, revised incorrect.
- Parsing failure, refusal, timeout and provider error rates.
- Input/output tokens, latency and estimated cost.
- Risk/coverage curve of a predeclared deterministic gate.

## Statistical plan

- All condition comparisons are paired by item and endpoint.
- Report absolute percentage-point differences and paired bootstrap 95% confidence intervals.
- Use McNemar tests for predeclared pairwise binary comparisons.
- Use a multilevel logistic model as a secondary analysis, with condition, domain and endpoint represented explicitly.
- Statistical significance is not treated as practical usefulness.
- No new primary metric, endpoint or dataset will be added after seeing confirmatory results.

## Safety and leakage

- Generation reads only `data/public`.
- Evaluation alone reads `data/gold`.
- Hidden worlds and gold answers never appear in prompts or feedback.
- SQL is restricted to a single read-only query and executed in a fresh in-memory database.
- Spreadsheet formulas use a supported-function allowlist.
- API keys are environment variables and are never written to code, logs, screenshots or manuscripts.
- Prism aliases are reported as opaque gateway endpoints, never as verified official models.

## Stopping and budget

- Fixed sample size; no optional stopping.
- One revision per condition.
- Kimi hard cap: CNY 30.
- DeepSeek hard cap: CNY 20.
- At 80% of either cap, no new optional/reliability requests are scheduled.
- Ambiguous requests that may have been billed are quarantined and never automatically resent.
- Every completed, failed, invalid and contradictory result is retained.

## Go / No-Go gates before the confirmatory run

Go requires:

- Formula evaluator agreement with supported gold formulas of at least 95%.
- SQL and formula hidden-world evaluation is deterministic.
- The full fake-provider pipeline, interruption recovery and leakage audit pass.
- No near-duplicate prior work is found for the coverage-factorial, self-repair, cross-domain design.
- A frozen pilot rule finds enough visible/hidden disagreement to study.

No-Go or pivot if:

- Evaluator fidelity fails.
- Visible/hidden disagreement in the frozen pilot is below 5%.
- A near-duplicate paper is found.
- Effects occur only on the opaque gateway endpoint.
- Leakage separation cannot be mechanically enforced.

## Frozen-pilot rule

After this protocol is reviewed and frozen, run 20 SQL and 20 formula items on the two official endpoints. Proceed to the confirmatory study only if:

- at least 8% of initial candidates disagree between visible and hidden correctness;
- at least 20% of initial candidates are changed by one or more revision conditions;
- no safety, leakage or provenance gate fails.

These thresholds must be frozen before the pilot; they may not be changed in response to pilot results.
