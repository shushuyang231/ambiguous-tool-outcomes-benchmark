# Verified reference ledger

Checked: 2026-08-11

Only sources opened and inspected during the novelty audit are allowed in
`draft_v0_1.md`. The notes below state the limited claim each source supports.

| Key | Source | Supported use | Primary link |
|---|---|---|---|
| `mansoor2026verified` | Mansoor, Phadke, Rana. *Verified Tool Calls Improve LLM Agent Reliability Under Non-Atomic Failures.* | Closest work: wrapper-side postcondition verification, verify-before-retry, and idempotency under non-atomic failures; two tasks and one model | https://arxiv.org/abs/2608.02645 |
| `anonymous2026failing` | *Failing Tools: Benchmarking LLM Agent Recovery Under Runtime Tool Failures.* Anonymous ACL ARR submission. | Broad runtime-failure benchmark with 218 stateful scenarios and trajectory-level recovery criteria | https://openreview.net/forum?id=j7YsSnA64D |
| `sigdel2026toolmisuse` | Sigdel and Baral. *ToolMisuseBench.* | Deterministic offline tool misuse/recovery benchmark with 6,800 tasks | https://arxiv.org/abs/2604.01508 |
| `mazumder2026agentcheck` | Mazumder and Lia. *AgentCheck.* | Reproduce-intervene-mitigate workbench with 12 injected fault types | https://arxiv.org/abs/2607.11098 |
| `pysklo2026agentdiff` | Pysklo, Zhuravel, Watson. *Agent-Diff.* | State-diff outcome contracts for enterprise API tasks | https://arxiv.org/abs/2602.11224 |
| `fan2026agentprocess` | Fan et al. *AgentProcessBench.* | Step-level process evaluation for realistic tool trajectories | https://arxiv.org/abs/2603.14465 |
| `liu2026toolgate` | Liu et al. *ToolGate.* | Hoare-style pre/postcondition contracts and verified symbolic state evolution | https://arxiv.org/abs/2601.04688 |
| `mohammadi2026atomix` | Mohammadi et al. *Atomix.* | Runtime transaction, progress frontier, delayed commit, and compensation mechanisms | https://arxiv.org/abs/2602.14849 |
| `geng2025alas` | Geng and Chang. *ALAS.* | Transactional workflow IR with retries, timeouts, idempotency, compensation, and localized repair | https://arxiv.org/abs/2511.03094 |
| `vuddanti2026recoverability` | Vuddanti and Chittiprolu. *Recoverability Has a Law.* | Expected Recovery Regret for stochastic tool-execution noise; adjacent formal recovery work | https://arxiv.org/abs/2601.22352 |
| `helland2012idempotence` | Helland. *Idempotence Is Not a Medical Condition.* | Distributed-systems motivation: messages may be retried and identity enables safe handling | https://doi.org/10.1145/2160718.2160734 |
| `yao2023react` | Yao et al. *ReAct.* | Canonical interleaving of reasoning, action, and observation | https://arxiv.org/abs/2210.03629 |
| `li2023apibank` | Li et al. *API-Bank.* | Early benchmark of tool-augmented dialogue, including 73 APIs, 314 dialogues, and 753 API calls | https://aclanthology.org/2023.emnlp-main.187/ |
| `yao2024taubench` | Yao et al. *tau-bench.* | Dynamic tool-agent-user interaction with final database-state evaluation and repeated-run reliability | https://arxiv.org/abs/2406.12045 |
| `lu2024toolsandbox` | Lu et al. *ToolSandbox.* | Stateful conversational tool-use evaluation with state dependencies, milestones, and minefields | https://arxiv.org/abs/2408.04682 |
| `qin2024toolllm` | Qin et al. *ToolLLM.* | Large-scale real-world API-use benchmark and training corpus | https://proceedings.iclr.cc/paper_files/paper/2024/file/28e50ee5b72e90b50e7196fde8ea260e-Paper-Conference.pdf |
| `patil2023gorilla` | Patil et al. *Gorilla.* | Large-scale API retrieval/calling and documentation-aware evaluation | https://arxiv.org/abs/2305.15334 |
| `ruan2024toolemu` | Ruan et al. *ToolEmu.* | Safety evaluation in an LM-emulated tool sandbox with high-stakes cases | https://arxiv.org/abs/2309.15817 |
| `liu2024agentbench` | Liu et al. *AgentBench.* | Multi-environment evaluation of LLMs as agents | https://arxiv.org/abs/2308.03688 |
| `ma2024agentboard` | Ma et al. *AgentBoard.* | Fine-grained progress and multi-turn agent evaluation | https://arxiv.org/abs/2401.13178 |
| `jimenez2024swebench` | Jimenez et al. *SWE-bench.* | Public, execution-based software-engineering benchmark using real GitHub issues | https://arxiv.org/abs/2310.06770 |
| `yan2025bfcl` | Yan. *Berkeley Function Calling Leaderboard technical report.* | Function-calling evaluation evolving toward multi-turn agentic evaluation | https://www2.eecs.berkeley.edu/Pubs/TechRpts/2025/EECS-2025-184.html |
| `liu2026reflectool` | Liu et al. *ReflecTool-Bench.* | Evaluation of agent self-reflection during tool use | https://aclanthology.org/2026.findings-acl.86/ |
| `li2026complexmcp` | Li et al. *ComplexMCP.* | Recent stateful multi-tool benchmark with dynamic failures; important nearest-neighbor check, but not a paired identical-timeout design | https://arxiv.org/abs/2605.10787 |
| `helland2007life` | Helland. *Life beyond Distributed Transactions.* | Distributed-systems motivation for workflow state, retries, and application-level consistency | https://www.cidrdb.org/cidr2007/papers/cidr07p15.pdf |
| `helland2009quicksand` | Helland and Campbell. *Building on Quicksand.* | Uncertain distributed outcomes and application design without global transactions | https://arxiv.org/abs/0909.1788 |
| `garciamolina1987sagas` | Garcia-Molina and Salem. *Sagas.* | Classical long-lived transaction decomposition and compensation | https://doi.org/10.1145/38714.38742 |
| `gupta2026reliabilitybench` | Gupta. *ReliabilityBench.* | Repeated-run consistency, perturbation robustness, tool/API fault injection, and end-state equivalence | https://arxiv.org/abs/2601.06112 |
| `dhatri2026traceroot` | Dhatri C and Tadisetty Sai Yashwanth. *Executable Ground Truth / TraceRoot.* | Deterministic end-to-end reproducer for microservice incident remediation; adjacent executable-scoring work | https://openreview.net/pdf?id=pnZLtFQCzH |
| `github2026issues` | GitHub. *REST API endpoints for issues.* | Official documentation grounding a side-effecting software-workflow create operation and observable resource state | https://docs.github.com/en/rest/issues/issues |
| `kubernetes2026persistent` | Kubernetes Authors. *Persistent Volumes.* | Official lifecycle/status and reserve--bind semantics for a software infrastructure resource | https://kubernetes.io/docs/concepts/storage/persistent-volumes/ |
| `stripe2026idempotent` | Stripe. *Idempotent requests.* | Official stable-key retry semantics for mutating API requests | https://docs.stripe.com/api/idempotent_requests |
| `aws2026ec2idempotency` | Amazon Web Services. *Ensuring idempotency in Amazon EC2 API requests.* | Official client-token semantics for safely retrying ambiguous resource mutations | https://docs.aws.amazon.com/ec2/latest/devguide/ec2-api-idempotency.html |

## Deliberately excluded from the first draft

- Blog posts and Reddit discussions found during broad web search.
- Any paper known only from another paper's reference list but not opened.
- Venue-fee and CCF-status claims; those are tracked in the separate dated
  `sqj_submission/venue_policy_audit_2026-08-11.md` and do not belong in the
  scientific related-work section.
