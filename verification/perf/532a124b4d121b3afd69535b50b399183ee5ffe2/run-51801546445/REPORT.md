# Paired canonical PERF evidence

Parent: 0c31401b2769a152ccc080e550bc471b4cf08f0d
Candidate: 532a124b4d121b3afd69535b50b399183ee5ffe2
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51801546445
