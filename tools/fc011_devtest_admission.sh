#!/usr/bin/env bash
set -euo pipefail
test "$MARKER" = FLOPPYC
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]]
[[ "$RID" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$ ]]
python3 - <<'PY'
import os, sys
sys.path.insert(0, 'tools')
from fc011_profiles import load_profile
if os.environ['TEST'] not in load_profile(os.environ['GITHUB_REPOSITORY'])[0]:
    raise SystemExit('unsupported_test_selector')
PY
case "$GITHUB_REPOSITORY" in
gattomarcomix/FloppyCert)
case "$TEST" in ""|smoke|build) ;; *) exit 2 ;; esac
jq -e --arg id "$RID" --arg sha "$SHA" --arg test "$TEST" '
  [.requests[] | select(.id == $id)] |
  length == 1 and (.[0] | .service == "DEV_TEST" and .sha == $sha
  and (.test // "") == $test and .state == "PENDING" and .dispatched_at != null)
' registry/fc011_requests.json >/dev/null
;;
gattomarcomix/FloppyCert-A)
python3 - <<'PY'
import json, os, re
from pathlib import Path
rid, sha, test = os.environ["RID"], os.environ["SHA"], os.environ["TEST"]
allowed = {"", "smoke", "build", "1770_vm_cfg_proof_reuse",
           "2358_vm_mono_wide_fibonacci", "2387_expr_relational",
           "2522_ini_get_bytecopy_source", "2601_vm_recursive_profile", "abi_ffi_b009_repeat_gate", "fc013_aggregate_cells", "app110_linear_member_extent"}
if test not in allowed:
    raise SystemExit("unsupported_test_selector")
doc = json.loads(Path("registry/fc011_requests.json").read_text())
rows = [r for r in doc["requests"] if r.get("id", r.get("request_id")) == rid]
if len(rows) != 1:
    raise SystemExit("request_identity_not_unique")
r = rows[0]
if not (r.get("service") == "DEV_TEST" and r.get("sha") == sha
        and (r.get("test") or "") == test and r.get("state") == "PENDING"
        and r.get("dispatched_at")):
    raise SystemExit("request_not_authorized_or_not_dispatched")
mode, accels, san, timeout, test_id, static = "LINEAR", ["1"], False, 60, "", False
if test in ("2358_vm_mono_wide_fibonacci", "2387_expr_relational"):
    ex = r.get("execution") or {}
    tests = ex.get("tests")
    allowed_tests = {"2358_vm_mono_wide_fibonacci", "2387_expr_relational"}
    if (ex.get("executor") != "BYTECODE" or ex.get("accel") != ["0", "1"]
        or ex.get("sanitizers") is None
        or not {"ASan", "UBSan"}.issubset(set(ex.get("sanitizers", [])))
        or ex.get("timeout_seconds") != 60 or not isinstance(tests, list)
        or not tests or test not in tests or not set(tests).issubset(allowed_tests)):
        raise SystemExit("invalid_line2_san_execution_contract")
    mode, accels, san, timeout = "BYTECODE", ["0", "1"], True, 60
    test_id = ",".join(item.split("_", 1)[0] for item in tests)
elif test == "1770_vm_cfg_proof_reuse":
    ex = r.get("execution") or {}
    if (ex.get("executor") != "LINEAR" or ex.get("accel") != ["0", "1"]
        or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]):
        raise SystemExit("invalid_1770_execution_contract")
    mode, accels, san, timeout, test_id, static = "LINEAR", ["0", "1"], False, 60, "1770", True
elif test == "2522_ini_get_bytecopy_source":
    ex = r.get("execution") or {}
    if (ex.get("executor") != "LINEAR" or ex.get("accel") != ["0", "1"]
        or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]
        or ex.get("sanitizers") not in (None, [])):
        raise SystemExit("invalid_2522_ini_execution_contract")
    mode, accels, san, timeout, test_id = "LINEAR", ["0", "1"], False, 60, "2522"
elif test == "2601_vm_recursive_profile":
    ex = r.get("execution") or {}
    if (ex.get("executor") != "BYTECODE" or ex.get("accel") != ["0", "1"]
        or ex.get("sanitizers") is None
        or not {"ASan", "UBSan"}.issubset(set(ex.get("sanitizers", [])))
        or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]
        or ex.get("profile_make_variable") != "BABYC_PERF106_R18_PROFILE=1 BABYC_PERF106_R23_PROFILE=1"):
        raise SystemExit("invalid_2601_profile_execution_contract")
    mode, accels, san, timeout, test_id = "BYTECODE", ["0", "1"], True, 60, "2601"
elif test in ("", "smoke", "build"):
    if r.get("execution"):
        raise SystemExit("legacy_selector_must_not_override_execution")
expected_count = None
if test in ("abi_ffi_b009_repeat_gate", "fc013_aggregate_cells"):
    expected_count = (r.get("execution") or {}).get("expected_test_count")
    if type(expected_count) is not int or expected_count < 1:
        raise SystemExit("missing_or_invalid_expected_test_count")
if test == "app110_linear_member_extent":
    ex = r.get("execution") or {}
    expected_count = ex.get("expected_test_count")
    if (type(expected_count) is not int or expected_count != 3
        or ex.get("command") != "python3 -m unittest -v verification/abi_ffi_b005/test_app110_linear_member_extent.py"
        or ex.get("timeout_seconds") != 60 or ex.get("tests") != [test]):
        raise SystemExit("invalid_APP110_execution_contract")
with open(os.environ["GITHUB_OUTPUT"], "a") as out:
    if expected_count is not None:
        out.write("expected_test_count=%d\n" % expected_count)
    out.write("mode=%s\n" % mode)
    out.write("accels=%s\n" % ",".join(accels))
    out.write("san=%s\n" % ("1" if san else "0"))
    out.write("timeout=%d\n" % timeout)
    out.write("test_id=%s\n" % test_id)
    out.write("static=%s\n" % ("1" if static else "0"))
PY
;;
gattomarcomix/FloppyCert-B)
case "$TEST" in ""|smoke|build|winapi_smoke) ;; *) exit 2 ;; esac
jq -e --arg id "$RID" --arg sha "$SHA" --arg test "$TEST" '
  [.requests[] | select(.id == $id)] |
  length == 1 and (.[0] | .service == "DEV_TEST" and .sha == $sha
  and (.test // "") == $test and .state == "PENDING" and .dispatched_at != null)
' registry/fc011_requests.json >/dev/null
if [[ "$TEST" == "winapi_smoke" ]]; then
  jq -e --arg id "$RID" '
    [.requests[] | select(.id == $id)] |
    length == 1 and (.[0].execution.executor == "HOST_NATIVE"
    and .[0].execution.timeout_seconds == 60
    and .[0].execution.tests == ["winapi_smoke"])
  ' registry/fc011_requests.json >/dev/null
fi
;;
gattomarcomix/FloppyCert-C)
case "$TEST" in ""|smoke|build|F0_REACHABLE_RECIPE_CENSUS|ABI001-T03|2192_ffi_callback_int_native|D024_DIAGNOSTIC_RUNNER) ;; *) exit 2 ;; esac
jq -e --arg id "$RID" --arg sha "$SHA" --arg test "$TEST" '
  [.requests[] | select(.id == $id)] |
  length == 1 and (.[0] | .service == "DEV_TEST" and .sha == $sha
  and (.test // "") == $test and .state == "PENDING" and .dispatched_at != null)
' registry/fc011_requests.json >/dev/null
if [ "$TEST" = "D024_DIAGNOSTIC_RUNNER" ]; then
  expected_count=$(jq -er --arg id "$RID" '.requests[] | select(.id == $id) | .execution.expected_unittest_count | select(type == "number" and . > 0)' registry/fc011_requests.json)
  echo "EXPECTED_D024_COUNT=$expected_count" >> "$GITHUB_ENV"
fi
;;
*) exit 2 ;;
esac
