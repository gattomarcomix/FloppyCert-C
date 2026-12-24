# FC013 — Coverage Acceleration Executor

Normative. A FULL coverage PASS requires four distinct configurations:

- Linear OFF FULL
- Linear ON FULL
- Bytecode OFF FULL
- Bytecode ON FULL

## Validator

`tools/fc013_coverage_validator.py`

The expected test set comes only from the canonical manifest. It is not hardcoded in the validator and not derived from the submitted logs.

The validator checks:

1. Identity of the certified SHA.
2. Identity and integrity of the canonical manifest.
3. Exact correspondence between expected tests and executed tests.
4. No missing, duplicate or extraneous tests.
5. No FAIL, TIMEOUT, or invalidating ASan/UBSan diagnostic.
6. Consistency between individual results and summaries.
7. Distinct evidence for all four configurations.

## Acceptance

| Case | Expected |
|------|----------|
| Authentic FULL suite, four configurations | PASS |
| Reduced suite without errors | FAIL |
| Single test passed per configuration | FAIL |

A FC013 PASS does not replace R3, SAN or PERF.
