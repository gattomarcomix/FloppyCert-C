# Paired canonical PERF evidence

Parent: 82c294ca5ad9b722c9116399597aa0ffa6b25cd6
Candidate: 9b5c42978acf0024bb7570e13b3bbcf006b62666
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: FAIL (rc=1)
Overall: FAIL; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51274165267
