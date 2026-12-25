# Paired canonical PERF evidence

Parent: a57fc7fac935e16465afbb143b77eecd84109d6f
Candidate: b0a78fc4a0f1de973ebc1dc96951626b8b1e53a5
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51745462656
