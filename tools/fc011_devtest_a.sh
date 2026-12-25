#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
build)
set -euo pipefail
test "$(git rev-parse HEAD)" = "$SHA"
if [ "$SAN" = 1 ]; then
  gcc_opt="-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer"
  cc="gcc -fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=all"
else
  gcc_opt="-O2"
  cc="gcc"
fi
profile_args=(BABYC_PERF106_R18_PROFILE=0 BABYC_PERF106_R23_PROFILE=0)
if [ "$TEST" = "2601_vm_recursive_profile" ]; then
  profile_args=(BABYC_PERF106_R18_PROFILE=1 BABYC_PERF106_R23_PROFILE=1)
fi
make clean WITH_SQLITE=0 WITH_INIH=1 CC="$cc" GCC_OPT="$gcc_opt" "${profile_args[@]}" > "$RUNNER_TEMP/build.log" 2>&1
make -j2 all WITH_SQLITE=0 WITH_INIH=1 CC="$cc" GCC_OPT="$gcc_opt" "${profile_args[@]}" >> "$RUNNER_TEMP/build.log" 2>&1
test -x babyc
;;
smoke)
set -euo pipefail
printf '%s\n' '#include <stdio.h>' 'int main(void) { printf("FC011_OK\\n"); return 0; }' > fc011_smoke.c
timeout 60 ./babyc fc011_smoke.c > "$RUNNER_TEMP/smoke" 2>&1
grep -Fxq FC011_OK "$RUNNER_TEMP/smoke"
;;
profile2601)
set -euo pipefail
mkdir -p "$RUNNER_TEMP/profile-2601"
python3 - <<'PY'
import json, os, re, subprocess
from pathlib import Path
root = Path.cwd()
out = Path(os.environ["RUNNER_TEMP"]) / "profile-2601"
source = root / "tests/2601_vm_recursive_profile.c"
expected = source.with_suffix(".expect").read_bytes()
profile_re = re.compile(
    rb'\[(?:perf106-r22|perf106-r23-vm|perf106-r23-light|perf106-r23-recursive|perf106-r23-scalar|perf106-r23-expr|perf106-r23-carrier)\][^\r\n]*'
)
rows = []
failed = False
for accel in ("0", "1"):
    env = os.environ.copy()
    env.update(BABYC_PATH="bytecode", BABYC_ACCEL=accel,
               BABYC_FALLBACK="0", BABYC_NO_MEMO="0",
               ASAN_OPTIONS="detect_leaks=1:halt_on_error=1:abort_on_error=1",
               UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1:abort_on_error=1")
    try:
        p = subprocess.run([str(root / "babyc"), str(source)],
                           cwd=root / "tests", env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=int(os.environ["TIMEOUT_SECONDS"]))
        rc, stdout, stderr, timed_out = p.returncode, p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as e:
        rc, stdout, stderr, timed_out = 124, e.stdout or b"", e.stderr or b"", True
    if isinstance(stdout, str): stdout = stdout.encode()
    if isinstance(stderr, str): stderr = stderr.encode()
    (out / f"stdout-{accel}.bin").write_bytes(stdout)
    matches = list(profile_re.finditer(stderr))
    profile_bytes = b"\n".join(m.group(0) for m in matches)
    residual = profile_re.sub(b"", stderr)
    (out / f"profile-{accel}.stderr.raw").write_bytes(profile_bytes)
    (out / f"stderr-{accel}.nonprofile.raw").write_bytes(residual)
    san = bool(re.search(rb"AddressSanitizer|LeakSanitizer|UndefinedBehaviorSanitizer|runtime error:", residual, re.I))
    profile_rows = []
    for m in matches:
        line = m.group(0).decode("ascii", errors="replace")
        fields = {k:int(v) for k,v in re.findall(r"([a-zA-Z0-9_]+)=(\d+)", line)}
        profile_rows.append(dict(record=line.split("]",1)[0][1:], **fields))
    stdout_match = stdout == expected
    row = dict(accel=accel, returncode=rc, timed_out=timed_out,
               stdout_oracle_match=stdout_match, stdout_bytes=len(stdout),
               expected_bytes=len(expected), profile_records=len(profile_rows),
               profile=profile_rows, sanitizer_diagnostic=san,
               nonprofile_stderr_bytes=len(residual),
               status="PASS" if rc == 0 and not timed_out and stdout_match
                 and bool(profile_rows) and not san else "FAIL")
    rows.append(row)
    print(json.dumps(row, sort_keys=True))
    failed |= row["status"] != "PASS"
result = dict(schema="fc011-2601-profile/v1", request_id=os.environ["RID"],
              source_sha=os.environ["SHA"], test="2601_vm_recursive_profile",
              executor="BYTECODE", sanitizers=["ASan","UBSan"],
              make_profile="BABYC_PERF106_R18_PROFILE=1 BABYC_PERF106_R23_PROFILE=1",
              accel_runs=rows,
              overall_status="FAIL" if failed else "PASS")
(out / "profile-result.json").write_text(json.dumps(result, indent=2) + "\n")
if failed: raise SystemExit(1)
PY
;;
numbered)
set -euo pipefail
if [ "$SAN" = 1 ]; then
  export ASAN_OPTIONS="detect_leaks=1:halt_on_error=1:abort_on_error=1"
  export UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1:abort_on_error=1"
fi
static_rc=0
if [ "$STATIC" = 1 ]; then
  set +e
  python3 tests/1770_linear_initmap_allocation_fail_closed.py > "$RUNNER_TEMP/static-check.log" 2>&1
  static_rc=$?
  set -e
fi
export STATIC_RC="$static_rc"
rc_all=0
[ "$static_rc" -eq 0 ] || rc_all=1
for accel in ${ACCELS//,/ }; do
  set +e
  python3 tools/run_suite_configured.py --babyc "$GITHUB_WORKSPACE/candidate/babyc" \
    --tests "$GITHUB_WORKSPACE/candidate/tests" --mode "$MODE" --only-ids "$TEST_ID" \
    --timeout "$TIMEOUT_SECONDS" --batch-size 1 --accel "$accel" \
    --capture "$RUNNER_TEMP/capture-$accel.jsonl" --capture-ids "$TEST_ID" \
    > "$RUNNER_TEMP/suite-$accel.log" 2>&1
  rc=$?
  set -e
  echo "ACCEL_${accel}_RC=$rc" >> "$RUNNER_TEMP/suite-status.txt"
  [ "$rc" -eq 0 ] || rc_all=1
done
python3 - <<'PY'
import json, os, re
from pathlib import Path
root=Path(os.environ["RUNNER_TEMP"])
runs=[]
for accel in os.environ["ACCELS"].split(","):
    log=(root/f"suite-{accel}.log").read_text(errors="replace")
    m=re.search(r"SUMMARY PASS=(\d+) FAIL=(\d+) TIMEOUT=(\d+) TOTAL=(\d+)",log)
    if not m: raise SystemExit("missing_runner_summary")
    p,f,t,total=map(int,m.groups())
    runs.append({"accel":accel,"pass":p,"fail":f,"timeout":t,"total":total,
                 "status":"PASS" if f==0 and t==0 and p==total else "FAIL"})
raw=[]
for accel in os.environ["ACCELS"].split(","):
    p=root/f"capture-{accel}.jsonl"
    if p.exists():
        for line in p.read_text(errors="replace").splitlines():
            x=json.loads(line)
            stderr=x.get("stderr") or ""
            raw.append({"test":x.get("test"),"mode":x.get("mode"),"accel":x.get("accel"),
                        "returncode":x.get("returncode"),"timed_out":x.get("timed_out"),
                        "matched":x.get("matched"),
                        "sanitizer_diagnostic":bool(re.search(
                            r"AddressSanitizer|LeakSanitizer|UndefinedBehaviorSanitizer|runtime error:",stderr))})
result={"schema":"fc011-devtest-evidence/v1","request_id":os.environ["RID"],
        "source_sha":os.environ["SHA"],"test":os.environ["TEST"],
        "mode":os.environ["MODE"],"timeout_seconds":int(os.environ["TIMEOUT_SECONDS"]),
        "sanitizers":["ASan","UBSan"] if os.environ["SAN"]=="1" else [],
        "runs":runs,"cases":raw,
        "static_check":("NOT_APPLICABLE" if os.environ["STATIC"]!="1" else
                        "PASS" if os.environ["STATIC_RC"]=="0" else "FAIL"),
        "static_returncode":int(os.environ["STATIC_RC"]),
        "overall_status":"PASS" if all(x["status"]=="PASS" for x in runs)
                         and os.environ["STATIC_RC"]=="0" else "FAIL"}
(root/"result.json").write_text(json.dumps(result,indent=2)+"\n")
PY
test "$rc_all" -eq 0
;;
repeat)
set -euo pipefail
[[ "$EXPECTED_COUNT" =~ ^[1-9][0-9]*$ ]]
PYTHONPATH=verification/abi_ffi_b009 timeout 60 python3 -m unittest discover -s verification/abi_ffi_b009 -p test_repeats.py -v 2>&1 | tee "$RUNNER_TEMP/suite-repeat.log"
grep -Eq "^Ran $EXPECTED_COUNT tests? in " "$RUNNER_TEMP/suite-repeat.log"
grep -Fxq OK "$RUNNER_TEMP/suite-repeat.log"
;;
aggregate)
set -euo pipefail
[[ "$EXPECTED_COUNT" =~ ^[1-9][0-9]*$ ]]
timeout 60 python3 -m unittest discover -s tools/tests -p test_aggregate_fc013_cells.py -v 2>&1 | tee "$RUNNER_TEMP/suite-fc013.log"
grep -Eq "^Ran $EXPECTED_COUNT tests? in " "$RUNNER_TEMP/suite-fc013.log"
grep -Fxq OK "$RUNNER_TEMP/suite-fc013.log"
;;
app110)
set -euo pipefail
[[ "$EXPECTED_COUNT" =~ ^[1-9][0-9]*$ ]]
timeout 60 python3 -m unittest -v verification/abi_ffi_b005/test_app110_linear_member_extent.py 2>&1 | tee "$RUNNER_TEMP/app110.log"
grep -Eq "^Ran $EXPECTED_COUNT tests? in " "$RUNNER_TEMP/app110.log"
grep -Fxq OK "$RUNNER_TEMP/app110.log"
;;
*) exit 2 ;;
esac
