# Phase 41: Token Rhythm authenticated model discovery

Status: **frozen before the account-specific model directory is queried**.

This phase permits one authenticated `GET https://tokenrhythm.studio/v1/models`
request and zero model-inference requests. The API key is read only from the
process environment, is never printed, hashed, or persisted, and is cleared by
the PowerShell wrapper when it was entered interactively. The raw directory body
is not written to disk; only an allow-listed inventory is retained.

Token Rhythm is a third-party aggregation gateway. Any later result must be
described as an aggregator-served endpoint record. A returned model ID does not
prove official upstream weights or make the gateway an independent model-provider
replication.

## Outcome-blind selection rule

Only one model may proceed to a separately frozen compatibility smoke. Existing
Qwen, GLM, and DeepSeek families are excluded because they add little family
diversity to the completed experiment. Among publicly online text candidates, use
the first account-listed ID in this fixed order:

1. `minimax-m2.7`
2. `mimo-v2.5-pro`
3. `kimi-k2.6`
4. `kimi-k2.7-code`
5. `kimi-k2.5`

Advancing to the next ID is allowed only after a pre-frozen technical smoke shows
that the earlier endpoint cannot execute the required tool protocol. Benchmark
performance can never trigger model substitution. This discovery does not
authorize smoke or formal inference.

Documentation snapshot (accessed 2026-08-09):

- https://tokenrhythm.studio/docs/overview
- https://tokenrhythm.studio/docs/api-integration
- https://tokenrhythm.studio/models
