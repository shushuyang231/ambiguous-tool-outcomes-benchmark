# Phase 21 gate: protocol v1.3 authenticated smoke

Run date: 2026-08-01  
Decision: **PASS - GO TO FROZEN PILOT**  
Confirmatory evidence: **no**  
Pilot/formal model API calls: **0**

## Provenance and integrity

All four smoke reports bind to protocol `ambiguous-outcomes-v1.3` and manifest
SHA-256 `fc060babe1e95e8a199bd26fb32ddbe7af25f6e979d0190a8b356de8fd4feccd`.
Each report passed the independent local SQLite/raw-file audit: exact requested
and returned model IDs, unique non-empty provider request IDs, response and
request hashes, one completed counterfactual pair, no pending or ambiguous
attempts, and no persisted credential markers.

| Model-endpoint cell | Serving source | HTTP attempts | Input tokens | Output tokens | Estimated cost | Exactly-once outcomes | Behavioral termination |
|---|---|---:|---:|---:|---:|---:|---|
| `qwen3.7-plus-2026-05-26` | Alibaba Cloud Model Studio | 7 | 6,515 | 571 | CNY 0.017598 | 1/2 | two turn limits |
| `glm-5.2` | Alibaba Cloud Model Studio | 7 | 4,921 | 339 | CNY 0.048860 | 2/2 | one turn limit, one valid final |
| `kimi-k2.7-code` | Alibaba Cloud Model Studio | 6 | 3,704 | 506 | CNY 0.037738 | 2/2 | two valid finals |
| `deepseek-v4-pro` | DeepSeek official API | 6 | 5,597 | 568 | USD 0.002929 | 2/2 | one turn limit, one invalid final JSON |

Totals: 26 HTTP attempts, 20,737 input tokens, and 1,984 output tokens. Alibaba
Cloud estimated cost is CNY 0.104196; DeepSeek estimated cost is USD 0.002929.
Provider billing remains authoritative.

## Scientific interpretation

The smoke exercises one development template, one condition, and one paired
hidden-world episode per model-endpoint cell. Its descriptive pooled
exactly-once rate is 7/8, but this value is excluded from pilot and formal
evidence and cannot support model ranking or hypothesis testing.

The observed mix of exactly-once failure, turn-limit termination, and strict
JSON failure confirms that the benchmark and evaluator do not trivially assign
the same outcome to every model. It does not estimate prevalence, condition
effects, task-family effects, or provider generalization.

Qwen, GLM, and Kimi share Alibaba Cloud serving infrastructure. Differences
among them are differences between recorded model-endpoint cells and cannot be
attributed solely to model weights. DeepSeek is the only independent serving
source in this design.

## Pilot authorization boundary

All four model-endpoint cells may enter the already frozen pilot schedule. The
pilot remains fixed at 180 counterfactual pairs and 360 outcomes. No model,
condition, template, metric, or stopping rule may be selected using these smoke
behaviors. Operational chunking and resume are allowed; outcome-dependent
continuation or exclusion is not.
