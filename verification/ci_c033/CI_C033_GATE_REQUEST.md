# CI-C033 — exact-SHA full integration gates request

Status: REQUESTED — no promotion authorized.

## Candidate identity
- Repository: gattomarcomix/FloppyC
- Branch: ci/group-c-abi-ffi
- Candidate SHA: 80e0feca03de64427708d56ee290d68b7383ad35
- Immediate parent SHA: aaa5ffbcaee52e9ee51b0ac1abbda4e0bfdb2639
- Changed path: tools/perf_gate.py only.
- Change intent: default to five measured runs, reject --runs below five, and fail closed on warm-up exceptions/nonzero exit.

## Exact-SHA R3
- FloppyCert-C run 50928095402 / job 157213254143 — SUCCESS.

## Required gates
This is a PLAN 002.C integration candidate. Under Rev.2 / FCP v1.7:
1. Full ASan+UBSan suite, SQLite enabled, all tests, LINEAR OFF/ON and BYTECODE OFF/ON.
2. Paired PERF using the candidate's tools/perf_gate.py on both exact parent and candidate binaries. Generate a fresh four-axis baseline from the parent, then compare candidate against it.
3. Five measured runs plus one mandatory warm-up; reject fewer than five; any warm-up exception/nonzero exit blocks the gate.
4. Same host/compiler/build flags; benchmark manifest and corpus identical; memo disabled, TREE excluded; hard 5.0% per-cell regression threshold.
5. Preserve raw parent/candidate logs, baseline JSON, environment metadata, SAN logs, GATE.json, report and SHA256 manifest in FloppyCert-C. No ZIP and no product-source mutation by the gate workflow.

## Disposition
The previous CI-C032 result does not transfer to CI-C033. The dedicated workflow must complete both paired PERF and full SAN as PASS before LINE 0 reviews promotion. No merge or promotion requested.
