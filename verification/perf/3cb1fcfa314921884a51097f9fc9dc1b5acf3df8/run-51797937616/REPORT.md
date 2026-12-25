# Paired canonical PERF evidence

Parent: 78b2175d51caeb389939356c6437d8c3b4146d18
Candidate: 3cb1fcfa314921884a51097f9fc9dc1b5acf3df8
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51797937616
