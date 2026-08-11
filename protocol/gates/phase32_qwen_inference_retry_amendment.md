# Phase 32: Qwen inference-transport retry correction

## Why the previous rule is corrected

The original runner treated every connection loss after TLS setup as if
repeating it could duplicate the side effect studied by the benchmark. That
was a category error. The remote request is model inference. The benchmark's
tool action is executed only in the local deterministic simulator, after a
complete model response has been received and parsed. A lost inference
response therefore cannot have mutated the simulator.

The raw origin of the three approximately 15-second TCP closes is unresolved.
This amendment does not attribute them to Alibaba Cloud, the local route, or a
particular HTTP implementation. It addresses the confirmed runner defect:
ordinary transient inference-transport errors were made fatal without a
scientific requirement.

## Frozen boundary and carry-forward rule

At amendment time the original Qwen formal run contains 29 pair records: 26
completed pairs and three infrastructure failures, backed by 92 HTTP-attempt
rows. Canonical hashes of both tables are frozen in the policy.

- The 26 completed pairs are carried forward because they are exactly the
  first-attempt-success cases that the corrected policy would also retain.
- The three infrastructure-failure records remain in the ledger and incident
  report, but are not scored as model failures. Their pair IDs are placed back
  into the deterministic schedule under a new run ID.
- Every other unobserved schedule row follows its original endpoint order.
- No BEOSR, model answer, condition score, or effect direction is used for
  carry-forward, rescheduling, or stopping.

## Corrected inference retry policy

For each exact logical model request:

1. retain the exact request body and immutable logical key;
2. make at most three HTTP attempts in total;
3. after a pre-send or post-connect transport failure, retain the failed or
   ambiguous row and wait 1 then 2 seconds before another identical request;
4. retry returned HTTP 429/5xx responses under the existing bounded rule;
5. deliver only the first successfully received and parsed response to the
   local simulator;
6. never retry invalid model content, identity mismatch, non-retryable 4xx,
   leakage, or a local simulator/tool action;
7. after all three attempts fail, retain the pair as infrastructure-missing
   and continue unless five pairs fail consecutively.

Retries can produce a different stochastic model draw and can consume extra
provider tokens. Therefore the report must include first-attempt failure rate,
retry-salvage count, all-attempt count, and exhausted infrastructure pairs.
The corrected estimand is performance of the frozen agent under this bounded
inference-delivery policy, not the success probability of one physical HTTP
packet.

## Execution ergonomics

The nine-pair cap was an operational pilot convention, not a venue or ethics
requirement. The new runner accepts up to all 756 schedule pairs in one
resumable invocation and defaults to 81. The shared ledger remains the source
of truth, so interruption never discards completed responses.

## Evidence status

The old incomplete run is retained as a transport incident artifact. The
combined formal dataset consists only of the 26 frozen completed source pairs
plus completed pairs from the new run ID. Infrastructure failures are reported
separately and are never converted into zero model scores. No formal result
was inspected to choose this correction.
