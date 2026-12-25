#!/usr/bin/env bash
set -euo pipefail
test "$MARKER" = FLOPPYC
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]]
[[ "$RID" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$ ]]
python3 - <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, "tools")
from fc011_profiles import load_profile
from fc011_devtest_queue import validate_queue
from fc011_devtest_contract import resolve_contract
node, test = os.environ["GITHUB_REPOSITORY"], os.environ["TEST"]
if test not in load_profile(node)[0]:
    raise SystemExit("unsupported_test_selector")
row = validate_queue(json.loads(Path("registry/fc011_requests.json").read_text()), os.environ["RID"], os.environ["SHA"], test)
# Preserve legacy A workflow outputs until workflow federation is complete.
output = os.environ["GITHUB_OUTPUT"] if node == "gattomarcomix/FloppyCert-A" else os.devnull
resolve_contract(test, row, output, os.environ.get("GITHUB_ENV"))
PY
