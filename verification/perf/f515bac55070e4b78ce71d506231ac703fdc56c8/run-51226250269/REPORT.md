# Paired canonical PERF evidence

Parent: b2026e24bbf470498716c607f7ffdcf8e5902430
Candidate: f515bac55070e4b78ce71d506231ac703fdc56c8
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51226250269
