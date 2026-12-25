# Paired canonical PERF evidence

Parent: 9af5ccf4644dfb994da94f1f53fb4043f0f67fc5
Candidate: feaaa02202bc68ddf97c8367de7e4a999b106303
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51693626594
