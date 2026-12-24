# Paired canonical PERF evidence

Parent: 432b4823405325464eb4829ec2aca21480d51db4
Candidate: 92117e73a490716f299a3fe9da135c03576635a1
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51575808905
