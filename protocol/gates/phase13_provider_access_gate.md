# Phase 13 gate: official provider access and budget plan

Run date: 2026-07-31  
Decision: **PASS - BUILD SECRET-FREE ADAPTERS**  
Formal model API calls: **0**

## Mechanical result

- complete unit suite at this gate: 35 tests passed;
- formal episodes: 3,060, below the 3,200 cap;
- maximum HTTP attempts: 7,275, below the 8,000 cap;
- Qwen C0 subset: nine templates, three per family;
- official replication subset: six templates, two per family;
- pilot smoke subset: three development templates, one per family, selected
  by a fixed hash seed;
- Prism is excluded from confirmatory evidence;
- no key, authenticated request, network call, or model call was used.

The documented cost assumptions are conservative planning estimates, not a
billing guarantee: Qwen CNY 23.94, GLM CNY 6.536, Kimi CNY 14.964, and
DeepSeek USD 0.2993. Existing/promotional balances are used; automatic top-up
is forbidden. The optional extra DeepSeek CNY 30 remains unauthorized and is
not required by this design.

Machine-readable report: `runs/provider_access_probe/provider_access_report.json`.

## Limitation

Official documentation establishes the advertised endpoint and interface, not
that this particular account authenticates successfully or has the assumed
quota. That fact may be checked only in the separately authorized live smoke.

