# Paired canonical PERF evidence

Parent: aa2e1007a43cda988bbc6adf1dce70d0434d1ea5
Candidate: a57fc7fac935e16465afbb143b77eecd84109d6f
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51708425402
