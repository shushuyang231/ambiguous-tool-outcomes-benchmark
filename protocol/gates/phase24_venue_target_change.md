# Phase 24 — Venue-target change and protocol pause

**Date:** 2026-08-06  
**Status:** PAUSE LIVE PILOT — REDESIGN REQUIRED BEFORE FURTHER API CALLS

## 1. New publication target

The working target has changed from TMLR to a subscription-route journal that is
free for the author to publish in, is at least roughly CCF-C level, is not on the
current warning-list evidence available at submission time, and has a relatively
short editorial first-decision time.

Candidate order for the redesigned study:

1. **Software Quality Journal (SQJ, current CCF-C)** — practical primary target
   if the emphasis is software quality, testing, and operational reliability.
2. **Automated Software Engineering (ASE, current CCF-B)** — stretch target if
   the study is made explicitly about software-engineering agents and workflows.
3. **Journal of Systems and Software (JSS, current CCF-B)** or **Information and
   Software Technology (IST, current CCF-B)** — stronger but usually slower
   fallback venues.

The CCF category statement is based on the current CCF software-engineering
directory and must still be rechecked at submission time because CCF can revise
its directory.

“Free” means the subscription publication route has no article-processing charge;
it does not mean that the published article is immediately open access. Journal
classification and warning-list status must be rechecked immediately before
submission.

## 2. Treatment of existing data

The frozen protocol `ambiguous-outcomes-v1.3` and its execution commitment remain
unchanged as historical audit artifacts. The 11 currently recorded Qwen pairs are
retained as **exploratory/infrastructure-pilot observations only**. They must not
be silently merged into a redesigned confirmatory dataset.

No additional live-pilot rows may be requested until the venue-specific protocol,
task catalog, estimands, sample size, stopping rule, and Go/No-Go gate are frozen.

## 3. Required redesign

The causal core should be preserved: paired hidden worlds (not executed versus
executed-but-response-lost), exactly-once side-effect accounting, status and
idempotency controls, leakage checks, provenance, resumable storage, and the
existing failure taxonomy.

The task layer and manuscript framing must change:

- Replace generic laboratory/classroom/pickup workflows with software-engineering
  workflows: CI/CD build or release promotion, issue/code-review/test triage, and
  dependency/schema/deployment operations.
- Ground public contexts in public software artifacts or schemas (for example,
  issue/PR, CI, package, or deployment metadata) while keeping gold outcomes out
  of the generation prompt. A deterministic simulator may be used for controlled
  counterfactuals, but synthetic-only claims must be labeled as such.
- Add domain-specific error analysis: false completion, duplicate side effects,
  unsafe retry, missed reconciliation, and invalid recovery.
- Report provider/model provenance explicitly. Qwen, GLM, and Kimi obtained via
  one Alibaba endpoint are not independent provider replications; DeepSeek is a
  separate official endpoint if used.
- Keep exploratory observations separate from confirmatory estimates and do not
  change the estimand or model set after seeing confirmatory results.

## 4. Go conditions for the next phase

- A venue-specific research question and hypotheses are written.
- At least three structurally distinct software-engineering task families are
  available, with a public-source/provenance table.
- Offline tests demonstrate no gold leakage and correct paired-world scoring.
- The sample-size, repeat, model, cost, and stopping rules are frozen.
- The target venue’s current CCF classification, fees, review policy, and warning
  list are rechecked from authoritative sources.

Until all conditions are met, the correct action is **No-Go for additional paid
API calls** and **Go for offline protocol redesign**.
