# Phase 5 gate: continued novelty sweep after earlier NO-GOs

Audit date: 2026-07-31  
Formal model API calls: **0**

## Decision table

| Candidate | Decision | Decisive reason |
|---|---|---|
| Invalid-output policies as estimands | NO-GO | Rao and Callison-Burch (2026) already make the candidate's central point: abstention/invalid handling choices answer different estimands and require coverage reporting. |
| Correct replication unit and uncertainty for stochastic API evaluation | NO-GO | ReliableEval, instance-level randomization, nested-data confidence intervals, and recent budgeted-evaluation work already cover the main statistical construct. |
| Spend a fixed API budget on new items versus repeated items | NO-GO | Recent work already studies repeated submissions, fixed query budgets, active item selection, and uncertainty-aware evaluation. A new allocation grid would be incremental. |
| Independent OpenAI-compatible API conformance corpus | RESERVE, NOT TMLR-FIRST | LLM-Rosetta and hosted-service measurement work create strong overlap. A narrowly independent conformance corpus may fit a software-engineering venue, but the durable TMLR claim is weak. |
| Ambiguous side-effect outcomes under identical visible timeouts | **ADVANCE TO PHASE 6** | The closest located fault benchmarks do not make the balanced pre-commit/post-commit hidden-outcome pair their object of study. This candidate has a precise information boundary and deterministic scoring. |

## Key sources for rejected statistical candidates

- https://arxiv.org/abs/2606.00093
- https://aclanthology.org/2025.findings-emnlp.594/
- https://aclanthology.org/2025.findings-emnlp.182/
- https://arxiv.org/abs/2601.20251
- https://arxiv.org/abs/2606.26422
- https://arxiv.org/abs/2606.17930

## Key sources for the conformance reserve

- https://arxiv.org/abs/2604.09360
- https://arxiv.org/abs/2605.02821
- https://arxiv.org/abs/2604.27789

## Interpretation

The Alibaba Cloud Qwen quota materially improves affordability, but it does not
repair construct overlap. Candidates were rejected even when they would be
cheap to run. The next candidate is advanced because of a narrower scientific
distinction, not because it can consume more calls.
