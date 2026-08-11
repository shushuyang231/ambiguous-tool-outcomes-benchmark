# Phase 22 gate: first pilot interruption review

Review date: 2026-08-01  
Decision: **RETAIN FAILURE AND RESUME AT NEXT FROZEN PAIR**  
Formal model API calls: **0**

## Recorded event

The second Qwen pilot pair stopped on its second model turn after the HTTPS
connection had been established. Python reported `RemoteDisconnected` after
approximately 19.1 seconds. The attempt has no HTTP status, response body,
provider request ID, token accounting, or parse result. It is therefore
impossible to determine whether the request reached the serving platform.

The ledger contains six completed HTTP 200 attempts and one ambiguous attempt.
The first schedule pair is complete. The second is permanently recorded as an
`infrastructure_failure` with two failed outcomes. It is not a model-behavior
failure and will not be regenerated.

## Resume decision

`execute_pair_with_persistence` checks for an existing pair record before any
model call. On resume it reuses both recorded pairs and begins the next network
request at endpoint order 3. It cannot retry or replace the ambiguous logical
request. Continuing the fixed schedule is therefore consistent with the frozen
transport policy.

The pilot gate already precommits to a transport-failure ceiling of 0.10 across
180 scheduled pairs. This single retained failure does not determine the final
gate. Repeated ambiguous stops remain recorded and require the same review; the
ceiling is not relaxed.

## Analysis-runner correction

During review, the offline analysis entry point was found to call the
protocol-versioned smoke checker with its obsolete three-argument signature.
The correction passes the frozen protocol ID explicitly and adds a regression
test. It changes neither recorded evidence nor any estimator, metric, sample,
threshold, or stopping rule. The execution commitment is amended before
continuation.
