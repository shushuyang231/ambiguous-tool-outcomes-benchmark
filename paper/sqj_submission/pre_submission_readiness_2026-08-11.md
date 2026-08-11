# SQJ pre-submission readiness decision

Date: **2026-08-11**

## Decision

**Scientifically ready for final human completion; not yet upload-ready.** The
remaining blockers are completed independent human review and a compiled-PDF
visual check. The public repository and versioned Zenodo DOI are now available.
No further model experiment is justified before initial submission.

## Subjective acceptance estimate

Software Quality Journal does not provide a manuscript-specific acceptance
probability, so the following is an advisor estimate rather than a measured
journal statistic:

- probability of reaching external review after editorial screening: **55--70%**;
- probability of eventual acceptance conditional on external review: **40--55%**;
- overall probability of eventual acceptance from the first SQJ submission:
  **22--38%**.

The range assumes the human placeholders are completed accurately, the PDF
compiles cleanly, a reviewable artifact is released, and reviewer comments are
answered carefully. It does not mean acceptance is likely on the first decision;
major revision is the realistic favorable path.

## Reasons the estimate is not higher

1. The central contribution is a narrow evaluation design, not a new agent or
   distributed-systems mechanism.
2. The 81 tasks are controlled simulator instantiations rather than live
   production endpoint replays; reviewers may challenge external validity.
3. Only one large serving cell is confirmatory. The five 36-pair cells are
   separately reported secondary evidence and cannot support provider rankings.
4. Returned model identifiers do not verify upstream weights, and the SJTU cells
   do not support a hardware-effect claim.
5. The latest neighboring work already covers verified tool calls, broad tool
   faults, reliability stress testing, and executable scoring. The paper must
   defend the paired hidden-world design as the specific novelty.

## Reasons the estimate is not lower

1. The hidden-world pair produces an exact, interpretable 0.5 information
   ceiling and separates identifiability from model behavior.
2. The main 756-pair matrix has frozen schedules, mechanical state scoring,
   leakage controls, retained failures, deterministic resume, and missingness
   bounds.
3. Status and stable-key affordances are clear engineering baselines with a
   large practical contrast in the main cell.
4. Negative protocol findings and serving-identity limitations are disclosed
   rather than hidden.
5. The topic fits software quality and the artifact is substantially more
   reproducible than an ordinary API-only comparison.

## Stop rule

Do not add more serving cells merely to increase model count. Additional cells
would remain small, introduce post-result selection concerns, and dilute the
paper's controlled-design contribution. Only a reviewer-requested replication
or discovery of a direct novelty collision would justify new inference.
