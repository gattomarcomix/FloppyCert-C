#!/usr/bin/env bash
set -euo pipefail
timeout 60 python3 verification/d024_gil_ownership/test_diagnostic_runner.py 2>&1 | tee "$RUNNER_TEMP/d024.log"
[[ "$EXPECTED_D024_COUNT" =~ ^[1-9][0-9]*$ ]]
grep -Eq "^Ran $EXPECTED_D024_COUNT tests? in " "$RUNNER_TEMP/d024.log"
grep -Fxq OK "$RUNNER_TEMP/d024.log"
