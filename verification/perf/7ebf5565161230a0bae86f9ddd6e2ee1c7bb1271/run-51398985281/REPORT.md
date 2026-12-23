# Paired canonical PERF evidence

Parent: e98a771c6f965e317b270633f6e7546a115dc079
Candidate: 7ebf5565161230a0bae86f9ddd6e2ee1c7bb1271
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51398985281
