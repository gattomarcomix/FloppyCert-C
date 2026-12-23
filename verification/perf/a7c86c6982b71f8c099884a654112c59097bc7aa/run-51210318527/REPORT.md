# Paired canonical PERF evidence

Parent: 591f98dfd8d4f9deb5df2291f7658165fb7715dc
Candidate: a7c86c6982b71f8c099884a654112c59097bc7aa
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51210318527
