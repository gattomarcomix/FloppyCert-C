# Paired canonical PERF evidence

Parent: 92117e73a490716f299a3fe9da135c03576635a1
Candidate: bf6d880f44f59b92b16b7f16cc2d884afaea7df4
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: FAIL (rc=1)
Overall: FAIL; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51599312739
