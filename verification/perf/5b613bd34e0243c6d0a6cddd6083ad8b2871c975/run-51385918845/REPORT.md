# Paired canonical PERF evidence

Parent: 0915f8a0c2793486220828652830a9dcf2b77da9
Candidate: 5b613bd34e0243c6d0a6cddd6083ad8b2871c975
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51385918845
