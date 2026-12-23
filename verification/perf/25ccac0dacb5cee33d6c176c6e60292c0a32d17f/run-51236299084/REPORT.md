# Paired canonical PERF evidence

Parent: 80f483b304286ea52cacb28322e4fff4c3077ce7
Candidate: 25ccac0dacb5cee33d6c176c6e60292c0a32d17f
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51236299084
