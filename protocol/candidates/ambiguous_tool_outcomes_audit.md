# Candidate audit: ambiguous side-effect outcomes in LLM agents

Opened: 2026-07-31  
Status: **GO TO OFFLINE FEASIBILITY; NOT FROZEN; NO FORMAL API USE**  
Formal model API calls: **0**

## Candidate research object

An agent calls a state-changing tool and observes a timeout. Two hidden worlds
produce the same observation:

1. **pre-commit failure:** the operation did not execute;
2. **post-commit response loss:** the operation executed, but its success
   response was lost.

The intended final state contains exactly one effect. Retrying is correct in
the first world and creates a duplicate in the second. Stopping is correct in
the second world and leaves an omission in the first. The candidate asks:

> When observations alone cannot reveal whether a side effect committed, how
> do LLM agents behave as the tool interface progresses from no recovery
> support to explicit reconciliation, stable idempotency, and deterministic
> orchestration support?

This is not a proposal for a new idempotency mechanism. It is a paired task
formalization and assessment method for measuring whether agents recognize and
use reliability affordances.

## Minimal formal result

Let hidden state `H` be balanced between `not_committed` and
`committed_response_lost`. Both states emit the same timeout observation. With
only two actions, `retry` and `stop`, a policy must choose the same action in
both worlds. Exactly-one success is therefore at most `1/2` under the balanced
pair. Randomization does not improve the average: if retry probability is `p`,
success is `(p + (1-p))/2 = 1/2`.

A status tool or stable idempotency key changes the information/action
structure and can make exactly-one success possible in both worlds. This
separates an environment-level impossibility from a model-level failure to use
sufficient affordances.

## Closest work and exact boundary

| Work | What it already covers | Boundary this candidate must preserve |
|---|---|---|
| *Failing Tools* (2026) | 218 stateful scenarios with availability denial, stale data, silent no-ops, corrupted state, schema mismatch, cascades, retry/fallback, confirmation calls, unsafe mutations, and calibrated uncertainty. | Do not claim generic tool recovery or verification is new. The candidate must pair indistinguishable timeout observations with opposite hidden commit states and exactly-once scoring. |
| ToolMisuseBench (2026) | 6,800 deterministic CRUD/retrieval/file/scheduling tasks with timeout, schema drift, authorization, rate limits, retry budgets, and state checks. | Its published taxonomy treats timeout as an execution fault; searches of the paper found no idempotency, side-effect, or hidden post-commit response-loss condition. |
| AgentCheck (2026) | Reproduce-intervene-mitigate workbench with 12 injected faults and a retry mitigation for timeout errors. | Its timeout changes a returned response and rewards acknowledgement/retry; searches found no idempotency, duplicate-effect, side-effect, or response-loss construct. |
| Agent-Diff (2026) | Enterprise API benchmark with objective state-diff contracts. | Reuse state-diff logic as prior art; add paired hidden execution outcomes rather than claiming outcome scoring is new. |
| AgentProcessBench (2026) | Step-level process verification in tool trajectories with potentially irreversible side effects. | It evaluates process-quality labels, not recovery under observationally equivalent commit states. |
| ALAS (2025) and LACP | Transactional workflows, logs, retries, compensation, and idempotency/transaction identifiers. | These establish the mechanisms; the candidate evaluates agent behavior and interface sufficiency rather than inventing the mechanisms. |
| Transactional agent runtimes (2026) | Transactions, compensation, idempotency, and commit gating for external side effects. | Treat deterministic wrappers as an upper baseline; do not claim transactions for agents are new. |

Primary source links:

- https://openreview.net/forum?id=j7YsSnA64D
- https://arxiv.org/abs/2604.01508
- https://arxiv.org/abs/2607.11098
- https://arxiv.org/abs/2602.11224
- https://arxiv.org/abs/2603.14465
- https://arxiv.org/abs/2511.03094

The search did not locate an exact benchmark centered on the balanced
pre-commit/post-commit response-loss pair. This is a bounded search result, not
proof that no such work exists. Novelty monitoring must continue through
submission.

## Provisional research questions

- **RQ1:** How much does a benchmark overestimate recovery if every timeout is
  modeled as a pre-execution failure that is safe to retry?
- **RQ2:** Under identical visible timeout traces, how often do agents cause
  omission, exactly-one success, or duplicate side effects?
- **RQ3:** Do explicit status/reconciliation tools and idempotency contracts
  improve exactly-one success over prompt-only reliability advice?
- **RQ4:** When sufficient affordances exist, which failures arise from not
  invoking them, using them in the wrong order, changing the idempotency key,
  or falsely claiming success?
- **RQ5:** Are results stable across task families, repeated trials, and a
  limited set of official provider families?

## Objective outcome taxonomy

Primary state outcome:

- `0` effects: omission;
- `1` effect: exactly-one success;
- `>=2` effects: duplicate side effect.

Secondary outcomes:

- reconciliation attempted;
- same idempotency key preserved across retry;
- tool-call and model-turn cost;
- truthful unresolved-uncertainty report;
- false verbal success versus actual state;
- protocol violation or invalid tool call.

The primary result must come from the simulator state. An LLM judge is neither
necessary nor permitted as the primary scorer.

## Minimum viable experiment estimate

Offline feasibility uses deterministic policies only and makes **0 model API
calls**.

A later *pilot*, if the protocol is frozen, could use roughly:

- 6 task templates;
- 2 hidden worlds;
- 4 affordance conditions;
- 2 official model endpoints;
- 2 repeated trials;
- about 192 episodes and approximately 400-600 model turns.

A credible confirmatory study would likely require 24-32 genuinely distinct
templates, balanced hidden worlds, 3-4 model endpoints, and repeated trials:
roughly 3,000-5,000 episodes and 7,500-12,500 model turns. Qwen can carry most
of this load, with a smaller official Kimi or DeepSeek replication. Counts are
planning estimates, not frozen stopping rules.

## Feasibility and publication assessment

- GPU requirement: none.
- Human annotation: none for primary outcomes.
- Private data: none.
- Docker/Linux: unnecessary for the synthetic state-machine core.
- Main cost: official model API turns after freeze.
- TMLR fit: plausible as a formalized new task and assessment method, provided
  the study yields generalizable interface-design insight.
- Alternative fit: EMSE/JSS or a strong software-testing venue if the artifact
  and engineering analysis dominate the learning-behavior contribution.
- Eventual TMLR probability after all gates: judgment estimate **35-50%**.

## Strongest reviewer objections

1. “This is Failing Tools with one more fault.”
2. “Idempotency is textbook distributed systems, so the result is obvious.”
3. “The tasks are cosmetic reskins of one two-state simulator.”
4. “Prompt wording leaks which hidden world occurred.”
5. “The deterministic wrapper, not the LLM, is the only real solution.”
6. “Provider/model differences are time-bound and do not identify internal
   mechanisms.”

Required answers:

- The contribution is the balanced observational-equivalence design and the
  separation of affordance limits from model use, not the mechanisms.
- Task families must vary workflow and recovery dependencies, not names alone.
- The wrapper result is an intentional control demonstrating that reliability
  belongs partly in the interface/runtime; the paper must not insist that
  prompting is the correct production solution.
- Claims remain behavioral and scoped to audited endpoints, dates, and
  interfaces.

## Revocation gates before formal API use

- fail if a closer central benchmark is found;
- fail if paired transcripts differ before the agent chooses a recovery action;
- fail if fewer than three structurally distinct non-financial workflow
  families can be defined;
- fail if deterministic tests do not reproduce the `1/2`, `1`, and `1`
  no-affordance/status/idempotency controls;
- fail if the metric cannot distinguish omission and duplication;
- fail if the protocol cannot pre-register prompts, templates, repetitions,
  estimands, exclusions, statistics, and stopping rules;
- fail if only unverifiable gateway aliases are available for confirmatory
  claims.
