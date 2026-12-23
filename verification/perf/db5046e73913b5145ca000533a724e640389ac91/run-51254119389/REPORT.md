# Paired canonical PERF evidence

Parent: f515bac55070e4b78ce71d506231ac703fdc56c8
Candidate: db5046e73913b5145ca000533a724e640389ac91
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51254119389
