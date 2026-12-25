#!/usr/bin/env bash
set -euo pipefail
test -f tests/2192_ffi_callback_int_native.c
test -f tests/2192_ffi_callback_int_native.expect
mkdir -p "$RUNNER_TEMP/2192-scope"
overall_rc=0
for mode in LINEAR BYTECODE; do
  for accel in 0 1; do
    set +e
    BABYC_FALLBACK=0 BABYC_NO_MEMO=0 BABYC_ACCEL="$accel" \
      python3 tools/run_suite_configured.py --babyc "$PWD/babyc" \
        --tests "$PWD/tests" --mode "$mode" --only-ids 2192 \
        --timeout 60 --batch-size 1 --accel "$accel" \
        --capture "$RUNNER_TEMP/2192-scope/$mode-$accel.jsonl" \
        --capture-ids 2192 > "$RUNNER_TEMP/2192-scope/$mode-$accel.log" 2>&1
    rc=$?
    set -e
    echo "$mode ACCEL=$accel RC=$rc"
    if [ "$rc" -ne 0 ]; then overall_rc=1; fi
    grep -Eq "^$mode SUMMARY PASS=[0-9]+ FAIL=[0-9]+ TIMEOUT=[0-9]+ TOTAL=1( |$)" "$RUNNER_TEMP/2192-scope/$mode-$accel.log"
  done
done
python3 - <<'PY'
import json, os
from pathlib import Path
root=Path(os.environ["RUNNER_TEMP"])/"2192-scope"
rows=[]
for mode in ("LINEAR","BYTECODE"):
  for accel in ("0","1"):
    capture=root/f"{mode}-{accel}.jsonl"
    cases=[json.loads(line) for line in capture.read_text().splitlines() if line.strip()]
    if len(cases)!=1: raise SystemExit(f"{mode}/{accel}: expected one captured case, got {len(cases)}")
    case=cases[0]
    row={"mode":mode,"accel":accel,"returncode":case["returncode"],
         "timed_out":case["timed_out"],"matched":case["matched"],
         "stdout":case.get("stdout"),"stderr":case.get("stderr"),
         "expected":case.get("expected"),"command":case.get("command"),
         "status":"PASS" if case["matched"] and not case["timed_out"] and case["returncode"]==0 else "FAIL"}
    rows.append(row)
passed=all(row["status"]=="PASS" for row in rows)
result={"schema":"fc011-2192-scope/v1","source_sha":os.environ["SHA"],
        "request_id":os.environ["RID"],"axes":rows,
        "expected_stdout":"callback=13\\nclose=0\\n",
        "overall_status":"PASS" if passed else "FAIL"}
(root/"2192-result.json").write_text(json.dumps(result,indent=2)+"\n")
if not passed: raise SystemExit(1)
PY
