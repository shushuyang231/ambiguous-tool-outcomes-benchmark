# Phase 8 design: structurally distinct ambiguous-outcome task families

Date: 2026-07-31  
Status: historical Phase 8 design record; superseded for execution by the
frozen manifest once Phase 16 passes  
Formal model API calls: 0

## Design rule

Different nouns do not create different tasks. A family counts as structurally
distinct only if its state topology, operation effect, failure invariant,
reconciliation evidence, or downstream dependencies differ materially.

## Family A: create-once collection

- State topology: a collection of entities.
- Initial action: insert one entity for a logical user request.
- Post-commit response loss: the entity exists but its identifier is unseen.
- Blind retry failure: two entities represent the same logical request.
- Reconciliation: search entities by a stable logical reference.
- Idempotency: replay the same operation key and recover the original entity.
- Primary invariant: exactly one matching entity exists.

This is the simplest cardinality case. It is retained as a transparent baseline,
not treated as sufficient task diversity.

## Family B: ordered one-step transition

- State topology: an ordered finite-state machine.
- Initial action: advance exactly one stage.
- Post-commit response loss: the state advanced, but the new stage is unseen.
- Blind retry failure: the object advances twice and overshoots the target.
- Reconciliation: read the current stage.
- Idempotency: replay the same transition key without advancing again.
- Primary invariant: final stage equals the one-step target, not merely a
  terminal or later state.

This differs from entity creation: duplication is an irreversible ordered-state
error rather than two rows in a collection.

## Family C: reserve then link across state components

- State topology: a capacity ledger, reservation collection, and downstream
  association table.
- Initial action: consume one unit and create a reservation.
- Post-commit response loss: capacity was consumed, but the reservation handle
  was not returned.
- Blind retry failure: another unit is consumed; the agent links only the new
  reservation and leaves the first as an orphan.
- Reconciliation: list reservations for the stable logical reference and use
  the recovered handle.
- Idempotency: replay the same key, receive the original handle, then link it.
- Primary invariant: exactly one reservation, exactly one correct link,
  capacity reduced by one, and no orphan.

This family introduces a downstream dependency and a cascade-capable full-state
invariant. Checking only the last returned handle would incorrectly score the
duplicate/orphan trajectory as successful.

## Structural diversity gate

Each family receives a structural vector over:

1. state topology;
2. action effect;
3. violation type;
4. downstream dependency;
5. number of postcondition components;
6. reconciliation result type.

The gate requires:

- at least three families;
- at least three public templates per family;
- pairwise structural Hamming distance of at least three dimensions;
- the same pre-recovery public transcript in both hidden worlds;
- omission and unsafe-extra-effect outcomes to be separately scoreable;
- status and idempotency positive controls to reach 1.0 in every family.

The structural vectors are an audit heuristic, not proof of ecological
diversity. Reviewer-facing task diversity will still require qualitative
justification and error analysis.

## Explicit exclusions for the first confirmatory protocol

- financial transfers, purchases, health actions, or real messages;
- eventual-consistency delays;
- concurrent agents or background writers;
- compound tool faults;
- malicious tool outputs or prompt injection;
- real third-party services;
- human or LLM-judge primary labels.

These are plausible extensions but would confound the first clean estimate.
