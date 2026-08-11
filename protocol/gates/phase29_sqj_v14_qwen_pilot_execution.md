# Phase 29: SQJ v1.4 Qwen pilot execution layer

The pilot is restricted to the 63 previously frozen Alibaba Cloud `qwen-plus`
schedule rows. It is executed in deterministic prefixes of at most nine pairs,
using the same shared ledger as the authenticated smoke. Completed rows are
reused and cannot be selected or omitted based on their outcomes.

The stricter execution caps are 220 pilot HTTP attempts and 600,000 aggregate
Qwen tokens including the smoke. Pilot behavior is descriptive and
non-confirmatory. Positive BEOSR is not a continuation requirement. The gate to
formal execution instead checks exact model identity, parse and tool validity,
transport ambiguity, failure rate, request-ID uniqueness, token accounting, and
a condition-specific formal-token projection with a 15% margin under the frozen
4,000,000-token cap.
