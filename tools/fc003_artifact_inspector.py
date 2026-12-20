#!/usr/bin/env python3
"""FC003: inspect one GitHub R3 build artifact, without publishing private logs.

Requires authenticated GitHub Actions access. Output is bounded category metadata.
No automatic owner assignment, source disclosure, or certification.
"""
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile

from fc003_log_triage import classify

REPO = "gattomarcomix/FloppyCert-C"
NAME = "floppyc-r3-build-log"
MAX_ZIP = 3_000_000


def request(url, token):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "FloppyCert-FC003",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def inspect(run_id, sha, token, get=request):
    if type(run_id) is not int or run_id <= 0:
        raise ValueError("BLOCKED_INVALID_RUN_ID")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("BLOCKED_INVALID_SHA")
    if not token:
        raise ValueError("BLOCKED_AUTH")
    base = f"https://api.github.com/repos/{REPO}/actions/runs/{run_id}"
    run = json.loads(get(base, token))
    if (run.get("id") != run_id or run.get("status") != "completed"
            or run.get("conclusion") != "failure"
            or run.get("display_title") != "R3 SHA " + sha
            or run.get("head_branch") != "main"
            or run.get("path") != ".github/workflows/floppyc-private-pilot.yml"
            or run.get("event") not in ("workflow_dispatch", "repository_dispatch")
            or (run.get("repository") or {}).get("full_name") != REPO):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_RUN_IDENTITY"}
    data = json.loads(get(base + "/artifacts?per_page=100", token))
    matches = [a for a in data.get("artifacts", [])
               if a.get("name") == NAME and not a.get("expired")]
    if len(matches) != 1 or data.get("total_count", 0) > 100:
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
    artifact = matches[0]
    size = artifact.get("size_in_bytes")
    if (type(artifact.get("id")) is not int or artifact["id"] <= 0
            or type(size) is not int or not 0 < size <= MAX_ZIP):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_SIZE"}
    raw = get(f"https://api.github.com/repos/{REPO}/actions/artifacts/{artifact['id']}/zip", token)
    if len(raw) > MAX_ZIP:
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_SIZE"}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if (len(members) != 1 or members[0].filename != "r3-build.log"
                    or members[0].is_dir() or members[0].flag_bits & 1
                    or members[0].file_size > 2_000_000
                    or members[0].compress_size > MAX_ZIP):
                return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
            log = archive.read(members[0]).decode("utf-8", errors="replace")
    except (ValueError, zipfile.BadZipFile, RuntimeError, OSError, UnicodeError):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
    # SHA identity is bound to the workflow run's dispatch title, not a log string.
    result = classify(log, expected_sha=sha, actual_sha=sha)
    return {"run_id": run_id, "sha": sha, "status": result["status"],
            "category": result["category"], "owner": None,
            "functional_certification": "NOT_ESTABLISHED"}


def main():
    run_id = int(os.environ["FC003_RUN_ID"])
    sha = os.environ["FC003_SOURCE_SHA"]
    result = inspect(run_id, sha, os.environ.get("GITHUB_TOKEN", ""))
    print(json.dumps(result, sort_keys=True))
    if result["status"].startswith("HOLD_"):
        sys.exit(1)


if __name__ == "__main__":
    main()
