# Paired canonical PERF evidence

Parent: 125705ce5a0bf3bcddc931f0b5dfb06d3ee42f19
Candidate: b2b40a95cf7515e65c5eab1a7fb3d12396c37e23
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: BLOCKED (rc=2)
Overall: BLOCKED; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51232717604
