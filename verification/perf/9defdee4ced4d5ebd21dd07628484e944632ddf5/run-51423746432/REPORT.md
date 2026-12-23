# Paired canonical PERF evidence

Parent: 37c25ae0006f754cb985b1b779041cc3ab0e8b05
Candidate: 9defdee4ced4d5ebd21dd07628484e944632ddf5
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51423746432
