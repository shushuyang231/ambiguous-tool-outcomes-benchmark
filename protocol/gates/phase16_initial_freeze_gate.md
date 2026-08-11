# Phase 16 gate: initial protocol freeze

Run date: 2026-07-31  
Decision at run time: **PASS - OFFLINE LIVE-RUNNER INTEGRATION**  
Current status: **superseded before any API call by protocol v1.1**  
Formal model API calls: **0**

The first machine-readable freeze passed 50 tests with 81 confirmatory
templates, 3,060 planned formal episodes, and a 7,275-attempt maximum. Its
manifest SHA-256 was
`5d145c2f415b105e738c2f09c79cb1da211e5a4aa2656cbb76689b946a18b888`.

During the immediately following offline live-runner integration, official
Kimi documentation showed that a thinking model's `reasoning_content` must be
preserved in assistant tool-call history. The v1 engine stored this field for
provenance but did not replay it. No live request or empirical model outcome had
been observed. The v1 manifest was therefore superseded, not silently edited as
if it had remained the operative version.

Machine-readable original audit report:
`runs/protocol_freeze_audit/freeze_report.json`. A later v1.1 audit replaces it
as the execution authority.

