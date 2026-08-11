# Phase 1 gate: offline infrastructure validation

Date: 2026-07-30  
Status: **PASS**

## Environment observed on the user's machine

- Python: 3.11.9, 64-bit
- Interpreter used to create the project environment:
  `C:\Users\Sun\AppData\Local\Programs\Python\Python311\python.exe`
- Project virtual environment: `.venv`
- Formal API calls: none
- Network used by the experiment runner: false

## Mechanical evidence

- Unit tests: 8 passed, 0 failed.
- Protocol/leakage audit: pass.
- Initial fake-provider run: 8 completed requests.
- Resume run: 0 new provider calls.
- Database inspection:
  - completed requests: 8;
  - distinct prompts: 8;
  - visible world evaluations: 24;
  - hidden world evaluations: 16.
- Pending or ambiguous requests: 0.

## Recorded hashes

- Code snapshot:
  `7e2cbac7302b8827c6318284b4ef03b1ddaf01109e86d40bfc92936d7f1e87a8`
- Draft protocol:
  `91a1c3a918969b72abf7482acb48d1e871170669805302a8a9614a1358acb2b9`
- Dry-run config:
  `9e1c7909dba533af38848593599404e4331c6a4e43f36a1bf3db5dc31741fd31`
- Public mock data:
  `cfe76705ce52b175d4150785909387b985c6a3547878dedf8505076957fa8ec6`
- Gold mock data:
  `98bf3e67aa5005e927ca577fe73fc6e9f64870e3aa98d76d73851027df89d99e`

## Interpretation

This gate establishes only that the offline pipeline, logging, parser, restricted
evaluators, leakage checks and resume behavior work on deliberate fake fixtures.

The fake score of 1.0 is not empirical evidence about any LLM and must never be
reported as a research result.

## Next gate

Do not freeze the research protocol yet. First audit the provenance, license,
gold separation, executable coverage and multi-world construction of the real
SQL and spreadsheet datasets.

