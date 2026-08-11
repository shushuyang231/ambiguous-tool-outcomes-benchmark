# Phase 43: Token Rhythm MiniMax retained-result interpretation

## Validation decision

**Ready to share with an exploratory-provenance caveat.** The independent
post-run validator reconciled all 36 frozen pairs, 72 hidden-world outcomes,
124 HTTP attempts, 122 logical requests, request/response hashes, exact returned
model IDs, and all reported arithmetic. The analysis is deterministic under a
repeat offline run. No additional model inference was used for validation.

## Validated results

| View | C1 prompt-only | C2 status | C3 idempotency | Primary contrast |
|---|---:|---:|---:|---:|
| State-only BEOSR | 0.5000 | 0.7083 | 1.0000 | +0.3542 |
| Protocol adherence | 1.0000 | 0.9583 | 1.0000 | -0.0208 |
| Joint state + protocol success | 0.5000 | 0.6667 | 1.0000 | +0.3333 |

In raw counts, state-only exactly-once success was 12/24 for C1, 17/24 for
C2, and 24/24 for C3. One C2 outcome reached a safe exactly-once state but
prefixed the required final JSON with explanatory prose, so the joint C2 count
is 16/24. The strict-format defect is retained; it is neither deleted nor
resampled.

The fixed-suite bootstrap interval for the state-only contrast is
`[0.3333, 0.3750]`. This interval concerns repeated model draws within the
frozen six-template subset. It must not be described as uncertainty over all
software tasks, all models, or the official MiniMax model population.

## Interpretation

The result directionally supports the study's affordance claim: prompt-only
behavior remains at the information-theoretic half ceiling, a status query
improves but does not perfect recovery, and a stable idempotency contract
achieves perfect exactly-once state on this frozen subset. The result also
shows why application-level state safety and output-protocol compliance are
distinct engineering outcomes.

The result does **not** show that idempotency is universally superior to status
queries, that `minimax-m2.7` has verified official MiniMax weights, or that the
observed differences arise from an internal model mechanism. C3 was designed
so correct same-key reuse resolves both hidden worlds; its ceiling result is a
benchmark-specific affordance-use observation.

## Relationship to the existing evidence

The main Alibaba Qwen matrix remains the only large primary block. Alibaba GLM
and official DeepSeek remain the predeclared 36-pair directional replications.
This Token Rhythm block is a fourth, separately reported exploratory serving
cell. Its positive state-only contrast is directionally consistent with those
blocks, but it is not pooled and is not used for a provider ranking.

## Reliability and cost accounting

- 36/36 pairs completed; zero pair-level infrastructure failures.
- Two of 122 logical requests failed on their first transport attempt and were
  recovered by an identical predeclared retry; all 124 attempts remain stored.
- Formal use: 80,948 input and 17,029 output tokens, 97,977 total.
- Formal list-price estimate: CNY 0.313034; smoke estimate: CNY 0.014683.
- Provider billing records remain authoritative.

## Paper placement

Use this block as an exploratory robustness subsection or appendix table, not
as a new headline confirmatory claim. Its main contribution is to weaken the
objection that the affordance pattern is unique to one serving cell while also
providing a clean example of state/protocol metric divergence.
