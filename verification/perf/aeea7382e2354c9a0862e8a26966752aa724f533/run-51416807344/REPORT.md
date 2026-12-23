# Paired canonical PERF evidence

Parent: f44ca3be4de06f24969c37a68059bd56db3a5b36
Candidate: aeea7382e2354c9a0862e8a26966752aa724f533
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51416807344
