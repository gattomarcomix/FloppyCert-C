# Paired canonical PERF evidence

Parent: 107dadc770ef6b09b9b4769094c07744277f6e36
Candidate: c35a8d93ab4855cc52d33c215ffc0a08bd56b06b
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: FAIL (rc=99)
Paired PERF: BLOCKED (rc=99)
Overall: BLOCKED; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51205604767
