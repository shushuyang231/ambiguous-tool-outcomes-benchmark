# Candidate dataset audit

Date: 2026-07-30  
Scope: read-only provenance, safety, licensing and evaluator feasibility

## SQL: Spider 1.0 dev plus Test Suite Accuracy

Decision: **conditional technical Go, but not enough to save the rejected topic**.

Useful properties:

- Spider dev exposes 1,034 questions across 20 schemas with public gold.
- The distilled Test Suite provides many SQLite worlds per schema.
- CPU evaluation on the released worlds is feasible.
- Spider data is identified as CC BY-SA 4.0; evaluator code repositories use
  Apache-2.0.

Hard restrictions:

- Spider 1.0 is old, highly exposed and its leaderboard is retired. It is a
  controlled testbed, not a clean measure of modern-model generalization.
- Test Suite agreement is a proxy, not true semantic correctness.
- The official evaluator directly executes SQL on writable SQLite connections
  and is not a safe sandbox for untrusted model output.
- `classical_test.pkl` must not be loaded: pickle can execute code, it is not
  needed for Spider, and the current classical script appears API-incompatible.

Any future use requires a separate read-only subprocess evaluator with an
SQLite authorizer, VM-step limit, hard timeout, output limits and before/after
database hashes.

Official sources:

- https://yale-lily.github.io/spider
- https://github.com/taoyds/test-suite-sql-eval
- https://aclanthology.org/2020.emnlp-main.29/

## Formula: FoRepBench

Decision: **hard No-Go as a confirmatory benchmark or hidden oracle**.

Reasons:

- public release contains only seed and 618 generated records; the full
  execution code was not released;
- directly inspectable records contain incorrect or internally inconsistent
  `correct_formula` labels and explanations;
- the paper manually assessed only a small subset of the synthetic records;
- records contain one workbook state, not a native multi-world oracle;
- no clear FoRepBench-specific redistribution license was found in the root
  benchmark license listing.

It could be audited as a benchmark-quality object, but that would require
substantial blinded human review and separate permission work.

Source:

- https://github.com/microsoft/prose-benchmarks/tree/main/FoRepBench

## Formula: NL2Formula

Decision: **current No-Go**.

Reasons:

- repository has no explicit LICENSE or data-license declaration;
- the data derives from several upstream datasets without a released license
  mapping;
- it provides a single table state rather than native multi-world cases;
- dynamic-array and advanced Excel functions create high evaluator-compatibility
  risk;
- the official evaluation approach is not an adequate cross-engine semantic
  oracle for this study.

Source:

- https://github.com/timetub/NL2Formula

## Formula: SpreadsheetBench Verified-400

Decision: **conditional technical Go only**.

Advantages:

- CC BY-SA 4.0;
- 400 verified tasks;
- typically three workbook worlds for the same instruction;
- official package is small enough for a CPU/Windows audit.

Required offline gates:

- at least 60 independent safe formula-only task IDs survive filtering;
- all three target worlds contain comparable formulas;
- reject macros, external links, connections, UDFs, volatile functions and
  circular references;
- at least 95% execution coverage in a fixed pure-Python formula engine;
- at least 99% gold-output agreement against an independent LibreOffice
  reference engine;
- retain at least one original world as hidden.

`openpyxl` cannot calculate formulas and must not be used as the oracle.

Sources:

- https://github.com/RUCKBReasoning/SpreadsheetBench
- https://spreadsheetbench.github.io/
- https://arxiv.org/abs/2406.14991

## Overall result

No formula dataset currently clears the complete confirmatory gate. More
importantly, even a successful SpreadsheetBench audit would not restore the
original topic's novelty. Dataset downloading and engine installation are
therefore paused until a new research question is selected.

