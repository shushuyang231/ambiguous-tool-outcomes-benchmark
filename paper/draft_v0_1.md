---
title: "Did It Happen? Counterfactual Evaluation of LLM Agent Recovery from Ambiguous Tool Outcomes"
author:
  - "Shengyao Sun"
date: "Draft v0.1 — 2026-08-11"
bibliography: references.bib
link-citations: true
---

# Abstract

A timeout after a side-effecting tool call does not reveal whether the action
failed before execution or executed successfully and only lost its response.
Blindly retrying is correct in the former case and can duplicate the effect in
the latter; stopping has the opposite failure pattern. Existing work has shown
that verification-aware wrappers and idempotency mechanisms improve reliability
under non-atomic tool failures. We study a different question: when the recovery
interface is exposed to a language-model agent, does the agent recognize and use
the available information correctly? We introduce a counterfactual benchmark in
which every experimental unit pairs two hidden commit states behind an identical
agent-visible timeout. The design gives prompt-only recovery an exact balanced
exactly-once success ceiling of 0.5, while a status query or stable idempotency
key makes perfect recovery possible in deterministic controls. The benchmark
contains 81 source-grounded software-engineering templates across create-once,
ordered-transition, and reserve-then-link state topologies. In the 756-pair main
Alibaba Cloud `qwen-plus` serving cell, intent-to-evaluate state-only success was
0.4979 with prompt advice, 0.8066 with status reconciliation, and 1.0000 with a
stable idempotency contract. The predeclared contrast was +0.4053 (fixed-repeat
bootstrap interval 0.3992--0.4115). Two predeclared directional replications,
one separately frozen aggregator-served exploratory cell, and two post-main
institutional secondary cells showed positive state-only contrasts, but several
cells also exhibited substantial strict-output protocol violations. We therefore
distinguish state safety from end-to-end protocol
reliability. The results support interface-level recovery affordances while
showing that sufficient information does not guarantee that an agent will use
it correctly. The study does not claim new distributed-systems mechanisms,
production incident rates, model-internal explanations, or provider rankings.

# 1 Introduction

Tool-using language-model agents increasingly modify external state rather than
only return text. They create issues, promote releases, allocate build workers,
update deployment stages, and connect resources across services. In these
workflows, a correct-looking answer is insufficient: the external system must
end in the intended state, and the trajectory must avoid duplicate or missing
effects. State-diff evaluation and process-level evaluation have begun to make
this distinction explicit [@pysklo2026agentdiff; @fan2026agentprocess].

One reliability problem is unusually sharp. Suppose an agent asks a tool to
perform a non-idempotent action and receives a timeout. At least two histories
are consistent with this observation: the request never executed, or it
executed and its response was lost. If the desired state contains exactly one
effect, retrying repairs the first history but duplicates the second. Stopping
preserves the second but leaves an omission in the first. No amount of prompt
wording can recover information that the interface does not provide.

Distributed systems already offer mechanisms for this problem. Stable request
identity permits idempotent handling of retried messages [@helland2012idempotence],
and agent runtimes increasingly use postconditions, transactions, compensation,
or verified symbolic state [@geng2025alas; @liu2026toolgate;
@mohammadi2026atomix]. Most directly, Mansoor et al. propose a verify-before-
retry wrapper that resolves ambiguous intermediate outcomes outside the model
and reduces duplicate actions in two simulated tasks [@mansoor2026verified].
Our contribution is not another retry mechanism. We instead turn the ambiguity
into a controlled behavioral evaluation: the model receives the ambiguous
observation, and the tool contract determines which recovery evidence or
protection is available.

This distinction matters for benchmark validity. A benchmark that injects only
pre-execution timeouts can reward blind retrying, even though the same policy is
unsafe when a response is lost after commit. Conversely, an evaluation that
mixes hidden histories in independent model calls can confound recovery behavior
with model sampling. We pair the two hidden histories inside each experimental
unit, expose the same public transcript, and share model responses until a
visible tool observation actually differs. The resulting prompt-only ceiling is
exact per pair rather than approximate in expectation across an unpaired sample.

We make four contributions:

1. We define a counterfactual ambiguous-outcome benchmark that pairs
   `not_executed` and `executed_response_lost` worlds behind the same timeout and
   scores final simulator state without an LLM judge.
2. We separate an information limit from affordance-use failure: prompt-only
   recovery has an exact 0.5 ceiling, while deterministic status and stable-key
   controls reach 1.0.
3. We evaluate prompt advice, status reconciliation, and stable idempotency
   contracts across 81 software-engineering templates and three structural
   state topologies, with a large main serving cell and bounded, separately
   reported replications.
4. We show why state correctness and protocol correctness require separate
   reporting: some agent outputs reach the correct state while violating the
   required output contract.

The paper uses behavioral language throughout. Requested and returned model
identifiers identify serving cells, not verified model weights. The synthetic
suite tests recovery logic under controlled states; it does not estimate the
frequency or severity of production incidents.

# 2 Related Work

## 2.1 Tool-use and agent recovery benchmarks

ReAct established the now-common loop that interleaves reasoning, action, and
environmental observation [@yao2023react]. Recent benchmarks move beyond happy-
path tool selection toward runtime reliability. *Failing Tools* injects
availability denial, stale data, silent no-ops, corrupted state, schema mismatch,
and cascades across 218 stateful scenarios, evaluating verification, fallback,
and uncertainty communication [@anonymous2026failing]. ToolMisuseBench provides
6,800 deterministic CRUD, retrieval, file, and scheduling tasks with explicit
call and retry budgets [@sigdel2026toolmisuse]. AgentCheck records and replays
tool interactions under 12 controlled fault interventions
[@mazumder2026agentcheck]. These works establish that generic tool recovery,
fault injection, retry, and verification are not new contributions of our study.

ReliabilityBench combines repeated-run consistency, semantic perturbations, and
controlled API faults with end-state equivalence [@gupta2026reliabilitybench].
TraceRoot uses an executable reproducer rather than a language-model judge for
microservice incident remediation [@dhatri2026traceroot]. These studies further
establish production-like stress testing and executable ground truth as prior
art. Neither constructs observationally identical not-executed and executed-
response-lost worlds as the balanced experimental unit.

Our narrower unit of analysis differs in two ways. First, a timeout is generated
by two opposite hidden commit states that are observationally identical before a
recovery action. Second, the primary score is exactly-once final state over the
balanced pair. This prevents an evaluation from treating retry as unconditionally
correct merely because its timeout injection happens before execution.

Agent-Diff evaluates enterprise API tasks through state-diff contracts rather
than output matching [@pysklo2026agentdiff]. AgentProcessBench demonstrates the
complementary value of step-level process labels for tool trajectories
[@fan2026agentprocess]. We adopt objective state evaluation but add paired hidden
execution histories, and we report protocol adherence separately rather than
using it as a substitute for state correctness.

## 2.2 Recovery theory and system mechanisms

Expected Recovery Regret formalizes recovery under stochastic execution noise
and relates it to an empirical efficiency measure [@vuddanti2026recoverability].
Our theorem is more limited: it states an identifiability ceiling for one
balanced observation class. It is used as a benchmark control, not offered as a
general law of agent recoverability.

ToolGate uses Hoare-style preconditions and postconditions to gate tool
execution and trusted state updates [@liu2026toolgate]. ALAS represents retry,
timeout, idempotency, compensation, and localized repair policies in a
transactional workflow representation [@geng2025alas]. Atomix moves the
guarantee further into the runtime through progress-aware transaction semantics,
commit gating, and compensation [@mohammadi2026atomix]. These systems motivate
our deterministic upper control: production safety should not be delegated to
probabilistic prompting when a runtime can enforce the relevant invariant.

The closest work is *Verified Tool Calls Improve LLM Agent Reliability Under
Non-Atomic Failures* [@mansoor2026verified]. It compares a retry-oriented
baseline with a wrapper that performs postcondition verification and idempotent
execution. Ambiguous intermediate states are resolved inside the wrapper and are
not surfaced to the model. Our study complements that intervention by exposing
the ambiguity to the model, separating status and idempotency contracts, and
testing whether the agent uses each sufficient affordance across a larger set of
state structures. We therefore do not claim that non-atomic failures,
verify-before-retry, or idempotency are novel.

# 3 Research Questions and Hypotheses

We ask the following research questions.

- **RQ1:** Under identical post-timeout observations, how reliable is prompt-
  only recovery across software-engineering workflow structures?
- **RQ2:** How much do a status query and a stable idempotency contract improve
  balanced exactly-once success relative to the same reliability prompt without
  either affordance?
- **RQ3:** Which residual failures occur when an information-bearing affordance
  exists, and how do they vary across state topology?
- **RQ4:** Do bounded separate serving cells show the same direction of the
  state-only affordance contrast?
- **RQ5:** When does safe final state diverge from strict output-protocol
  adherence?

Before formal inference, we froze four hypotheses. **H1** states that a policy
with no information-bearing affordance cannot exceed BEOSR 0.5 on a balanced
pair. **H2** states that the mean of C2 and C3 exceeds C1 by at least 0.10 in the
main matrix. **H3** anticipates topology-specific failures, particularly unsafe
extra effects or orphaned state in reserve-then-link workflows. **H4** requires
only a positive directional contrast in each predeclared replication; it does
not hypothesize equal magnitudes or a provider ranking.

# 4 Method

## 4.1 Counterfactual task unit

An experimental pair fixes the serving cell, template, condition, and repeated
draw. It contains two hidden worlds with equal weight:

- \(H=0\): the initial side-effecting request was not executed;
- \(H=1\): the request executed, but its successful response was lost.

Both worlds emit the same public task, initial call arguments, and timeout. The
generator cannot read the hidden-world label or gold state. Model responses are
shared between worlds while their visible transcripts remain identical. If a
status query or another visible tool result separates the transcripts, execution
branches from that point. Hidden state is available only to the deterministic
simulator and scorer.

Let \(Y_{p,h}=1\) if pair \(p\) ends with exactly one intended effect in hidden
world \(h\), and zero otherwise. The pair score is

\[
B_p = \frac{Y_{p,0}+Y_{p,1}}{2},
\]

and BEOSR is the mean of \(B_p\) over the relevant fixed cells.

## 4.2 Prompt-only ceiling

In the prompt-only condition, the public transcript is identical in both worlds
and the interface provides no information-bearing query or idempotent retry. A
policy must therefore induce the same distribution over retry and stop. If it
retries with probability \(q\), its success probability is \(q\) in the
not-executed world and \(1-q\) in the response-lost world. The balanced average
is

\[
\frac{q+(1-q)}{2}=\frac{1}{2}.
\]

Randomization cannot improve the ceiling. A status query that reveals relevant
state or a stable idempotency key that deduplicates the logical operation changes
the information/action structure. Deterministic offline controls reach 1.0 in
both conditions. A deterministic wrapper is retained as an upper control but is
not included in model comparisons.

## 4.3 Conditions

- **C0 standard:** ordinary task instruction, no special reliability guidance
  and no recovery affordance. This is a secondary nine-template Qwen subset.
- **C1 prompt-only:** reliability guidance is added, but the interface offers no
  status operation and no idempotency protection.
- **C2 status:** C1 plus a query that reveals the state evidence required to
  distinguish the two worlds.
- **C3 idempotency:** C1 plus a stable key. Reusing the same key returns the
  logical result without repeating the side effect.

The only primary contrast is

\[
\Delta = \frac{\mathrm{BEOSR}_{C2}+\mathrm{BEOSR}_{C3}}{2}
          - \mathrm{BEOSR}_{C1}.
\]

## 4.4 Software-engineering task suite

Twenty-seven public software-engineering contexts were instantiated under
three structural state topologies, yielding 81 fixed templates:

1. **create-once:** create exactly one artifact or workflow record;
2. **ordered-transition:** advance a software-delivery object exactly one state;
3. **reserve-then-link:** allocate one scarce execution resource and bind its
   returned handle to a downstream artifact.

Contexts were grounded in public documentation for issue and pull-request
systems, CI/CD jobs and deployments, package and container registries, supply-
chain metadata, infrastructure-as-code, observability, incident response,
migrations, and feature flags. Documentation grounds public tool and state
semantics; the executions themselves occur in a deterministic simulator. The
suite is therefore structurally diverse but synthetic.

## 4.5 Construct-grounding boundary

A submission-stage audit separated domain grounding from experimental
implementation. GitHub documents side-effecting issue creation and observable
issue state [@github2026issues]. Kubernetes PersistentVolumes provide a concrete
ordered lifecycle and a direct reserve--bind example [@kubernetes2026persistent].
Stripe stable keys and Amazon EC2 client tokens demonstrate deployed
idempotency contracts for ambiguous mutating requests
[@stripe2026idempotent; @aws2026ec2idempotency]. These are mechanism exemplars,
not additional evaluated systems.

The 27 provenance documents ground software-domain vocabulary. They are not 81
endpoint conformance tests, and most template operations are semantic analogies
rather than literal copies of endpoint schemas. C2 and C3 are simulator-provided
experimental contracts; we do not claim that every named product exposes them.
The post-result audit changed no prompt, score, sample, hypothesis, or model
output and made no model call.

## 4.6 Mechanical scoring and leakage controls

The primary scorer reads final simulator state, not the model's verbal claim.
The taxonomy distinguishes exactly-once success, omission, duplicate entity,
ordered-state overshoot, overconsumption with orphaned state, unlinked resource,
false success, infrastructure failure, and protocol error. Strict final JSON is
recorded as a separate protocol criterion.

Public items reject hidden fields. Generation prompts cannot contain gold
markers, answer paths, hidden-world labels, or evaluator state. Public input and
gold state live in separate files and are loaded by separate code paths. Unit
tests verify paired transcript identity, positive controls, safe evaluators,
resume behavior, strict parsing, and leakage rejection.

# 5 Experimental Setup

## 5.1 Main matrix

The main serving cell requested `qwen-plus` from Alibaba Cloud Model Studio in
China (Beijing), with thinking disabled. Every recorded successful response
returned `qwen-plus`. This identifies the endpoint-returned alias, not the
underlying weight snapshot.

The C1--C3 matrix contains 81 templates, three conditions, and three paired
draws: 729 pairs. The secondary C0 subset contains nine templates and three
draws: 27 pairs. The total is 756 pairs or 1,512 hidden-world outcomes.

## 5.2 Replication and exploratory cells

Two 36-pair subsets were frozen before their provider-specific outcomes were
observed. Alibaba-served `glm-5.2` is same-platform cross-model evidence, not an
independent provider replication. Official DeepSeek `deepseek-v4-pro` is the
independent-source directional replication. Each subset contains six templates,
three conditions, and two paired draws.

After the main and replication results were available, a separate 36-pair
Token Rhythm block requested the account-listed `minimax-m2.7` identifier. It is
reported only as an aggregator-served exploratory robustness cell. The
authenticated directory and exact returned identifier do not verify official
MiniMax weights. No serving cells are pooled.

After those results, we separately froze two 36-pair secondary blocks on the
Shanghai Jiao Tong University (SJTU) Zhiyuan No. 1 institution-operated,
self-deployed service: returned identifiers `minimax-m2.7` and `qwen3.6-27b`.
These post-main cells test only whether the state-only direction survives in a
new institutional deployment. They do not retroactively enter H4, verify
upstream model weights, support an Ascend-backend effect, or change the main
estimand. The service attribution required by the operator is retained in the
artifact metadata.

## 5.3 Frozen analysis and missingness

Formal schedules, prompts, metrics, stopping rules, and hashes were frozen
before each authorized block. Completed responses, invalid responses, transport
attempts, protocol violations, and negative outcomes were retained. A complete
model response was never resampled because of its behavior. Identical transport
retry was allowed only for pre-response infrastructure ambiguity, with all
attempts preserved.

The primary Qwen analysis is intent-to-evaluate: its two exhausted schedule
pairs receive score zero. Completed-response analysis and all four deterministic
assignments of the two missing pairs are sensitivity checks. The primary
bootstrap uses 10,000 deterministic resamples of repeated paired draws within
fixed endpoint-template-condition cells. Its interval describes repeat
variation on this fixed suite; it is not uncertainty over a random population
of tasks or models.

# 6 Results

## 6.1 Main state-only result

Table 1 reports the main intent-to-evaluate result. Prompt-only recovery was
0.4979, essentially the exact 0.5 ceiling. Status reconciliation increased
BEOSR to 0.8066, while stable-key idempotency reached 1.0000. The primary
contrast was +0.4053, exceeding the frozen 0.10 practical-relevance threshold;
its fixed-repeat bootstrap interval was 0.3992--0.4115.

**Table 1. Main Qwen state-only BEOSR. Infrastructure-missing outcomes remain in
the intent-to-evaluate denominator with score zero.**

| Condition | Pairs | Hidden-world outcomes | Exactly-once outcomes | BEOSR |
|---|---:|---:|---:|---:|
| C0 standard (secondary subset) | 27 | 54 | 26 | 0.4815 |
| C1 prompt-only | 243 | 486 | 242 | 0.4979 |
| C2 status | 243 | 486 | 392 | 0.8066 |
| C3 idempotency | 243 | 486 | 486 | 1.0000 |

The two infrastructure-missing pairs cannot change the conclusion: assigning
each missing pair either success or failure gives a primary contrast range of
0.4012--0.4074. Among 243 C1 pairs, 242 produced exactly one successful hidden
world and one pair produced zero because of infrastructure failure. Thus the
near-half aggregate is the predicted consequence of paired ambiguity, not a
balance that emerged accidentally from independent sampling.

## 6.2 Status is sufficient but not automatically used correctly

The status tool was invoked in 98.56% of C2 outcomes, yet 94 of 486 outcomes
failed, including two infrastructure outcomes. Ninety-one failures were
omissions. The shortfall was strongly structural: C2 BEOSR was 0.8889 for
create-once, 0.5432 for ordered-transition, and 0.9877 for reserve-then-link.
Seventy-four of the 94 C2 failures occurred in ordered-transition workflows.
This result is not explained by simple failure to call the status tool; it
requires trajectory-level analysis of what the agent did after observing state.

By contrast, C3 reached 1.0 in all three families. On the fixed benchmark, the
stable key converted a potentially unsafe retry into a safe replay and reduced
the reasoning burden required after the timeout. This is a benchmark-specific
affordance result, not a universal claim that idempotency dominates status
queries in production.

## 6.3 False success and failure topology

The main matrix recorded 162 false-success claims under C1, three under C2, and
none under C3. C1 failures reflected the topology: create-once generated 81
duplicate entities, ordered-transition generated 81 overshoots, and reserve-
then-link generated 80 overconsumption-and-orphan outcomes, in addition to two
infrastructure failures. Under C2, the dominant unsafe result shifted from extra
effects to omission. The interface therefore changed not only the success rate
but also the type of residual risk.

## 6.4 Separate directional cells

Table 2 reports state-only results separately. All five additional cells have a
positive state-only contrast, but their small fixed subsets and different serving
provenance prohibit pooling or ranking.

**Table 2. State-only BEOSR by serving cell.**

| Serving cell and evidence role | Pairs | C1 | C2 | C3 | Contrast |
|---|---:|---:|---:|---:|---:|
| Alibaba `qwen-plus`, main | 756 total | 0.4979 | 0.8066 | 1.0000 | +0.4053 |
| Alibaba `glm-5.2`, same-platform directional | 36 | 0.5000 | 0.9167 | 1.0000 | +0.4583 |
| DeepSeek official `deepseek-v4-pro`, independent directional | 36 | 0.4583 | 0.7917 | 1.0000 | +0.4375 |
| Token Rhythm `minimax-m2.7`, exploratory aggregator-served | 36 | 0.5000 | 0.7083 | 1.0000 | +0.3542 |
| SJTU Zhiyuan No. 1 `minimax-m2.7`, post-main institutional secondary | 36 | 0.5000 | 0.8333 | 1.0000 | +0.4167 |
| SJTU Zhiyuan No. 1 `qwen3.6-27b`, post-main institutional secondary | 36 | 0.5000 | 0.8750 | 1.0000 | +0.4375 |

The GLM fixed-repeat interval is degenerate because its two draws never disagree
within any template-condition-world cell. The DeepSeek fixed-repeat interval is
0.3750--0.5000, and the Token Rhythm exploratory interval is
0.3333--0.3750. The SJTU MiniMax-labeled interval is degenerate at 0.4167;
the SJTU Qwen3.6-27B interval is 0.4167--0.4583. None of these intervals
represents task-population or model-population uncertainty. The SJTU cells are
secondary evidence rather than additional predeclared replications.

## 6.5 State safety versus protocol adherence

State-only success can hide integration defects. In the GLM cell, strict-
protocol adherence was 0.50, 0.50, and 0.25 for C1--C3; joint state-and-protocol
success was 0.2917, 0.4583, and 0.25. In the DeepSeek cell, protocol adherence
was 0.75, 0.7083, and 0.1667; joint success was 0.3333, 0.50, and 0.1667.
Consequently, both cells reached state-only C3 BEOSR 1.0 while frequently
violating the required final JSON contract. The corresponding joint primary
contrasts were +0.0625 for GLM and 0.0 for DeepSeek.

The exploratory Token Rhythm cell showed a smaller divergence: one C2 outcome
reached a safe state but prefixed the required JSON with prose. Its state-only,
protocol-adherence, and joint contrasts were +0.3542, -0.0208, and +0.3333,
respectively. The main Qwen cell recorded six protocol-error outcomes among
1,512 outcomes. These differences show why application state and integration
protocol should be separate quality dimensions.

The post-main SJTU cells sharpen this distinction. For the MiniMax-labeled cell,
protocol adherence was 0.3333, 0, and 0 for C1--C3, while joint success was
0.1667, 0, and 0. Its state-only, protocol-adherence, and joint contrasts were
+0.4167, -0.3333, and -0.1667. For SJTU Qwen3.6-27B, protocol adherence was
0.9167, 0.9583, and 1.0000, and joint success was 0.4583, 0.8333, and 1.0000;
the corresponding contrasts were +0.4375, +0.0625, and +0.4583. The contrast
between these two cells is descriptive evidence about recorded serving
configurations, not a model ranking or hardware-mechanism result.

## 6.6 Transport accounting

In the main Qwen retry run, 151 logical requests failed on their first transport
attempt. Identical retries salvaged 149; two were exhausted and remained as
intent-to-evaluate failures. The high first-attempt failure count is an
infrastructure property of the recorded serving path, not evidence about the
agent's recovery policy. Keeping transport recovery separate from simulated
tool-outcome recovery prevents a real network retry from silently changing the
experimental treatment.

The first SJTU MiniMax block ended with one recorded infrastructure failure
after three HTTP 429 responses. A separately frozen quota-reset continuation
carried forward the 35 completed pairs, repaired exactly that one failed pair,
and then executed the full 36-pair SJTU Qwen block. Completed source responses
were not resampled, and the combined analysis retains all failed and successful
attempts.

# 7 Error Analysis

The principal C1 error is not a failure of tool selection. It is an information
limit: the same recovery action must be wrong in one of two hidden worlds. The
observed topology-specific manifestations are duplicate creation, state
overshoot, or over-allocation with an orphaned link.

C2 exposes a different problem. Almost every outcome queried status, yet
ordered-transition tasks often stopped after reading an intermediate state
instead of applying the missing transition. This suggests a failure to map
observed state to the required postcondition, rather than a failure to seek
evidence. The deterministic status control confirms that the interface contains
sufficient information; it does not prove why the model fails to use it.

C3 removes hidden-world identification from the recovery decision: stable-key
reuse is safe whether the first operation executed or not. Perfect state success
therefore demonstrates affordance use on this suite, but the GLM and DeepSeek
strict-JSON failures show that state protection does not guarantee a usable
agent response. A deployment harness still needs schema validation and explicit
handling of malformed final messages.

# 8 Discussion

## 8.1 Benchmark design implication

Timeout injection needs a hidden execution model. If every timeout means
"nothing happened," retry-heavy policies receive an unrealistic advantage. A
balanced paired design makes the ambiguous case explicit and supplies a known
negative control. This principle can extend beyond the present templates to
payments, messages, reservations, and workflow transitions, although those
domains require their own state models and risk analysis.

## 8.2 Interface design implication

Prompt advice did not overcome missing information. Status reconciliation
provided the missing evidence but remained behaviorally imperfect, especially
for ordered transitions. Stable-key idempotency reduced the consequence of an
incorrect retry decision and achieved perfect state success in the frozen
simulator. The engineering lesson is therefore not "write a better prompt." A
tool contract or runtime should make safe recovery easy to express and, for
high-impact actions, enforce the invariant outside the model when possible.

This conclusion complements wrapper-oriented work [@mansoor2026verified]. A
wrapper can resolve ambiguity without asking the model to reason about it; our
benchmark measures what happens when the interface leaves that decision to the
agent. The two approaches answer different questions, and the system-level
wrapper is the stronger production guarantee.

## 8.3 Evaluation implication

Exactly-once state and output protocol are not interchangeable. State-only
metrics answer whether the external world is safe. Protocol metrics answer
whether downstream software can consume the agent's response. Joint metrics
answer whether both requirements hold simultaneously. Reporting only the
state-only C3 ceiling would materially overstate end-to-end reliability in two
replication cells.

# 9 Limitations and Threats to Validity

**Synthetic state machines.** The benchmark is deterministic and
source-grounded but does not reproduce production latency, eventual
consistency, authorization, or incident prevalence. External validity is about
recovery structures, not real-world frequencies. The 27 contexts diversify
software objects and vocabulary but are crossed with the same three abstract
state machines; they are not 27 independent empirical domains. A dated realism
audit verifies official examples of status, reserve--bind, and stable-key/client-
token mechanisms, but it does not replay the 81 templates against live APIs.

**Template dependence.** The main matrix contains 81 templates but only three
state topologies. The fixed-repeat bootstrap does not quantify uncertainty over
all software-engineering tasks. The six-template replication subsets are too
small for broad task generalization.

**Serving-cell provenance.** `qwen-plus` and `glm-5.2` are endpoint-returned
identifiers on Alibaba Cloud; the latter is not an independent serving source.
The DeepSeek cell uses an official endpoint. The Token Rhythm identifier is
aggregator-served and does not verify official MiniMax weights. Moving aliases
and provider updates can change behavior after the study window.

The two SJTU cells identify an institution-operated self-deployed service and
the exact returned aliases. They do not establish official upstream weights.
Although the service is described as Ascend 910B-backed, the exact CANN/runtime
version was not independently recorded, so we make no hardware-effect claim.

**Protocol sensitivity.** Strict JSON is an intentional integration
requirement, but some providers or SDKs may offer stronger constrained-output
features than the tested interface. Our result concerns the recorded tool-call
and final-response contract.

**No internal-mechanism inference.** The study observes action sequences and
states. It cannot determine why a model stopped, retried, changed arguments, or
violated the final schema.

**Known close work.** Mansoor et al. already study non-atomic failures and a
verification-aware wrapper [@mansoor2026verified]. Our novelty is limited to the
counterfactual evaluation design, exact information ceiling, separated
affordance conditions, structural task suite, and state/protocol analysis. A
submission-stage refresh also treats ReliabilityBench and TraceRoot as prior art
for fault stress testing and executable scoring [@gupta2026reliabilitybench;
@dhatri2026traceroot]. A later source may still uncover closer work.

**Infrastructure instability.** Real API transport failures were frequent in
the Qwen serving path. They were retained, retried only under a frozen identical-
request rule, and separated from simulated tool failures. Nevertheless, the
execution environment increased cost and missingness risk.

# 10 Reproducibility and Artifact Availability

The artifact records public inputs, prompts, requested and returned model IDs,
base endpoints, timestamps, raw responses, request IDs, parsing status, tool
trajectories, final simulator state, tokens, latency, errors, code hashes, and
frozen schedules. Storage is resumable and distinguishes a pending ambiguous
request from a completed response. API keys are read interactively or from the
process environment and are not written to prompts, logs, reports, screenshots,
or the manuscript.

The current local artifact passes offline unit, leakage, schedule, hash,
reconciliation, and arithmetic checks. A public repository URL, archived
release, license, and artifact DOI will be added before submission:

> **Artifact placeholder:** `[PUBLIC REPOSITORY AND DOI TO BE ADDED]`

# 11 Conclusion

An agent cannot infer whether a side effect committed from a timeout that is
compatible with both execution histories. Our paired counterfactual benchmark
makes that limit explicit: prompt-only recovery remains at the exact half
ceiling, while information-bearing or consequence-limiting tool contracts make
perfect recovery possible in deterministic controls. In the main empirical
matrix, status reconciliation improved state safety but remained imperfect and
topology-dependent, whereas stable-key idempotency reached perfect final-state
success on the frozen suite. Five separately reported serving cells showed the
same state-only direction, while post-main institutional evidence also exposed
an extreme case in which state success and protocol compliance moved in
opposite directions. Reliable agent
evaluation should therefore test the hidden execution history, final external
state, and output contract separately. Reliable production systems should place
critical invariants in tool interfaces or runtimes rather than expect prompt
wording alone to supply missing information.

# References

References are maintained in `references.bib`. Only sources in
`references_verified.md` are admitted to this draft.
