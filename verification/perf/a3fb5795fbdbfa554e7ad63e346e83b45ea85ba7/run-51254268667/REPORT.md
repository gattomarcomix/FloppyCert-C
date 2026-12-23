# Paired canonical PERF evidence

Parent: 93078d1a15b1aa2956af337f2689662d570a6a91
Candidate: a3fb5795fbdbfa554e7ad63e346e83b45ea85ba7
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51254268667
