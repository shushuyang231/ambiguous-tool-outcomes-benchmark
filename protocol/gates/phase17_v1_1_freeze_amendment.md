# Phase 17 gate: protocol v1.1 Kimi wire-format amendment

Run date: 2026-07-31  
Decision at run time: **PASS - OFFLINE LIVE-RUNNER INTEGRATION**  
Current status: **superseded before any API call by protocol v1.2**  
Formal model API calls: **0**

Protocol v1.1 preserved Kimi `reasoning_content` in subsequent thinking-model
tool turns and froze the live request ledger. It passed 56 tests. Its manifest
SHA-256 was
`63f2ddf33a7c94b719a7601ce1f41adc902c0d30cf99ff6f38f9096871c1ca50`.

While implementing the pilot gate, the planned five-repeat binary ICC stopping
rule was found to confound stable endpoint-template heterogeneity with temporal
API dependence. No account had been authenticated and no model output had been
observed. Protocol v1.2 therefore keeps the fixed repetitions and the ICC=0.10
planning stress scenario but removes empirical ICC as a GO/NO-GO rule.

