# Phase 6 gate: ambiguous side-effect outcome task

Gate date: 2026-07-31  
Decision: **GO TO OFFLINE FEASIBILITY**  
Protocol frozen: **NO**  
Formal model API calls: **0**

## Accepted bounded claim

The candidate may proceed as a paired evaluation task in which identical
agent-visible timeouts arise from either a non-executed action or an executed
action whose response was lost. The study will measure exactly-once state
correctness and correct use of recovery affordances.

## Claims explicitly rejected

- tool-failure recovery is new;
- timeouts, retries, state verification, idempotency, or transactions are new;
- an API experiment reveals model internals;
- a prompt can provide production exactly-once guarantees;
- gateway aliases are verified official models.

## Why the novelty gate passes

The closest located benchmarks cover broad runtime faults and verification, but
the audit did not find one whose primary intervention balances two hidden
commit states under the same visible timeout. This design creates a clean
information boundary and a falsifiable distinction between impossible recovery
and failure to use a sufficient tool contract.

## What this GO authorizes

- deterministic simulator and objective scorer;
- offline theorem/control checks;
- task-family design and leakage audit;
- fake-agent end-to-end runs;
- continued literature monitoring.

## What this GO does not authorize

- formal Qwen, Kimi, DeepSeek, Prism, or other model calls;
- a `research.md` or frozen confirmatory protocol;
- choosing metrics or stopping rules after observing model results;
- claiming the final topic is submission-ready.

The next gate is an offline feasibility report showing paired-observation
identity, objective outcome separation, and the expected deterministic control
rates.
