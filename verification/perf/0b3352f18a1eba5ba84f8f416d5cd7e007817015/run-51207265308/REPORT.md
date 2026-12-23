# Paired canonical PERF evidence

Parent: c35a8d93ab4855cc52d33c215ffc0a08bd56b06b
Candidate: 0b3352f18a1eba5ba84f8f416d5cd7e007817015
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51207265308
