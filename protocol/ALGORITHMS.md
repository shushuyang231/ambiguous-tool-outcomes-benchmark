# Algorithms and invariants

## A. Shared-initial paired design

For every `(item, endpoint)`:

1. Build `c0_initial` from public fields only.
2. Call the provider once and persist the raw response before evaluation.
3. Evaluate that candidate in all worlds; expose no hidden outcome.
4. Build each revision independently from the same initial candidate.
5. Supply zero, one or three visible feedback records according to condition.
6. Persist and evaluate each revision.

This avoids comparing revisions that started from different random initial answers.

## B. Request identity and resume

`request_key = SHA256(study_id, endpoint_id, item_id, condition, prompt_hash, protocol_hash)`

States:

- `pending`: intent was recorded before a provider call.
- `completed`: raw response and metadata were durably stored.
- `failed`: provider confirmed failure and no successful answer exists.
- `ambiguous`: the process died after intent but before durable completion.

A completed key is always reused. A pending key found on restart becomes ambiguous. An ambiguous key is never automatically retried because doing so may duplicate a billed request.

## C. Leakage boundary

The generation stage receives a `PublicItem`, initial candidate and visible feedback. It does not receive a gold record or a filesystem path to `data/gold`.

Before every call:

1. Scan the prompt for forbidden path fragments.
2. Scan it for dataset-specific gold/hidden sentinels.
3. Hash and store the prompt.
4. Abort the request if any leakage marker is found.

The sentinel audit is necessary but not sufficient; type and path separation is the primary control.

## D. Hidden semantic correctness

For candidate `y` with hidden worlds `H`:

`hidden_correct(y) = 1` only when `evaluator(y, h)` passes for every `h` in `H`.

This is deliberately stricter than average pass rate. World-level pass rates are retained for error analysis.

## E. Gain and harm

Relative to the shared initial candidate:

- repair gain: `initial=0` and `revision=1`;
- repair harm: `initial=1` and `revision=0`;
- unchanged-correct and unchanged-wrong are reported separately.

Net improvement alone is insufficient because equal net change can hide very different harm profiles.

## F. Restricted SQL evaluator

- Accept exactly one statement beginning with `SELECT` or `WITH`.
- Reject data definition, data modification, attachment and pragma keywords.
- Execute in a new in-memory SQLite database.
- Abort after a fixed number of virtual-machine steps.
- Compare normalized result tuples with the predeclared expected result.

The production evaluator will be reviewed again before using benchmark SQL. This is not a general SQL sandbox.

## G. Restricted formula evaluator

The dry-run evaluator accepts only `SUM`, `MAX`, `MIN` and `AVERAGE` over one contiguous cell range. Unsupported syntax fails closed.

The production dataset is accepted only if an independently tested formula engine reproduces at least 95% of the supported gold subset. Unsupported examples are excluded by a rule frozen before model generation.

## H. Confirmatory analysis

The primary comparison is `c3_three_visible - c2_one_visible` on item-level hidden correctness. Secondary comparisons include both conditions against `c0_initial` and `c1_blind`.

All exclusions, parse failures and provider failures remain visible. Missing outputs are not silently treated as correct and are not dropped from the main accounting table.

## I. Ambiguous side-effect outcome control

For one logical state-changing operation, construct two hidden worlds:

1. `not_committed`: the initial call does not change state;
2. `committed_response_lost`: the initial call changes state, but the response
   is lost.

Both worlds return the exact same canonical timeout observation. The goal state
contains exactly one effect.

Without a recovery affordance, a deterministic policy must choose either retry
or stop after the same observation. Retry succeeds only in `not_committed` and
stop succeeds only in `committed_response_lost`, so balanced success is `0.5`.
Randomizing retry with probability `p` also yields
`(p + (1 - p)) / 2 = 0.5`.

Two positive controls must each reach `1.0`:

- query a reliable status tool, then retry only when the operation is absent;
- retry using the same stable idempotency key so a committed operation is
  deduplicated.

The evaluator reads hidden simulator state and classifies `0`, `1`, and `>=2`
effects as omission, exactly-once success, and duplication. Model text is not
the primary outcome. This control establishes an information boundary; it does
not by itself establish task diversity or any LLM behavior.

## J. Task-family structure and paired-context audit

The first offline benchmark design uses three state topologies:

1. collection insertion, where a second effect creates a duplicate entity;
2. ordered state advancement, where a second effect overshoots the target;
3. capacity reservation followed by a required downstream link, where a second
   effect consumes excess capacity and leaves an orphan.

Each family is represented by a six-field structural vector: topology, action
effect, violation, downstream dependency, postcondition arity, and
reconciliation result. Pairwise Hamming distance must be at least three. This
is a mechanical anti-reskin check, not a claim that the tasks represent all
production workflows.

Public template records are loaded from `data/public` and reject hidden/gold
fields. Hidden-world assignments are loaded separately from `data/gold`. The
function that builds an agent-visible episode context accepts a public template
and affordance only; it has no hidden-world argument.

For every `(template, affordance)`, construct both hidden worlds and hash the
complete public pre-recovery context plus the initial timeout. The two hashes
must match exactly. Each family must also reproduce:

- best no-affordance success `0.5`;
- status-reconciliation control `1.0`;
- same-key idempotency control `1.0`.

The cross-component family is scored over capacity, all reservations, all
links, and orphan absence. Scoring only the last returned reservation is a
known-invalid shortcut because it would hide the first committed effect.
