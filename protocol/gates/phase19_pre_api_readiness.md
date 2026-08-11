# Phase 19 gate: final pre-API readiness

Run date: 2026-07-31  
Decision: **PASS - STOP BEFORE AUTHENTICATED SMOKE**  
Current status: **scientific result retained; execution commitment 1 superseded
before API use by execution commitment 2**  
Formal model API calls: **0**

## Authoritative commitments

- scientific protocol: `ambiguous-outcomes-v1.2`;
- protocol manifest SHA-256:
  `5d8efe5239da78665f796816bdd1aa5058d94dd1b9a0ebf572e1726a6c73e3ed`;
- execution commitment: `ambiguous-outcomes-v1.2-execution-1`;
- execution commitment SHA-256:
  `023bb1218265bb8361cd5de3674b01dde226481da6c7c5de0fdeb2f82f81ff4d`;
- pilot schedule: 180 counterfactual pairs / 360 outcomes, SHA-256
  `00744b14a447446b856da5f3d3fe581ddafc3b1b05cf1cd002d3999571d5333d`;
- formal schedule: 1,530 pairs / 3,060 outcomes, SHA-256
  `2ba85362a04de6339d2b6a074e4e49e822dd4945eb7edb9326d737341d4316cd`.

## Mechanical result

- 69 unit tests passed;
- full fake pilot: 180/180 pairs and 360/360 outcomes;
- fake HTTP attempts: 594, below the pilot cap of 900;
- full resume after completion: zero new fake HTTP attempts;
- fake primary Qwen contrast: 0.5 with deterministic 95% bootstrap interval
  [0.5, 0.5], as expected for the scripted controls;
- frozen pilot analysis, failure taxonomy, token/request reconciliation,
  run-order diagnostic, and metadata binding all passed;
- protocol freeze and execution commitment audits passed;
- network use, real key reads, authenticated calls, and formal model calls: zero.

## Retained failures and corrections

1. The first analysis dry run incorrectly required provider request IDs to be
   globally unique across providers. The correct namespace is
   `(provider_id, provider_request_id)`. The metric and data were unchanged.
2. The first schedule hashed prompt file bytes, whereas the ledger hashed the
   exact system text sent after stripping the trailing newline. The old
   schedule remains under `protocol/execution_schedules/`; v2 records the hash
   scope in every row and is the only executable schedule.
3. A one-repeat replication subset has undefined repeat agreement. The report
   now emits JSON `null`, not non-standard `NaN`.

These corrections occurred with zero live model outputs. Neither positive
effects nor task outcomes were used to change the research question, samples,
conditions, metrics, or stopping thresholds.

## Next boundary

The next action is a non-confirmatory authenticated smoke for one official
provider. It is capped at 18 HTTP attempts, prompts for the key without echo,
removes a temporary process credential on exit, and cannot contribute to the
paper's confirmatory results. It must not be run without explicit user approval.
