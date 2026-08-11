# Phase 20 gate: chunked-resume command semantics

Run date: 2026-07-31  
Decision: **PASS - EXECUTION COMMITMENT 2**  
Formal model API calls: **0**

Execution commitment 1 passed its hash audit with SHA-256
`023bb1218265bb8361cd5de3674b01dde226481da6c7c5de0fdeb2f82f81ff4d`.
During a final operator-command review, `MaxPairs` was found to count rows
already completed and reused during resume. Repeating `-MaxPairs 5` would scan
the same five records and make no progress. No duplicate request could occur,
but the interface contradicted its user-facing meaning.

Execution commitment 2 changes only chunk accounting: reused rows remain
verified in frozen order but do not consume the current process's new-pair
allowance. `-MaxPairs 5` now adds at most the next five unfinished pairs. The
scientific schedule, data, prompts, conditions, outcomes, caps, and analysis are
unchanged. The regression test repeats the same chunk size and verifies two
additional pairs plus two reused pairs. No key or model output existed.

Final execution commitment 2 SHA-256:
`b07a3d02849ee132b1c26f247ea3aa92a7cebee9d86c8a8b651fe3518df9df1f`.
