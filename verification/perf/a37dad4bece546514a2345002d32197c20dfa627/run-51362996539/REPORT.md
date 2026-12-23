# Paired canonical PERF evidence

Parent: 57b82316fa1e9d5d32ed734d24dcd95fd8a4843f
Candidate: a37dad4bece546514a2345002d32197c20dfa627
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51362996539
