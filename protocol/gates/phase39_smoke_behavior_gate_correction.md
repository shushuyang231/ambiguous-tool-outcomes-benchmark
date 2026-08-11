# Phase 39: pre-formal smoke behavior-gate correction

The v8 Alibaba GLM authenticated smoke completed one paired episode with six
HTTP 200 responses, exact returned model ID `glm-5.2`, valid single-tool
follow-ups, and exactly-once state success in both hidden worlds. One terminal
answer nevertheless placed a natural-language sentence before the required
JSON object. The frozen strict parser correctly recorded
`ProviderAdapterError:Final response is not strict JSON`.

The original smoke implementation incorrectly included absence of every model
behavior failure in `all(checks.values())`. That converted a measurable model
failure into a provider-level NO-GO even though the provider interface was
fully usable. Selecting or rejecting providers on this non-confirmatory
behavior would be outcome-dependent acquisition and would bias the formal
replication.

This amendment is frozen after that non-confirmatory smoke and before any GLM
or DeepSeek formal call. It changes only the provider-compatibility gate:
access, exact returned identity, the frozen non-thinking wire contract,
multi-turn tool follow-up, paired completion, infrastructure availability, and
secret non-persistence remain blocking. Model behavior—including strict final
JSON failures and complete-response protocol failures—is retained as a
nonblocking smoke observation and remains fully scored in formal inference.

The parser is not relaxed. No prefix is stripped. The failed response is not
retried, replaced, or deleted. The formal schedule, prompts, provider set,
models, retry policy, estimands, missingness assignment, and analysis are
unchanged. The original v8 commitment and smoke report remain historical
records. A separate gate-review artifact records why formal acquisition is
permitted despite the original smoke label.

DeepSeek is governed by the same corrected gate before its smoke is observed.
This prevents the correction from being provider-specific while preserving the
separate evidence roles frozen in v8.
