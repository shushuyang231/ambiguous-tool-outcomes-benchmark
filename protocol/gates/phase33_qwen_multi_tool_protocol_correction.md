# Phase 33: Qwen multi-tool response classification correction

## Confirmed stop cause

The transport-retry runner completed 395 new pairs. Forty logical requests
whose first physical delivery failed were recovered; no pair exhausted its
bounded transport attempts. The stop at formal endpoint order 422 was caused
by an HTTP 200 `qwen-plus` response containing two individually well-formed
tool calls in one assistant turn.

The single-action parser rejected that response, which is appropriate for an
executor where status reconciliation and a state-changing action cannot be
executed as an unordered parallel bundle. The runtime then incorrectly raised
`ProviderBlockStop`. That second step contradicts the frozen research plan:
invalid tool calls and parse failures are model observations that remain in
the primary accounting table.

## Frozen boundary

The full retry-run prefix is frozen before correction: 396 pair rows and 1,281
attempt rows. It contains 395 completed pairs, one misclassified provider-block
pair, 1,240 completed HTTP responses, and 41 retained ambiguous delivery
attempts. Row-ID-bounded canonical hashes make prior rows immutable while
allowing later rows to be appended under the same retry run ID.

The exceptional pair, request body, raw response, request ID, returned model,
token usage, and two-call count are bound in the policy. Its complete response
is never requested again.

## Corrected deterministic rule

For a successful response with more than one individually well-formed tool
call:

1. retain the complete response and token usage;
2. do not retry the stochastic model inference;
3. execute zero calls from the dependency-unsafe bundle;
4. end the affected counterfactual states with
   `multiple_tool_calls:...:fail_closed_no_tool_executed`;
5. derive BEOSR from the simulator state exactly as for any other model
   protocol violation; and
6. report the violation rate separately.

All other malformed responses, model identity mismatches, non-retryable HTTP
errors, and provider errors still stop for review. Transport retry remains the
three-attempt policy frozen in Phase 32.

## Why the historic response is not retried

A complete model response was observed. Repeating only this pair would sample
again conditional on seeing an undesirable output and could inflate model
performance. The correction therefore changes classification, not the sampled
behavior. The 26 original carried pairs and 395 valid retry-run pairs remain
unchanged; the historic violation becomes the 422nd scored pair and 334 frozen
schedule rows remain.

## Request compatibility

No request parameter is changed mid-run. Alibaba Cloud's current Chat
Completions reference states that `parallel_tool_calls` defaults to `false`,
yet the retained response contains two calls. The paper may report that
observed interface behavior, but must not attribute it to model internals or a
specific provider component without provider-side evidence.
