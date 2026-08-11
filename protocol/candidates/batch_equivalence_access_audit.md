# Candidate audit: real-time versus Batch evaluation equivalence

Date opened: 2026-07-31  
Date closed: 2026-07-31  
Final status: **REJECTED AS A STAND-ALONE TMLR TOPIC - NO API CALLS**

## Provisional research question

For the same official provider, model ID, task, prompt, and documented decoding
configuration, is binary task accuracy from real-time inference practically
equivalent to accuracy from the provider's Batch service?

The intended paper-level question was whether serving mode is an ignorable
detail in API-based LLM evaluation. It was not intended as a speed or price
leaderboard.

## Access and budget findings

### Kimi official API

- Proposed model: `kimi-k2.6`.
- Official real-time and Batch APIs are documented.
- Batch price is 60% of the real-time price.
- Real-time list price at the time of the audit: USD 0.95/M uncached input
  tokens and USD 4.00/M output tokens.
- Batch requests cannot freely modify temperature, top-p, `n`, or penalties.
- Console Batch access is documented as Tier1+, while the API guide did not
  make Tier0 eligibility unambiguous.

Official sources:

- https://platform.kimi.ai/docs/guide/use-batch-api
- https://platform.kimi.ai/docs/pricing/batch
- https://platform.kimi.ai/docs/pricing/chat-k26
- https://platform.kimi.ai/docs/pricing/limits

### Alibaba Cloud Model Studio official API

- The researcher approved use of the China (Beijing) official API on
  2026-07-31.
- The researcher reports a large existing Qwen API allowance and additional
  promotional quota for other domestic models.
- Proposed snapshot at audit time: `qwen3.7-flash-2026-07-15`.
- China (Beijing) deployment documents both real-time and file-based Batch.
- Batch input and output tokens cost 50% of real-time inference.
- Thinking would have to be disabled explicitly and identically in both modes.
- Projected token charges were below CNY 1 for the Qwen portion of the planned
  experiment, excluding account or quota eligibility details.

Official sources:

- https://help.aliyun.com/en/model-studio/batch-inference
- https://help.aliyun.com/en/model-studio/model-pricing

### Gemini rejection

Google's current available-region list did not include mainland China or Hong
Kong, and its terms restricted Gemini API access to available regions. Google
AI Pro is not Gemini API credit. Gemini was therefore rejected as a main
provider; circumvention was not considered.

Official sources:

- https://ai.google.dev/gemini-api/docs/available-regions
- https://ai.google.dev/gemini-api/terms

## Preliminary power calculation (superseded planning only)

The proposed primary outcome was paired binary correctness. Let `q` be the
probability that the two modes disagree on a task. For a symmetric equivalence
margin `m`, two one-sided alpha of 0.05, target power 0.80, and true mode
difference zero, the planning approximation was:

`N = ceil(q * (z_0.95 + z_0.90)^2 / m^2)`

For `m = 0.05`:

| Assumed discordance q | Unique tasks per provider | Approx. calls with 20% repeat subset |
|---:|---:|---:|
| 0.10 | 343 | 1,647 |
| 0.15 | 514 | 2,468 |
| 0.20 | 686 | 3,293 |
| 0.30 | 1,028 | 4,935 |
| 0.40 | 1,371 | 6,581 |

Calls were calculated as `2 providers x 2 modes x N x 1.2`. Repeated calls
would not increase the number of independent tasks in the main equivalence
test.

## Preliminary cost scenario (superseded planning only)

Assumptions:

- 1,028 unique tasks per provider;
- 450 input tokens and 80 output tokens per request;
- a 20% repeat subset;
- thinking disabled;
- CNY 7.20 per USD for budgeting only.

Projected consumption charges:

- Kimi: about CNY 10.6;
- Qwen: about CNY 0.3;
- total: about CNY 10.9;
- with 30% contingency: about CNY 14.2.

The low cost made the experiment feasible, but feasibility did not rescue the
research contribution.

## Final decision

The topic failed the novelty-and-interest gate before protocol freeze. No
official model API was called.

Reasons:

1. Hosted-API nondeterminism and its effect on benchmark accuracy have already
   been studied directly across multiple API models, tasks, and repetitions.
2. Batch-size-dependent numerical nondeterminism and dynamic batching are
   already established research problems, including methods intended to make
   inference batch-invariant.
3. Benchmark-score uncertainty under repeated API evaluation and provider
   differences have already been quantified.
4. A direct real-time-versus-Batch comparison might be a new treatment label,
   but with black-box commercial endpoints it would not identify whether a
   difference came from internal batch shape, ordinary stochasticity, model
   drift, routing, load, or undocumented deployment changes.
5. A two-provider snapshot would mainly be a time-bound vendor audit. That is
   useful engineering evidence but is unlikely to provide the generalizable
   insight needed for a stand-alone TMLR paper.
6. If equivalence were found, it would not prove the two services use identical
   weights or inference paths. If non-equivalence were found, it would not
   identify the mechanism.

The detailed literature and claim audit is recorded in
`protocol/gates/phase4_batch_equivalence_novelty_gate.md`.

## Prohibited continuation

Do not:

- freeze this candidate;
- create provider credentials specifically for this candidate;
- submit real-time or Batch jobs for this candidate;
- present provider aliases as verified model identities;
- reinterpret a non-significant difference as evidence of equivalence;
- revive the candidate merely by adding more Qwen calls or more model names.
