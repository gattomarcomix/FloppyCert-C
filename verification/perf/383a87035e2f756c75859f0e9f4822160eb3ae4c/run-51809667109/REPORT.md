# Paired canonical PERF evidence

Parent: 532a124b4d121b3afd69535b50b399183ee5ffe2
Candidate: 383a87035e2f756c75859f0e9f4822160eb3ae4c
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51809667109
