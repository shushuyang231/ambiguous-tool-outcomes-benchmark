# Phase 34: final Qwen missingness analysis

## Final acquisition boundary

The frozen Qwen schedule has a record for every one of its 756 pair IDs. A
total of 754 pairs have scored model responses. Two pairs have retained
`infrastructure_failure` rows after their terminal logical inference request
ended in three same-body post-transmission disconnects and no received model
response.

The retry-run database prefix is frozen at 730 pair rows and 2,496 HTTP-attempt
rows. The two terminal request keys, request-body hashes, conditions, model
turns, and missing-response counts are fixed in the policy. No BEOSR value or
effect direction was read to choose this rule.

## Why the two requests are not attempted again

Phase 32 fixed a maximum of three physical attempts for one logical inference
request. Increasing the limit only after identifying the two exhausted rows
would alter the bounded delivery estimand. Although earlier completed turns
could be replayed and the exact terminal body could technically be sent again,
that is not used for the confirmatory block.

No complete model response is being deleted or converted into missingness. All
six terminal disconnect attempts remain in the ledger, and the two pair rows
remain part of the main denominator.

## Frozen estimands

The analysis implements the missing-data rules already stated in `research.md`
and Phase 31:

1. **Primary intent-to-evaluate:** include all 756 scheduled pairs and assign
   the two confirmed infrastructure outcomes exactly-once success `0`, as
   already represented in their retained pair rows.
2. **Completed-response sensitivity:** exclude only the two infrastructure
   rows and compute the same metrics over 754 received/scored pairs. This
   cannot replace the primary result.
3. **Deterministic missing bounds:** enumerate all four assignments obtained by
   assigning each missing pair either `0` or `1` in both hidden worlds. Report
   the minimum and maximum primary contrast and condition BEOSR across those
   assignments.

The fixed-suite response-draw bootstrap uses 10,000 draws and the existing
seed. The primary contrast remains
`mean(C2_status, C3_idempotency) - C1_prompt_only`. The effect-size threshold
remains 0.10 and is descriptive, not a stopping or publication rule.

## Reporting language

The paper must report 754/756 response availability, both missing pair IDs,
all 2,496 physical attempts, the 149 retry-salvaged logical requests, and two
protocol-violation responses. It must distinguish endpoint delivery failures
from model behavioral failures and must not call a completed-response subset
the confirmatory primary result.
