# Phase 2 gate: novelty and construct validity

Date: 2026-07-30  
Status: **NO-GO for the original topic**

## Rejected claim

> Changing the number of visible validation worlds from zero to one or three
> reveals how validator coverage affects LLM self-repair in SQL and spreadsheet
> formula tasks.

## Why it was rejected

The proposed experiment is executable, but its primary contribution is too
incremental for a TMLR-targeted paper:

1. Visible-test-driven repair and hidden-test overfitting have already been
   studied directly.
2. Failure-region exposure and feedback depth have already been experimentally
   controlled.
3. Text-to-SQL already has a test-driven self-refinement method and coverage
   discussion.
4. SQL and spreadsheet multi-world execution are established evaluation
   techniques.
5. Test count is not a valid stand-alone measure of semantic coverage. Several
   redundant worlds can have less discriminating power than one carefully
   selected world.

Adding another model or task domain would not resolve these overlaps.

## Closest work

- FSE Companion 2026, *Investigating Test Overfitting on SWE-bench*:  
  https://doi.org/10.1145/3803437.3805574
- PAIR-Bench, 2026:  
  https://arxiv.org/abs/2607.01360
- *Specification Grounding Drives Test Effectiveness for LLM Code*, 2026:  
  https://arxiv.org/abs/2607.06636
- TS-SQL, Findings of EMNLP 2025:  
  https://aclanthology.org/2025.findings-emnlp.156/
- *Dynamic Scaling of Unit Tests for Code Reward Modeling*, ACL 2025:  
  https://aclanthology.org/2025.acl-long.343/
- VeriHarness, 2026:  
  https://arxiv.org/abs/2607.14167
- Semantic Evaluation for Text-to-SQL with Distilled Test Suites, EMNLP 2020:  
  https://aclanthology.org/2020.emnlp-main.29/
- SpreadsheetBench, NeurIPS 2024 Datasets and Benchmarks:  
  https://arxiv.org/abs/2406.14991

## Construct-validity failure

The original `0/1/3` manipulation simultaneously changed:

- the chance that an error was exposed;
- the amount of feedback available to the model;
- the execution budget;
- the semantic diversity of test worlds.

It therefore could not identify which component caused a repair outcome.

## Possible but weak salvage

A narrower conditional direction would study mutation-discriminating power
rather than raw test count:

- same number of worlds with high versus low semantic discrimination;
- similar discrimination with different numbers of worlds;
- shared initial candidate;
- independent hidden oracle;
- decomposition into exposure, false alarm, conditional fix, harm and net utility.

This is not approved yet. It overlaps PAIR-Bench and specification-grounding
work and would require another narrow novelty audit plus an offline
identifiability demonstration before any API call.

## Decision

- Original `0/1/3 coverage × self-repair`: **stop**.
- Freeze script: **must continue to refuse**.
- Formal API requests: **forbidden**.
- Offline framework: retain for reuse.
- Next action: restart topic selection and prefer a less saturated question.

