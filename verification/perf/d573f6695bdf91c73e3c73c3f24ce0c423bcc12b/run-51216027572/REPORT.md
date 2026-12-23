# Paired canonical PERF evidence

Parent: 957a11025dab19748e27057f1b247456ceaee911
Candidate: d573f6695bdf91c73e3c73c3f24ce0c423bcc12b
Workloads/modes/cells: 9 x 4 = 36
Runs: one warm-up + five paired batches per side; each batch >=1.0s; same-binary A/A control required
Threshold: any per-cell regression >5% is FAIL
Unit tests: PASS (rc=0)
Paired PERF: PASS (rc=0)
Overall: PASS; promotion withheld.
Workflow: https://github.com/gattomarcomix/FloppyCert-C/actions/runs/51216027572
