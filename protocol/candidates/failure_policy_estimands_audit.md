# Candidate audit: invalid-output policies as evaluation estimands

Opened: 2026-07-31  
Status: **NO-GO AS A STAND-ALONE TMLR TOPIC**  
Formal model API calls: **0**

## Candidate question

When an LLM evaluation receives an invalid, unparseable, empty, truncated, or
service-failed response, how do pre-specified handling policies alter:

- the quantity being estimated (the estimand);
- reported task performance and uncertainty;
- model comparisons and ranking;
- coverage, cost, and retry burden under a matched request budget?

Candidate policies:

1. strict end-to-end: every model-side invalid output counts as incorrect;
2. complete-case: invalid outputs are excluded from the denominator;
3. retry-on-invalid: retry up to a fixed `K`, then score the first valid output;
4. transport-only retry: retry infrastructure failures but not completed model
   outputs;
5. dual reporting: report coverage and conditional accuracy separately;
6. budget-matched evaluation: compare policies using the same total number of
   submitted requests, not the same number of retained answers.

## Why it might add something

The core claim is not that parsers make mistakes or that multiple samples can
improve accuracy. Those findings already exist. The possible contribution is a
formal separation of different evaluation targets:

- end-to-end success probability;
- semantic accuracy conditional on a valid response;
- probability of eventual valid-and-correct completion under a bounded retry
  policy;
- coverage and cost required to achieve the reported score.

These quantities answer different questions and should not be substituted for
one another. Conditional retries can also allocate more inference attempts to
items and models that fail validation, changing both the effective compute
budget and the evaluated population.

## Closest work and remaining gap

| Prior work | Existing contribution | Required distinction for this candidate |
|---|---|---|
| xFinder (ICLR 2025) | Improves key-answer extraction and shows regex extraction is unreliable. | Do not build another extractor; treat validity policy and the target quantity as the subject. |
| *Right Answer, Wrong Score* (ACL Findings 2025) | Shows MCQA scores depend on extraction method and format constraints. | Go beyond MCQA parser accuracy to bounded retry, missingness, coverage, cost, and estimands. |
| *When Benchmarks are Targets* (2024) | Shows protocol perturbations change scores and rankings. | Establish a specific failure-policy framework with statistical consequences and reporting rules. |
| Atil et al. (Eval4NLP 2025) | Quantifies repeated-output nondeterminism in hosted APIs. | Study policy-induced selection and budget allocation, not only repeat agreement. |
| Blackwell et al. (2024) | Quantifies uncertainty across repeated benchmark runs. | Model multi-state outcomes and policy-specific estimands rather than only score variability. |
| *How Inference Compute Shapes Frontier LLM Evaluation* (2026) | Shows repeated submissions and other test-time compute choices change capability estimates. | Isolate conditional retry after failure and require budget-matched comparisons; avoid claiming retries in general are new. |
| Rao and Callison-Burch (2026), *Agreement Metrics for LLM-as-Judge Evaluation* | States directly that retaining, excluding, or recoding `CANNOT_ASSESS` cases changes the estimand rather than merely preprocessing; requires coverage and abstention handling to be reported. | **Decisive overlap:** this pre-empts the candidate's central estimand argument. Retry-on-invalid alone is too narrow to restore a stand-alone contribution. |

Sources:

- https://arxiv.org/abs/2405.11874
- https://arxiv.org/abs/2503.14996
- https://arxiv.org/abs/2402.01781
- https://aclanthology.org/2025.eval4nlp-1.12/
- https://arxiv.org/abs/2410.03492
- https://arxiv.org/abs/2606.17930
- https://arxiv.org/abs/2606.00093

## Main novelty threats

1. Reviewers may call it a narrow special case of evaluation-harness
   sensitivity.
2. Reviewers may call retry improvement an obvious form of test-time scaling.
3. If invalid rates are near zero, the empirical contribution collapses.
4. If invalidity is created only by an artificially brittle regex, the study
   measures the parser rather than model-system reliability.
5. If only Qwen models are used, conclusions may be family- or provider-bound.
6. If transport errors and completed invalid outputs are merged, the estimands
   become uninterpretable.
7. If retries include error feedback or gold-derived feedback, the intervention
   changes from retry policy to self-correction and risks leakage.

## Hard continuation gates

This candidate can proceed to protocol design only if all are true:

- a deeper literature audit finds no study that already formalizes and
  empirically compares these failure-policy estimands;
- at least two objectively scored public task families produce naturally
  meaningful invalid states without gold leakage;
- validity rules can be frozen before looking at model outputs;
- an offline simulation and estimator test suite verifies every policy;
- at least two independently operated official provider families are feasible,
  with Qwen allowed to carry most calls and a smaller cross-provider
  replication;
- the matched-budget design fits the available quotas;
- both positive and negative outcomes would support a useful reporting
  recommendation.

Automatic NO-GO conditions:

- the only observable effect comes from changing regexes;
- invalidity is below a pre-specified information threshold across the pilot;
- the main conclusion reduces to `more attempts improve pass@k`;
- provider defaults cannot be aligned or recorded;
- a recent paper already provides the same estimand framework and experiments.

## Data candidates to audit offline

These are leads, not approved datasets:

- public response and annotation artifacts from xFinder/KAF;
- MMLU-Adversarial from the *Right Answer, Wrong Score* project;
- objectively executable text-to-SQL tasks where syntax, execution, and answer
  correctness are separable;
- public tool-calling tasks with deterministic schema and argument validators.

A static response dataset can test strict versus complete-case scoring, but it
cannot identify retry behavior. Repeated generation must be separately powered
and pre-registered if this candidate survives.

## Final assessment

- Feasibility without GPU: high.
- API affordability with the reported Qwen quota: high.
- Direct novelty: insufficient after the 2026 estimand paper.
- TMLR fit if reduced to a parser or retry audit: poor.
- Decision: **NO-GO before any API call.** The candidate may inform reporting
  rules in another project, but it should not be the paper's central claim.

No `research.md`, provider client, or formal experiment should be created yet.
