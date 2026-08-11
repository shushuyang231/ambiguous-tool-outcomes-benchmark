# SQJ v1.4 chart map

This note records the analytical job, comparison basis, visual form, and QA
boundary for every reader-facing quantitative visual. It is supporting material,
not manuscript prose.

| Surface | Section | Question | Form | Fields | Supported claim | Palette / non-color encoding | Source |
|---|---|---|---|---|---|---|---|
| Manuscript Fig. 1 | Main results | How does BEOSR vary by condition and topology? | Grouped vertical bars | family, condition, BEOSR | C1 remains near 0.5, C2 is topology-dependent, and C3 reaches 1.0 on the fixed suite | Blue/gold/neutral roots plus hatch/dot/solid patterns | `runs/sqj_v14/final/qwen_condition_family_summary.csv` |
| Manuscript Fig. 2 | Separate serving cells | Is the state-only contrast positive in each retained cell? | Dot-and-interval comparison in evidence-role order | serving cell, state delta, fixed-suite interval, evidence role | All six cells have positive state-only contrasts; magnitudes are not pooled or ranked | Blue/gold/neutral/olive/pink roots plus marker shapes and direct labels | Main, GLM/DeepSeek, Token Rhythm, and SJTU aggregate analyses |
| Manuscript Fig. 3 | Status use | Does querying status imply successful recovery? | Paired grouped bars | family, status-query utilization, BEOSR | Ordered-transition failures remain despite universal status use | Neutral/blue roots plus dot/diagonal patterns | `runs/sqj_v14/final/qwen_condition_family_summary.csv` |
| MCP evidence report | Main result | How do condition effects vary by topology? | Native grouped bar chart | condition, family, BEOSR, outcomes, tool use | Same as Fig. 1, with source-backed audit rows | Renderer palette plus visible family legend | `paper/queries/qwen_family_condition.sql` |

The six-row serving-cell evidence in the MCP report remains a table rather than
a second native chart. Exact evidence roles, protocol deltas, joint deltas, and
identity boundaries are decision-critical, and a compact bar chart would invite
an unsupported provider ranking. The manuscript's dot-and-interval figure is
the visual comparison surface for those values.

The repository does not contain the internal research-chart “blossom” asset
referenced by the generic visualization style guide, so the manuscript figures
retain their established journal-safe vector style instead of inventing an
unverifiable decorative mark.
