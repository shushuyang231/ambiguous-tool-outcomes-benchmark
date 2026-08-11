# Phase 35: append-only protocol-violation test expectation

Phase 33 froze a unit-test assertion when the live append-only ledger contained
one multi-tool protocol violation. The same frozen continuation later recorded
a second valid multi-tool protocol violation. Production analysis correctly
reports both, but the historical test still asserted an absolute count of one.

This amendment changes only that test assertion:

- before: `scored_protocol_violation_pairs == 1`;
- after: `scored_protocol_violation_pairs == all_protocol_violation_attempts`
  and the count is at least one.

The original test hash remains recorded in the Phase 33 commitment. This
amendment verifies every other Phase 33 file against its original hash and
binds the new test hash separately. It changes no runtime, request, response,
pair result, missingness rule, metric, bootstrap seed, estimate, or conclusion.

The failure was first observed by the full offline suite after the Phase 34
missingness policy was frozen. Therefore this compatibility correction cannot
have influenced the acquisition boundary or estimand choice.
