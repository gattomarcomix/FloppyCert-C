# Paired canonical PERF evidence

Parent: b40b07c583d402595c1b964c5dae3332c3c4096c
Candidate: 8e37526765ac91c7230a7a943e203956b2b3d3be
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51411648244
