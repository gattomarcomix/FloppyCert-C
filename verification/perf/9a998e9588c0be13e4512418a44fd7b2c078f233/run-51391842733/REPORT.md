# Paired canonical PERF evidence

Parent: 71136e10a981aae5ceb82ce6c594920ee6772d73
Candidate: 9a998e9588c0be13e4512418a44fd7b2c078f233
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51391842733
