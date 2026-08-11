# Phase 37: official Kimi and DeepSeek replication execution plan

The Qwen main block and its confirmatory analysis are closed. This phase does
not change any Qwen row, benchmark template, prompt, condition, sample count,
metric, or primary claim. It executes only the 36 Kimi and 36 DeepSeek rows that
were already selected in the frozen v1.4 formal schedule.

Both endpoints remain separate directional replications. They are never pooled,
ranked, or treated as a random sample of models. A negative, null, incomplete,
or provider-specific result is retained. Prism aliases remain unauthorized and
cannot substitute for either official endpoint.

Before model inference, an authenticated `GET /models` response must contain the
exact frozen model ID. The non-confirmatory smoke must then return the exact same
ID on every response and complete a multi-turn tool interaction in non-thinking
mode. Keys are entered interactively, held only in the process environment, and
never written to the database, report, raw payload, command line, or screenshot.

The provider-specific pilot is waived before either provider's outcome is seen.
The reason is scope and cost, not a favorable Qwen effect: the complete runner
has already passed 756 Qwen pairs, the provider-specific compatibility question
is covered by authenticated metadata plus a multi-turn smoke, and each official
formal subset contains only 36 pairs. The frozen schedule and all failure rows
remain unchanged.

Inference transport can be attempted at most three times with the identical
request body and fixed backoff. Every attempt is retained. Three requests with
no usable response produce an infrastructure-failure pair and acquisition moves
to the next frozen row; five consecutive exhausted pairs stop the provider.
Authentication, exact-model, or non-retryable HTTP failures stop the provider.

A complete HTTP success is never resampled because its assistant output is
unfavorable. If its envelope has an exact requested model, request ID, usage,
one message, and an assistant-protocol defect, it is scored fail-closed with
zero emitted tool actions. The raw response and derived token counts remain
visible. Invalid envelopes, identity mismatches, and missing accounting are
provider failures, not silently converted to model errors.

Analysis uses all 36 scheduled pairs per accessible provider. Infrastructure
failures receive zero in the intent-to-evaluate result; complete-response
analysis is sensitivity only. The C2/C3-versus-C1 contrast, 10,000-draw paired
bootstrap, failure taxonomy, repeat agreement, run-order sensitivity, protocol
errors, transport reliability, usage, and a conservative list-price estimate
are reported separately for each endpoint. No positive effect is required to
retain or publish either replication.
