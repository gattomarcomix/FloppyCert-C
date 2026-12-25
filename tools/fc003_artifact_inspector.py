#!/usr/bin/env python3
"""FC003: inspect one GitHub R3 build artifact, without publishing private logs.

Requires authenticated GitHub Actions access. Output is bounded category metadata.
No automatic owner assignment, source disclosure, or certification.
"""
import io
import tempfile
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zipfile

from fc003_log_triage import classify_lines

REPOSITORIES = {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}
NAME = "floppyc-r3-build-log"


def request(url, token):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "FloppyCert-FC003",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def open_artifact(url, token):
    # Actions returns a short-lived signed download URL. Never forward the token.
    class SafeRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            from urllib.parse import urlsplit
            if urlsplit(newurl).scheme != "https":
                raise ValueError("unsafe artifact redirect")
            return urllib.request.Request(newurl)
    opener = urllib.request.build_opener(SafeRedirect())
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token,
                                 "Accept": "application/vnd.github+json"})
    return opener.open(req, timeout=120)


def inspect(run_id, sha, token, get=request, download=None, repository=None):
    repo = repository or os.environ.get("GITHUB_REPOSITORY")
    if repo not in REPOSITORIES:
        raise ValueError("BLOCKED_REPOSITORY_IDENTITY")
    if type(run_id) is not int or run_id <= 0:
        raise ValueError("BLOCKED_INVALID_RUN_ID")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("BLOCKED_INVALID_SHA")
    if not token:
        raise ValueError("BLOCKED_AUTH")
    base = f"https://api.github.com/repos/{repo}/actions/runs/{run_id}"
    run = json.loads(get(base, token))
    if (run.get("id") != run_id or run.get("status") != "completed"
            or run.get("conclusion") != "failure"
            or run.get("display_title") != "R3 SHA " + sha
            or run.get("head_branch") != "main"
            or run.get("path") != ".github/workflows/floppyc-private-pilot.yml"
            or run.get("event") not in ("workflow_dispatch", "repository_dispatch")
            or (run.get("repository") or {}).get("full_name") != repo):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_RUN_IDENTITY"}
    matches = []
    seen = set()
    page = 1
    while True:
        suffix = "/artifacts?per_page=100" + (f"&page={page}" if page > 1 else "")
        data = json.loads(get(base + suffix, token))
        items = data.get("artifacts")
        count = data.get("total_count")
        if not isinstance(items, list) or type(count) is not int or count < 0:
            return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
        if page == 1:
            expected_count = count
        if count != expected_count:
            return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
        for item in items:
            aid = item.get("id")
            if type(aid) is not int or aid <= 0 or aid in seen:
                return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
            seen.add(aid)
            if item.get("name") == NAME and not item.get("expired"):
                matches.append(item)
        if len(seen) == expected_count:
            break
        if len(seen) > expected_count or len(items) != 100:
            return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
        page += 1
    if len(matches) != 1:
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_IDENTITY"}
    artifact = matches[0]
    size = artifact.get("size_in_bytes")
    if (type(artifact.get("id")) is not int or artifact["id"] <= 0
            or type(size) is not int or size <= 0):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_SIZE"}
    url = f"https://api.github.com/repos/{repo}/actions/artifacts/{artifact['id']}/zip"
    try:
        with tempfile.TemporaryFile() as spool:
            # Injected metadata readers in legacy tests also provide fixture bytes.
            source = (download or open_artifact)(url, token) if download or get is request else io.BytesIO(get(url, token))
            total = 0
            digest = hashlib.sha256()
            with source:
                while True:
                    block = source.read(256*1024)
                    if not block:
                        break
                    total += len(block)
                    digest.update(block)
                    spool.write(block)
            expected = artifact.get("digest")
            if expected is not None and expected != "sha256:" + digest.hexdigest():
                return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
            if not total:
                return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
            spool.seek(0)
            with zipfile.ZipFile(spool) as archive:
                members = archive.infolist()
                if (len(members) != 1 or members[0].filename != "r3-build.log"
                        or members[0].is_dir() or members[0].flag_bits & 1):
                    return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
                with archive.open(members[0]) as member:
                    with io.TextIOWrapper(member, encoding="utf-8", errors="replace") as log:
                        result = classify_lines(log, expected_sha=sha, actual_sha=sha)
    except (ValueError, zipfile.BadZipFile, RuntimeError, OSError, UnicodeError):
        return {"run_id": run_id, "sha": sha, "status": "HOLD_ARTIFACT_CONTENT"}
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
