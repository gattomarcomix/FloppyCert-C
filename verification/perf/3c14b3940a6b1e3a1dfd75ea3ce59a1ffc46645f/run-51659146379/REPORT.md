# Paired canonical PERF evidence

Parent: bf6d880f44f59b92b16b7f16cc2d884afaea7df4
Candidate: 3c14b3940a6b1e3a1dfd75ea3ce59a1ffc46645f
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51659146379
