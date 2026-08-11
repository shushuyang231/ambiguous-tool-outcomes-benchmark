# Phase 31: Qwen post-transmission transport-incident amendment

## Incident

The first direct formal prefix completed eight immutable pairs. The ninth
pair produced `AmbiguousTransmissionError` with `RemoteDisconnected` after an
HTTPS connection had been established. The request may have reached the
provider, so the logical request is permanently non-retryable.

## Narrow amendment

This amendment changes only the handling of that infrastructure incident:

- retain the ambiguous attempt and its pair row in the shared ledger;
- never retry the ambiguous logical request;
- continue only the next deterministic rows of the already frozen Qwen formal
  schedule, skipping pair IDs already recorded in the ledger;
- keep the original model, provider, prompts, conditions, repetitions,
  endpoint order, hidden-world pairing, metrics, and token/HTTP caps;
- do not select rows based on any model outcome or BEOSR value;
- stop if any provider-block, leakage, identity mismatch, or cap violation
  occurs, or if total infrastructure-missing pairs exceed 10% of the 756-row
  Qwen block.

## Reporting rule fixed before continuation

If the block is not fully observed, no complete-block confirmatory estimate is
claimed. The final report will include:

1. an intent-to-evaluate denominator and availability rate;
2. complete-response BEOSR and primary contrast using only completed pairs;
3. deterministic best/worst sensitivity bounds that assign every unresolved
   pair either zero or one exactly-once success in both hidden worlds;
4. all transport errors, request IDs, hashes, and raw records.

The eight completed rows remain retained, but no interim effect is interpreted
as a scientific result. This is a technical missing-data rule, not a model,
task, metric, or favorable-subset change.
