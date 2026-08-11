# Claim contract for draft v0.1

## Working title

**Beyond Verify-Before-Retry: A Counterfactual Benchmark of LLM Agent Recovery
from Ambiguous Tool Outcomes**

## One-sentence thesis

When a side-effecting tool call times out, prompt advice cannot resolve two
observationally identical commit states, while explicit recovery affordances
can make safe recovery possible; whether an LLM agent actually uses those
affordances remains an empirical software-quality question.

## Claim hierarchy

### Primary claim

In the frozen Qwen serving cell, the mean of the status and idempotency
conditions improved intent-to-evaluate state-only BEOSR over prompt-only by
0.4053 on the fixed benchmark (fixed-repeat bootstrap interval 0.3992--0.4115).

### Structural claim

The prompt-only condition sits at the exact 0.5 information ceiling, while the
status condition is imperfect and strongly topology-dependent and the stable
idempotency condition reaches 1.0 on the frozen benchmark.

### Robustness claim

The state-only contrast is positive in two predeclared 36-pair replication
cells, one separately frozen aggregator-served exploratory cell, and two
post-main institutional secondary cells. Cells are reported separately and are
not pooled or ranked. The two institutional cells do not retroactively extend
the predeclared H4 evidence set.

### Engineering claim

State correctness does not imply protocol correctness. This distinction is
minor in the main Qwen cell but material in several bounded cells. It is most
extreme in the SJTU MiniMax-labeled cell, where the state-only contrast is
positive but the joint state-and-protocol contrast is negative.

## Claims requiring careful language

- Say **"fixed-suite bootstrap interval"**, not population confidence interval.
- Say **"endpoint-returned identifier"**, not verified model weights.
- Say **"directionally consistent serving cells"**, not cross-model
  generalization.
- Say **"achieved 1.0 on this benchmark"**, not guarantees exactly once in
  production.
- Say **"synthetic, source-grounded workflows"**, not production incidents.
- Say **"behavioral evidence"**, not internal reasoning mechanism.
- Say **"institution-operated self-deployed serving cell"**, not a verified
  upstream model deployment or an Ascend hardware effect.

## Forbidden headline claims

- "first work on non-atomic LLM tool failures"
- "first verify-before-retry method"
- "idempotency solves agent reliability"
- "status is worse than idempotency across models"
- "Qwen/GLM/DeepSeek/MiniMax is the most reliable model"
- "statistically proves universal generalization"

## Evidence roles

| Serving cell | Role | Pairs | Identity boundary |
|---|---|---:|---|
| Alibaba Cloud `qwen-plus` | Main confirmatory matrix | 756 | Recorded endpoint-returned alias; no weight-level claim |
| Alibaba Cloud `glm-5.2` | Same-platform cross-model directional replication | 36 | Exact returned ID on Alibaba serving |
| DeepSeek official `deepseek-v4-pro` | Independent-source directional replication | 36 | Official endpoint and exact returned ID |
| Token Rhythm `minimax-m2.7` | Aggregator-served exploratory replication | 36 | Account-listed and exact returned ID; upstream weights unverified |
| SJTU Zhiyuan No. 1 `minimax-m2.7` | Post-main institutional secondary replication | 36 | Institution-operated self-deployed service and exact returned ID; upstream weights and hardware effect unverified |
| SJTU Zhiyuan No. 1 `qwen3.6-27b` | Post-main institutional secondary replication | 36 | Institution-operated self-deployed service and exact returned ID; upstream weights and hardware effect unverified |

## Draft status

Draft v0.1 is an evidence-first manuscript, not submission-ready. Author
metadata, artifact DOI, final venue style, final figure exports, and a
submission-date venue/novelty check remain open.
