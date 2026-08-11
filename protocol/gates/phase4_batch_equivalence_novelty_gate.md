# Phase 4 gate: real-time versus Batch API equivalence

Audit date: 2026-07-31  
Decision: **NO-GO AS A STAND-ALONE TMLR TOPIC**  
Formal model API calls: **0**

## 1. Candidate claim

The candidate proposed to estimate whether objective task accuracy from an
official provider's real-time endpoint is practically equivalent to accuracy
from its Batch endpoint when the documented model ID, prompt, and supported
generation settings are held constant.

The strongest defensible claim would have been:

> For the audited providers, snapshots, tasks, dates, and request settings, the
> paired accuracy difference is inside or outside a pre-registered practical
> equivalence interval.

It could not establish identical weights, identical serving stacks, or a causal
effect of physical batch size.

## 2. Search procedure

Search date: 2026-07-31.

Query families included combinations of:

- `LLM batch API real-time API output equivalence evaluation`;
- `hosted LLM API reproducibility serving nondeterminism`;
- `batch size LLM determinism inference evaluation`;
- `dynamic batching nondeterminism language model inference`;
- `LLM benchmark uncertainty repeated API evaluation`.

Primary research sources were prioritized: ACL Anthology, arXiv, OpenReview,
official conference proceedings, and official provider documentation. Search
results that were only vendor blogs, community reports, or forum posts were
treated as motivation rather than novelty evidence.

This is a targeted novelty audit, not a publishable systematic literature
review. Absence from these searches would not prove absence from the
literature.

## 3. Closest prior work

| Work | What it already establishes | Overlap with candidate |
|---|---|---|
| Atil et al. (2025), *Non-Determinism of "Deterministic" LLM System Settings in Hosted Environments* | Five hosted API models, eight tasks, ten runs; accuracy varied across nominally deterministic calls; introduces raw- and answer-agreement metrics. | Very high: same black-box hosted-API reliability construct and benchmark consequence. |
| Blackwell et al. (2024), *Towards Reproducible LLM Evaluation: Quantifying Uncertainty in LLM Benchmark Scores* | Repeated benchmark runs, prediction intervals, fixed temperature/seed analysis, and an Azure-versus-OpenAI provider comparison. | High: repeated API evaluation, score uncertainty, and provider-path differences. |
| Alzahrani et al. (2024), *When Benchmarks are Targets* | Small evaluation-protocol changes can change scores and leaderboard ranks. | Medium: establishes that evaluation details are part of the measured system. |
| Gond et al. (2026), *LLM-42* | Dynamic batching and batch-dependent reductions can cause nondeterminism; proposes deterministic verification. | High mechanism overlap, though evaluated on controllable serving stacks rather than commercial endpoint labels. |
| Chu et al. (2026), *MarginGate* | Measures cross-batch token flips on multiple models and datasets and proposes sparse verification for batch-invariant inference. | High: directly studies output divergence induced by batch shape. |
| Fu et al. (2026), *Beyond Reproducibility* | Studies nondeterminism at token-probability level and links it to generated-text and accuracy variation. | Medium-high: deeper analysis than endpoint-only accuracy comparison. |

Source links:

- https://aclanthology.org/2025.eval4nlp-1.12/
- https://arxiv.org/abs/2410.03492
- https://arxiv.org/abs/2402.01781
- https://arxiv.org/abs/2601.17768
- https://arxiv.org/abs/2605.30218
- https://arxiv.org/abs/2601.06118

## 4. Novelty analysis

### Exact-match novelty

The audit did not locate a peer-reviewed paper whose sole design was a paired
comparison of the public real-time and Batch endpoints of Kimi and Alibaba
Cloud Model Studio.

This is not sufficient novelty. Replacing the serving-stack batch-size factor
with a commercial endpoint label, or replacing previously studied providers
with two Chinese providers, does not by itself create a new scientific
construct.

### Construct novelty

Failed. The construct is hosted-inference reproducibility and evaluation
protocol sensitivity. Both are already established.

### Method novelty

Weak. Paired binary equivalence testing would be more rigorous than reporting
`p > 0.05`, but equivalence testing is a standard statistical method. Applying
it to a new pair of endpoints would improve correctness, not create a strong
stand-alone methodological contribution.

### Mechanistic identifiability

Failed. The commercial APIs do not expose actual batch size, kernel choice,
quantization, tensor-parallel configuration, load, routing, or weight hash.
Endpoint mode cannot be interpreted as a controlled intervention on physical
batching.

### Durability and generalization

Failed for TMLR. Results could become stale after an undocumented deployment
change. Two official providers improve credibility over one, but do not solve
the time-bound, vendor-specific nature of the evidence.

### Negative-result value

Limited. A powered equivalence result would be useful to practitioners during
the audited period, but it would not guarantee future equivalence. A difference
would trigger useful provider debugging but would not identify a learning or
inference principle.

## 5. TMLR fit

TMLR explicitly welcomes empirical studies, applications that reveal strengths
and weaknesses, and reproducibility studies. It does not require a new
state-of-the-art method. However, the work still needs convincing evidence and
findings from which at least part of the TMLR audience can learn something
generalizable.

Official policies:

- https://jmlr.org/tmlr/editorial-policies.html
- https://jmlr.org/tmlr/acceptance-criteria.html

Under those criteria, the proposed two-endpoint snapshot is too close to a
vendor quality-assurance report. The problem is not merely a low probability of
a positive result; it is that either result has weak generalizable content.

Estimated stand-alone TMLR viability after this audit: **10-20%**. This is below
the project's continuation threshold.

## 6. Final gate

**NO-GO.** Close the candidate before any API call.

Adding more Qwen quota, a larger sample, or more aliases does not repair the
construct and identifiability problems. A revival would require a materially
different contribution, such as a provider-independent measurement framework
with validated estimands and reusable evidence across existing artifacts, not
merely more endpoint comparisons.

## 7. Next candidate under audit

Provisional question:

> When an LLM evaluation receives an invalid or unparseable response, how do
> pre-specified policies (count as wrong, exclude, retry-on-invalid, or report
> coverage and conditional accuracy separately) change the estimand, score,
> uncertainty, and model ranking under a fixed request budget?

Why this is not yet approved:

- xFinder and related work already study answer extraction errors;
- leaderboard-sensitivity work already shows scoring protocols can change
  ranks;
- recent inference-compute work already studies repeated submissions under
  matched budgets;
- the remaining contribution must therefore center on failure-policy
  estimands, selection bias, and transparent sensitivity analysis rather than
  on another parser comparison.

The next step is an offline novelty and data-availability audit. It must pass
before an experimental protocol or provider code is written.
