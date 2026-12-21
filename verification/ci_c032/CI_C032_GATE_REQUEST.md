# CI-C032 — exact-SHA full integration gates request

Status: REQUESTED — no promotion authorized.

## Candidate identity
- Repository: gattomarcomix/FloppyC
- Branch: ci/group-c-abi-ffi
- Candidate SHA: aaa5ffbcaee52e9ee51b0ac1abbda4e0bfdb2639
- Immediate parent SHA: 3a549c680bf2a17d5fbd7bb770759eead3dc017f
- Diff: tools/perf_gate.py only (five additions, one deletion).
- Change intent: make cross-executor output mismatches a hard PERF failure.

## Existing R3
- FloppyCert-C run 50918705344 / job 157181683948 — SUCCESS for the exact candidate SHA.

## Required gates
This is a PLAN 002.C integration candidate. Under Rev.2 / FCP v1.7:
1. Full ASan+UBSan suite is mandatory for integration, with SQLite enabled and all configured tests in LINEAR OFF/ON and BYTECODE OFF/ON modes.
2. PERF must use the candidate's tools/perf_gate.py, not the separate smoke benchmark or the generic nine-workload bench runner. The workflow builds the exact parent and candidate, uses the candidate runner on both binaries, creates a fresh four-axis baseline from the parent, and compares the candidate against it.
3. PERF uses five measured runs plus one warm-up, all four axes (LINEAR/BYTECODE × ACCEL OFF/ON), the same host/compiler/build flags, memo disabled, TREE excluded, and the runner's hard 5.0% per-cell threshold. Output mismatches, missing axes/cells, or invalid baseline are FAIL/BLOCKED, never PASS.
4. Benchmark manifest and corpus must match exactly between parent and candidate. The workflow verifies the diff is limited to tools/perf_gate.py and checks bench/MANIFEST.yml and bench/cases.
5. Preserve raw parent/candidate logs, four-axis baseline JSON, environment metadata, sanitizer logs, GATE.json, report and SHA256 manifest in FloppyCert-C. No ZIP and no product-source mutation by the gate workflow.

## Disposition
The reduced SAN smoke run and generic bench-runner PERF dispatch are supplemental only and do not satisfy CI-C032. Do not merge or promote until this exact-SHA full SAN and tools/perf_gate.py paired PERF both PASS and LINE 0 reviews the evidence.
