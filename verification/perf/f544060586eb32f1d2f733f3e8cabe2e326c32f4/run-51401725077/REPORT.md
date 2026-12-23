# Paired canonical PERF evidence

Parent: d4fd5b3cdcebcd21021d56261a06a186b84dcbe1
Candidate: f544060586eb32f1d2f733f3e8cabe2e326c32f4
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: FAIL (rc=1)
Overall: FAIL; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51401725077
