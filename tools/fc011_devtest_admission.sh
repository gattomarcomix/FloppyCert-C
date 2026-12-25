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
import sys
sys.path.insert(0, "tools")
from fc011_devtest_contract import resolve_contract
resolve_contract(test, r, os.environ["GITHUB_OUTPUT"])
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
  python3 - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "tools")
from fc011_devtest_contract import resolve_contract
rows = [r for r in json.loads(Path("registry/fc011_requests.json").read_text())["requests"] if r.get("id") == os.environ["RID"]]
if len(rows) != 1:
    raise SystemExit("request_identity_not_unique")
resolve_contract(os.environ["TEST"], rows[0], os.devnull, os.environ.get("GITHUB_ENV"))
PY
fi
;;
gattomarcomix/FloppyCert-C)
case "$TEST" in ""|smoke|build|F0_REACHABLE_RECIPE_CENSUS|ABI001-T03|2192_ffi_callback_int_native|D024_DIAGNOSTIC_RUNNER) ;; *) exit 2 ;; esac
jq -e --arg id "$RID" --arg sha "$SHA" --arg test "$TEST" '
  [.requests[] | select(.id == $id)] |
  length == 1 and (.[0] | .service == "DEV_TEST" and .sha == $sha
  and (.test // "") == $test and .state == "PENDING" and .dispatched_at != null)
' registry/fc011_requests.json >/dev/null
if [[ "$TEST" == "D024_DIAGNOSTIC_RUNNER" ]]; then
  python3 - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "tools")
from fc011_devtest_contract import resolve_contract
rows = [r for r in json.loads(Path("registry/fc011_requests.json").read_text())["requests"] if r.get("id") == os.environ["RID"]]
if len(rows) != 1:
    raise SystemExit("request_identity_not_unique")
resolve_contract(os.environ["TEST"], rows[0], os.devnull, os.environ.get("GITHUB_ENV"))
PY
fi
;;
*) exit 2 ;;
esac
