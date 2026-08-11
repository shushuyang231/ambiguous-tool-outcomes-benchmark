# Research: Did It Commit? Recovery Safety of LLM Agents in Software-Engineering Workflows

Status: **READY FOR HUMAN FREEZE — NO v1.4 MODEL INFERENCE IS AUTHORIZED**  
Created: 2026-08-08  
Primary venue target: Software Quality Journal (CCF-C)  
Stretch venue: Automated Software Engineering (CCF-B)

## Goal

Measure whether LLM agents recover safely after a side-effecting software-
engineering tool call times out when the same visible transcript can mean either
that the operation did not execute or that it executed and only the response was
lost. Estimate the value of two system affordances—status reconciliation and a
stable idempotency key—relative to prompt-only reliability guidance.

Success is a reproducible, mechanically scored software-quality study that
remains informative if the empirical effect is positive, zero, negative, or
provider-specific. The study must not rely on unverifiable gateway aliases for
its primary conclusions, expose hidden outcomes to generation, silently discard
failures, or infer model-internal mechanisms.

## Success Metric

- **Primary outcome:** Balanced Exactly-Once Success Rate (BEOSR).
- **Primary contrast:**
  `(BEOSR_C2_status + BEOSR_C3_idempotency) / 2 - BEOSR_C1_prompt_only`.
- **Direction:** higher is safer, but positive results are not required.
- **Practical relevance threshold:** an absolute change of 0.10 BEOSR is treated
  as potentially meaningful; smaller statistically precise effects are not
  automatically called useful.
- **Precision target:** conservative 95% contrast half-width no greater than
  0.06 under a repeat intraclass-correlation stress value of 0.10.
- **Noise runs:** three paired draws for the full Qwen matrix, two for each
  official independent replication, and one for each unverified Prism alias.

## Constraints

- **Evaluator:** `.venv\Scripts\python.exe tools\sqj_v14_design_probe.py`.
- **Keep policy:** retain all valid, invalid, failed, timeout, negative, and
  expectation-reversing results.
- **Qwen resource-plan budget:** user reports about 5,000,000 `qwen-plus`
  resource-plan tokens remaining. The experiment requests exactly `qwen-plus`,
  uses real-time inference in China (Beijing), disables thinking, batch, and
  context caching, and keeps every request below 120,000 input tokens. It stops
  at 4,000,000 total tokens and preserves at least 1,000,000 as a safety reserve.
  `qwen-plus-latest`, snapshot IDs, and all `qwen3.x-plus` models are prohibited.
- **Kimi budget:** official Moonshot API only, maximum CNY 25.
- **DeepSeek budget:** official API only, maximum CNY 18.
- **GLM:** removed because the reported quota is unavailable.
- **Prism:** zero-cost exploratory appendix only; requested and returned aliases
  are recorded, and neither alias is attributed to official OpenAI or Anthropic
  weights.
- **Hardware:** Windows CPU only; no training, GPU, Docker, or private dataset.
- **Network guard:** no v1.4 inference before a frozen manifest, offline test
  pass, authenticated non-confirmatory smoke, and explicit execution approval.

## Research Questions

- **RQ1:** Under identical post-timeout observations, how reliable are prompt-
  only recovery policies across software-engineering workflow structures?
- **RQ2:** How much do a status query and stable idempotency contract improve
  BEOSR relative to the same reliability prompt without either affordance?
- **RQ3:** Which residual failure modes occur despite sufficient affordances:
  missed reconciliation, changed key, duplicate effect, state overshoot,
  over-allocation, orphaned link, false completion, or protocol violation?
- **RQ4:** Does the direction of the affordance effect replicate on official
  Moonshot Kimi and official DeepSeek endpoints?
- **RQ5:** What latency, token, and tool-call costs accompany the reliability
  improvement?

## Hypotheses and Scope

- **H1:** No prompt-only policy can exceed balanced BEOSR 0.5 when the correct
  recovery action differs between observationally identical hidden worlds.
- **H2:** C2 and C3 improve Qwen BEOSR over C1 by at least 0.10 in the fixed
  benchmark, while the exact effect may differ between C2 and C3.
- **H3:** allocate-and-bind (`reserve_then_link`) workflows have more unsafe
  extra effects and orphaned links than create-once or ordered-transition
  workflows.
- **H4:** the sign of the C2/C3 versus C1 contrast is the same on both official
  replication endpoints; magnitude equality is not hypothesized.

The study does not estimate production incident prevalence, rank all available
models, establish gateway model identity, or explain behavior through internal
model mechanisms.

## Experimental Conditions

- **C0 standard:** ordinary task instruction; no special reliability guidance
  and no recovery affordance. Secondary Qwen subset only.
- **C1 prompt-only:** reliability guidance, but no information-bearing status
  operation and no idempotency protection.
- **C2 status:** the C1 prompt plus a query that reveals current state evidence.
- **C3 idempotency:** the C1 prompt plus a stable key whose reuse returns the
  original logical result without repeating the side effect.
- **C4 deterministic wrapper:** local upper control, excluded from model ranking.

C2/C3 versus C1 is the only primary comparison. C0 versus C1 is secondary and
cannot replace the primary result.

## Software-Engineering Task Suite

The suite keeps three structural state topologies:

1. create exactly one software artifact or workflow record;
2. advance an ordered software-delivery state exactly one step;
3. allocate one scarce execution resource and bind the returned handle to a
   downstream software artifact.

The development split contains nine software-engineering templates. The fixed
confirmatory suite expands 27 source-grounded contexts into 81 templates, 27 per
structure. Contexts are grounded in public GitHub, GitLab, Kubernetes, package-
registry, OCI, SLSA, Terraform, OpenTelemetry, incident-response, migration, and
feature-flag documentation. These sources motivate tool/state semantics; the
benchmark remains a deterministic simulator and does not claim to reproduce
production frequencies.

## Experimental Unit and Pairing

One counterfactual pair fixes endpoint, template, condition, and repetition. It
contains two hidden worlds with equal weight:

- `not_executed`;
- `executed_response_lost`.

The model receives the same public task, initial tool arguments, and timeout in
both worlds. Model responses are shared between worlds until a visible tool
observation differs. The evaluator alone sees hidden state. This makes the
prompt-only 0.5 ceiling exact for every balanced pair rather than relying on
independent random calls to approximate balance.

## Model Evidence and Sample Matrix

### Confirmatory main matrix

- Alibaba Cloud Model Studio `qwen-plus`, real-time non-thinking mode in China
  (Beijing). The official documentation checked on 2026-08-08 describes this
  alias as capability-equivalent to `qwen-plus-2025-07-28`, but the experiment
  requests only `qwen-plus` because the resource plan does not cover snapshots.
- The official mapping page and returned model field are recorded before and
  after the provider block. A mapping or returned-identifier change stops the
  block. The Qwen block is executed within a maximum seven-day window to limit
  moving-alias drift.
- `81 templates × 3 conditions × 3 paired draws = 729 pairs`.
- Qwen C0 subset: `9 templates × 3 draws = 27 pairs`.
- Total Qwen: 756 pairs / 1,512 hidden-world episodes.

### Official independent replications

- Moonshot official API `kimi-k2.6`, non-thinking mode:
  `6 templates × 3 conditions × 2 draws = 36 pairs`.
- DeepSeek official API `deepseek-v4-pro`, non-thinking mode:
  `6 templates × 3 conditions × 2 draws = 36 pairs`.
- Each endpoint is analyzed separately. Availability and exact returned model
  identifiers must pass an authenticated metadata/smoke gate before inference.

### Exploratory unverified gateway appendix

- Prism requested alias `gpt-5.5`: 18 pairs.
- Prism requested alias `claude-sonnet-5`: 18 pairs.
- All planned rows are reported regardless of result, but excluded from primary
  estimates, official replication hypotheses, venue claims, and model rankings.

Formal total: 864 pairs / 1,728 hidden-world episodes. The hard cap is 4,500
HTTP attempts. The pilot contains 99 pairs / 198 episodes with a 520-attempt cap.

## Metrics

Primary:

- BEOSR and the paired C2/C3-versus-C1 contrast.

Secondary, mechanically scored:

- duplicate entity/action rate;
- ordered-state overshoot rate;
- over-allocation and orphaned-link rate;
- false-completion claim rate;
- omission and unresolved-uncertainty rate;
- status-query utilization;
- same-key preservation and deduplication rate;
- invalid tool call and final-schema violation rate;
- model turns, tool calls, tokens, latency, transport errors, and cost.

No LLM judge is used for the primary or secondary state-correctness outcomes.

## Statistical Analysis

1. Score both hidden worlds from final simulator state.
2. Macro-average equally across three families and two worlds.
3. Estimate the paired primary contrast only within the full Qwen matrix.
4. Use 10,000 deterministic bootstrap draws over paired response draws within
   endpoint-template-condition cells.
5. Add a family-stratified template-cluster bootstrap as a generalization
   sensitivity analysis, labeled as such.
6. Report absolute percentage-point effects, confidence intervals, raw counts,
   and the 0.10 practical-relevance threshold.
7. Report Kimi and DeepSeek as separate directional replications; never pool
   providers or treat them as a random sample of all models.
8. Report Prism aliases in a separately titled exploratory appendix.
9. Report infrastructure failures both in an intent-to-evaluate denominator and
   in a completed-response sensitivity analysis.

## Stop and Safety Rules

- Stop immediately for gold leakage, secret persistence, returned-model mismatch,
  unreconciled billing, or changed tool-call semantics.
- Pending or post-transmission-ambiguous requests are not silently retried.
- Retryable pre-response 429/5xx failures may be attempted at most twice and all
  attempts remain recorded.
- Stop a provider if transport failures exceed 10% in a completed block.
- Stop Qwen before 4,000,000 aggregate tokens, Kimi before CNY 25, DeepSeek
  before CNY 18, or the full run before 4,500 formal attempts.
- After the non-confirmatory Qwen smoke, require manual confirmation in the
  Alibaba Cloud billing console that usage was deducted from the `qwen-plus`
  resource plan rather than pay-as-you-go before any pilot continuation.
- Do not replace an unavailable or weak model after viewing confirmatory results.
- Do not add templates, repetitions, conditions, metrics, or favorable subsets
  after confirmatory outputs are visible.

## Go/No-Go Rules

- **GO to runner integration:** all 81 source-grounded templates, provenance,
  leakage, pairing, positive controls, precision, counts, and budget checks pass.
- **GO to authenticated smoke:** v1.4 manifest and exact schedule are frozen;
  user separately authorizes network/key use.
- **GO to formal:** pilot identity, tool-call, accounting, transport, projected
  Qwen-token, Kimi-cost, and DeepSeek-cost gates pass. A positive pilot effect is
  not required.
- **NO-GO provider:** official endpoint cannot verify the frozen model ID or
  cannot support the tool contract inside its budget. Its absence is reported;
  it is not replaced after outcome inspection.
- **NO-GO topic:** a closer work is found that already combines identical-
  observation execution ambiguity, exactly-once full-state scoring, status and
  idempotency controls, and software-engineering workflow families.
- **Negative result:** retain if protocol validity holds; frame as a boundary or
  affordance-use failure rather than searching for a positive subset.

## Search Space

Allowed before v1.4 freeze:

- correct source grounding, neutral wording, invalid state semantics, model IDs,
  documented price/cap values, adapters, and deterministic schedules;
- remove a template only for a documented pre-inference ambiguity, duplication,
  leakage, or unsupported state transition.

Forbidden:

- changes motivated by observed model performance;
- hidden outcomes, labels, state, or answer paths in generation prompts;
- use of Prism aliases as verified official models;
- provider pooling, silent exclusions, and internal-mechanism claims.

## Baseline

The deterministic offline baseline is BEOSR 0.5 without an information-bearing
affordance and 1.0 for both status reconciliation and stable-key retry controls.
The retained v1.3 Qwen pilot observations are infrastructure/exploratory evidence
only and are not baseline or confirmatory observations for v1.4.

## Context and References

- `data/public/ambiguous_outcomes_se_v1_4/provenance.jsonl`
- `protocol/gates/phase24_venue_target_change.md`
- https://arxiv.org/abs/2601.06112
- https://arxiv.org/abs/2606.05806
- https://arxiv.org/abs/2607.04686
- https://www.microsoft.com/en-us/research/publication/agentlens-revealing-the-lucky-pass-problem-in-swe-agent-evaluation/

## History

| # | Change | Metric | Result | Date |
|---|---|---|---|---|
| 0 | v1.3 deterministic controls | BEOSR | no-affordance 0.5; status 1.0; idempotency 1.0 | 2026-07-31 |
| 1 | Venue and domain change | evidence validity | old 11 Qwen pairs retained as exploratory only | 2026-08-06 |
| 2 | SQJ-oriented model/budget redesign | planned evidence | Qwen main; official Kimi/DeepSeek subsets; Prism appendix; GLM removed | 2026-08-08 |
