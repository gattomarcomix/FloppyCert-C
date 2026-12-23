# Paired canonical PERF evidence

Parent: 3a3fa84400b1ad841f6d72ececde5a4260d9cda4
Candidate: 7be6a7645062bd01f899f7170b845bf5a8f5785f
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51216875045
