# Paired canonical PERF evidence

Parent: b81da4db1410df513a66f53a1573d9851f563a3c
Candidate: 1f98876f99d57701131e0db03151610f32513e26
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: FAIL (rc=1)
Overall: FAIL; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51220780525
