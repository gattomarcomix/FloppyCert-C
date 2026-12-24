# Paired canonical PERF evidence

Parent: 963c39ec0747faea2c2cabeace51eadfd510e001
Candidate: ef48697b7468484b062a14984427a6469fd0685f
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: FAIL (rc=1)
Overall: FAIL; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51579012755
