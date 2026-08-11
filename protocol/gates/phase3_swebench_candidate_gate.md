# Phase 3 gate: SWE-bench cluster-aware ranking candidate

Date: 2026-07-31  
Status: **NO-GO as a stand-alone TMLR topic**

## Candidate question

> Do repository clustering and repository weighting materially change the
> uncertainty and ordering of public SWE-bench Verified leaderboard systems?

This was an exploratory topic-selection audit. It was not a preregistered
confirmatory experiment.

## Reproducibility result

- Unit tests: 12/12 passed.
- Model API calls: 0.
- Docker: not used.
- Public result files parsed: 134/134.
- Formally comparable modern pass@1 systems: 38.
- Benchmark instances: 500.
- Repositories: 12.
- Source commit: `2f15350cd32becc4569e0d826361048555b605c0`.
- Result corpus SHA-256:
  `4cd1b7a4dd52925d507c8338b2c1457bafd593a7299428b6817b0c85dcaf0b83`.

The full machine-readable report is
`runs/swebench_probe/probe_report.json`.

## Gate outcomes

### Public-data availability: PASS

The fixed 500-item binary outcome matrix can be reconstructed without AWS,
Docker, or re-executing patches. There are more than the required 20 comparable
pass@1 systems and no malformed result files.

### Cross-repository inference: FAIL

- Django contributes 231/500 tasks (46.2%); the predeclared maximum was 25%.
- The size-based effective repository count is 3.870; the predeclared minimum
  was 8.
- The 12 repositories are not a random sample from a defined population of
  future repositories.
- Resampling cannot repair the missing sampling design.
- A 2026 paper already studies ranking uncertainty in LLM benchmarks:
  https://arxiv.org/abs/2607.16259

## Exploratory composition sensitivity

The result is not “nothing changed”:

- micro and equal-repository macro weighting selected different winners;
- the largest macro-versus-micro rank shift was 9;
- the largest leave-one-repository-out shift was 6;
- top-10 membership changed for 6 systems.

These observations show benchmark-composition sensitivity, but they do not
identify performance on unseen repositories. They are insufficient to overcome
the failed inference and novelty gates.

## What the result can and cannot support

It can support:

- a local descriptive warning that the fixed leaderboard depends on its
  repository composition;
- a reproducible exploratory audit;
- a possible short benchmark note if combined with substantially broader data.

It cannot support:

- treating 500 tasks as 500 independent samples;
- claiming a system is superior on future repositories;
- calling leaderboard entries “base-model ability”;
- a stand-alone TMLR main contribution based only on cluster bootstrap or
  repository reweighting.

## Decision

- Stop this candidate as the primary paper.
- Do not tune thresholds or add a preferred weighting after seeing the result.
- Retain all code and negative results as an audit trail.
- Do not call model APIs.
- Move to the next topic only after its access, power, cost, and novelty gates
  pass.
