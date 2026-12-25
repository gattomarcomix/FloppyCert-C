# Paired canonical PERF evidence

Parent: aa5317e70dcbe81d47fe5539a424bd1fbf6a6c38
Candidate: b60a647230b187e39efa256ade5939196c5b1a3c
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51751054051
