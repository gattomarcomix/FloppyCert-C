

### PERF106 functional contract gate — exact-SHA result (2026-12-20 07:38 UTC)

- Gate: `PERF106_COMMIT_FRONTIER_CONTRACT` (FloppyCert workflow `.github/workflows/perf106-contract-gate.yml`).
- Source repository/branch/SHA: `gattomarcomix/FloppyC`, owner branch `line/2-bytecode`, `24ea8c320ff4651b86b8e8bd210f0e4d4c55ec5f`.
- FloppyCert workflow commit: `26d8f4d6bf5ccdbc41fdb07007b476664827fb18` on `functional-gates/perf106-contract`.
- Result: **PASS**, run ID `50597454235`, job ID `156124624497`, https://github.com/gattomarcomix/FloppyCert/actions/runs/50597454235.
- Exact-source provenance: run log confirms `SOURCE_SHA`, checkout ref and `git rev-parse HEAD` all equal `24ea8c320ff4651b86b8e8bd210f0e4d4c55ec5f`.
- Real-source command: `make WITH_SQLITE=0 WITH_INIH=1 test-perf106-contract`; compiler observed as GCC with `-std=gnu17 -Wall -O3`.
- Required terminal witness observed verbatim: `commit contract PASS 414`; job conclusion SUCCESS.
- Evidence artifact: `perf106-contract-evidence`, artifact ID `17354486106`, SHA-256 `ba17bae7ef85323581dc6d69c135094c454189456a1bdb06e54ec2634238040d`.
- The earlier run `50594475670` on parent source `2cf855858b154ed79b70f051ff86c07564d61418` remains recorded as **FAIL**; its fixture omitted the typed journal carrier witness. LINE 2 owns and corrected that fixture in the new source SHA above. The historical failure is not erased.
- Gate scope is this PERF106 functional contract only. This PASS does not certify R3 for a different integrated SHA, T03 replay, FULL/LIGHT/ABI/SQLite/SAN, WIN034, FFI030, NO_FP, or promotion. LINE 0 retains exclusive promotion authority.

