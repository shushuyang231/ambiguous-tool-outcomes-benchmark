# Submission-stage novelty re-audit

Date: **2026-08-11**  
Decision: **GO, but only under the narrowed evaluation-method claim**

## Search scope

The submission-stage search refreshed combinations of `LLM agent`, `tool
failure`, `timeout after dispatch`, `non-atomic failure`, `lost response`,
`idempotency`, `status reconciliation`, `hidden commit state`, `paired world`,
and `benchmark`. Primary paper pages on arXiv, OpenReview, and ACL Anthology were
preferred. This is a bounded search, not proof that no closer unpublished work
exists.

## Closest-work matrix

| Work | Fault/evaluation object | Does the model see commit ambiguity? | Exact paired hidden worlds? | Separate status vs stable-key conditions? | Deterministic state scorer? | Boundary from this paper |
|---|---|---:|---:|---:|---:|---|
| Mansoor et al., *Verified Tool Calls* | Wrapper-side verification and idempotent execution under non-atomic failures | No; wrapper resolves it | No | No | Yes | Closest mechanism study; receives priority for verify-before-retry and idempotency claims |
| *Failing Tools* | Broad runtime-failure recovery across stateful scenarios | Sometimes a failure is visible, but not the controlled two-world unit | No | No | Mixed trajectory/state criteria | Richer fault diversity; weaker control for this one ambiguity class |
| Gupta, *ReliabilityBench* | Consistency, perturbation robustness, and tool/API fault tolerance | No exact commit-state pairing reported | No | No | End-state/metamorphic scoring | Establishes production-like stress testing; not the paired information ceiling |
| Dhatri C and Tadisetty, *TraceRoot* | Executable microservice-remediation ground truth | No | No | No | Yes | Strong support for executable scoring; different task and failure unit |
| This study | Agent behavior after an identical timeout caused by opposite commit states | Yes | Yes | Yes | Yes | Contribution is the controlled evaluation design and state/protocol separation, not a new recovery mechanism |

## Claims retained

1. A counterfactual unit that gives two opposite hidden commit states the same
   initial public timeout.
2. An exact balanced no-affordance ceiling of 0.5 under the stated interface
   assumptions.
3. A separated behavioral comparison of prompt advice, status reconciliation,
   and stable-key protection across three state topologies.
4. Mechanical final-state scoring separated from strict output-protocol
   adherence.
5. A retained, provenance-aware empirical artifact with one main cell and
   separately reported secondary cells.

## Claims rejected

- Non-atomic tool failure, verification, idempotency, postconditions,
  executable scoring, or fault injection as new ideas.
- A better production wrapper than prior runtime-enforcement systems.
- Production incident prevalence, universal model behavior, provider ranking,
  verified upstream weights, or a hardware causal effect.
- Literal replay of 81 real endpoints.

## Revocation gate

The topic becomes a scientific NO-GO if a pre-submission source is found that
already combines all four central elements: observationally identical
not-executed/executed-response-lost pairs, the exact balanced information
ceiling, separate status and stable-key interventions exposed to the model, and
mechanical final-state/protocol scoring. No inspected source combined all four
as of the audit date.

## Primary links inspected

- https://arxiv.org/abs/2608.02645
- https://arxiv.org/abs/2601.06112
- https://openreview.net/forum?id=j7YsSnA64D
- https://openreview.net/pdf?id=pnZLtFQCzH
- https://aclanthology.org/2026.findings-acl.1716/
