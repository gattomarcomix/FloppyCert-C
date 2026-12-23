# Paired canonical PERF evidence

Parent: 9b5c42978acf0024bb7570e13b3bbcf006b62666
Candidate: fe6785cac3b0d9032d3b43464457341aaf40d4e6
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51279187377
