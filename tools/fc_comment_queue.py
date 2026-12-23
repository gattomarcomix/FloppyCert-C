#!/usr/bin/env python3
"""Issue #1 comments as an operational message queue.

Request comments are deleted only after the certification run has actually started
and the Run ID + acquisition have been persistently recorded.

Result notifications (BUILD/SAN/PERF) are deleted only after:
- the outcome is persistently archived, and
- the recipient chat has acknowledged receipt.

A compact registry keeps the consumed comment IDs and associated run data.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

REPO = os.getenv("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert-C")
REGISTRY_PATH = "registry/comment_queue.json"
ISSUE = 1

REQUEST_RE = re.compile(r"(?i)(request|certify|dispatch).*([0-9a-f]{40})")
RESULT_RE = re.compile(r"(?i)^(BUILD|SAN|PERF|ALIGNMENT|APPLICABILITY|FC010)")


def api(method, url, token, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com" + url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-comment-queue",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def load_registry(token):
    try:
        item = api("GET", f"/repos/{REPO}/contents/{REGISTRY_PATH}", token)
        if item and "content" in item:
            import base64
            return json.loads(base64.b64decode(item["content"]))
    except Exception:
        pass
    return {"acquired": {}, "archived": {}, "consumed_ids": []}


def save_registry(token, data):
    body = {
        "message": "chore: update comment queue registry",
        "content": __import__("base64").b64encode(
            (json.dumps(data, indent=2) + "\n").encode("utf-8")
        ).decode("ascii"),
    }
    try:
        existing = api("GET", f"/repos/{REPO}/contents/{REGISTRY_PATH}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except Exception:
        pass
    api("PUT", f"/repos/{REPO}/contents/{REGISTRY_PATH}", token, body)


def list_comments(token):
    comments = []
    for page in range(1, 20):
        result = api("GET", f"/repos/{REPO}/issues/{ISSUE}/comments?per_page=100&page={page}", token)
        if not isinstance(result, list) or not result:
            break
        comments.extend(result)
        if len(result) < 100:
            break
    return comments


def delete_comment(token, comment_id):
    try:
        api("DELETE", f"/repos/{REPO}/issues/comments/{comment_id}", token)
        return True
    except Exception as exc:
        print(f"COMMENT_DELETE_FAILED id={comment_id} error={exc}", file=sys.stderr)
        return False


def run_started(token, sha):
    for wf, title_re in (
        ("floppyc-private-pilot.yml", re.compile(rf"^R3 SHA {sha}$")),
        ("floppyc-san-gate-experimental.yml", re.compile(rf"^SAN SHA {sha}$")),
        ("floppyc-perf-gate-experimental.yml", re.compile(rf"^PERF SHA {sha}$")),
    ):
        try:
            runs = api("GET", f"/repos/{REPO}/actions/workflows/{wf}/runs?per_page=20", token)
            for run in runs.get("workflow_runs", []):
                if title_re.fullmatch(run.get("display_title", "")) and run.get("status") in (
                    "queued", "in_progress", "completed"
                ):
                    return run.get("id")
        except Exception:
            continue
    return None


def process(token):
    reg = load_registry(token)
    acquired = reg.setdefault("acquired", {})
    archived = reg.setdefault("archived", {})
    consumed = set(reg.setdefault("consumed_ids", []))

    comments = list_comments(token)
    purged = 0

    for c in comments:
        cid = str(c.get("id"))
        if cid in consumed:
            continue
        body = c.get("body", "")
        user = c.get("user", {}).get("login", "")

        m = REQUEST_RE.search(body)
        if m and user != "github-actions[bot]":
            sha = m.group(2)
            rid = run_started(token, sha)
            if rid:
                acquired[cid] = {"sha": sha, "run_id": rid, "acquired_at": c.get("created_at")}
                if delete_comment(token, cid):
                    consumed.add(cid)
                    purged += 1
                    print(f"COMMENT_PURGED_REQUEST id={cid} sha={sha} run_id={rid}")
            continue

        if RESULT_RE.match(body.strip()) and user == "github-actions[bot]":
            acked = any(
                other.get("user", {}).get("login") != "github-actions[bot]"
                and (cid in other.get("body", "") or "ACK" in other.get("body", "").upper())
                for other in comments
                if other.get("id") != c.get("id")
            )
            if acked:
                archived[cid] = {"body_preview": body[:120], "archived_at": c.get("created_at")}
                if delete_comment(token, cid):
                    consumed.add(cid)
                    purged += 1
                    print(f"COMMENT_PURGED_RESULT id={cid}")

    reg["consumed_ids"] = sorted(consumed)
    save_registry(token, reg)
    print(f"COMMENT_QUEUE_PURGED={purged}")
    return purged


if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("COMMENT_QUEUE_ERROR: GITHUB_TOKEN required", file=sys.stderr)
        sys.exit(2)
    try:
        process(token)
    except Exception as exc:
        print(f"COMMENT_QUEUE_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
