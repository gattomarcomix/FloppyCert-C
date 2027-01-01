#!/usr/bin/env python3
"""FC012 — Issue #1 as a consumable queue.

Rules:
- Delete a comment only after a persistent receipt is saved.
- Keep pending, unprocessed, or receipt-less comments.
- Deduplicate by comment ID.
- Never drop BUILD_FAIL, SAN_FAIL, PERF_FAIL: archive the full body first.
- Historical consumed comments are cleaned immediately.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPO = os.getenv("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert")
REGISTRY_PATH = "registry/comment_queue.json"
ISSUE = 1
GATE_FAIL = ("BUILD_FAIL", "SAN_FAIL", "PERF_FAIL")
TERMINAL = GATE_FAIL + ("WORKFLOW_FAIL", "PERF_PASS", "PERF_BLOCKED", "R3_PASS")
KEEP_PREFIXES = ("FC009", "LINE-", "BG001", "CORRECTION", "Follow-up", "Correction")


def api(method, url, token, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com" + url,
        data=data,
        method=method,
        headers={
            "Accept": ("application/vnd.github.object+json" if method == "GET" and url == f"/repos/{REPO}/contents/{REGISTRY_PATH}?ref=main" else "application/vnd.github+json"),
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-FC012",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        from fc_api_budget import observe
        with observe("fc_comment_queue", req, token) as record:
            with urllib.request.urlopen(req, timeout=45) as resp:
                record(resp)
                raw = resp.read()
                return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_registry(token):
    import base64
    item = api("GET", f"/repos/{REPO}/contents/{REGISTRY_PATH}?ref=main", token)
    sha = item.get("sha")
    if not isinstance(sha, str) or len(sha) != 40:
        raise RuntimeError("FC012 missing registry identity")
    import hashlib, re
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise RuntimeError("FC012 invalid registry identity")
    obj = item
    if item.get("encoding") == "none" and item.get("content") == "":
        obj = api("GET", f"/repos/{REPO}/git/blobs/{sha}", token)
        if obj.get("sha") != sha:
            raise RuntimeError("FC012 blob mismatch")
    if obj.get("encoding") != "base64":
        raise RuntimeError("FC012 invalid encoding")
    raw = base64.b64decode(obj["content"].replace("\n", ""), validate=True)
    if len(raw) != item.get("size") or hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != sha:
        raise RuntimeError("FC012 invalid registry bytes")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("archived"), dict) or not isinstance(data.get("consumed_ids"), list):
        raise RuntimeError("FC012 invalid registry schema")
    return data, sha


def save_registry(token, data, expected_sha):
    import base64
    body = {
        "message": "chore: FC012 comment queue receipts",
        "branch": "main",
        "sha": expected_sha,
        "content": base64.b64encode((json.dumps(data, indent=2) + "\n").encode("utf-8")).decode("ascii"),
    }
    result = api("PUT", f"/repos/{REPO}/contents/{REGISTRY_PATH}", token, body)
    observed, sha = load_registry(token)
    if observed != data or sha != result.get("content", {}).get("sha"):
        raise RuntimeError("FC012 registry readback mismatch")
    return sha


def list_comments(token):
    comments = []
    for page in range(1, 40):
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


def kind_of(body):
    first = (body or "").strip().split("\n", 1)[0].strip()
    if first.startswith("/fc008"):
        return "FC008"
    for prefix in TERMINAL:
        if first.startswith(prefix):
            return prefix
    for prefix in KEEP_PREFIXES:
        if first.startswith(prefix):
            return "KEEP"
    return "KEEP"


def receipt_for(kind, body, comment):
    """Persistent receipt. None means do not delete."""
    lines = {}
    for line in (body or "").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            lines[key.strip().lower()] = value.strip()
    if kind == "FC008":
        return {"type": "FC008", "created_at": comment.get("created_at")}
    if kind in TERMINAL:
        if not lines.get("sha") and kind != "WORKFLOW_FAIL":
            return None
        return {
            "type": kind,
            "gate": lines.get("gate"),
            "branch": lines.get("branch"),
            "sha": lines.get("sha"),
            "run_id": lines.get("run_id"),
            "conclusion": lines.get("conclusion"),
            "created_at": comment.get("created_at"),
            "body": body if kind in GATE_FAIL else body[:400],
        }
    return None


def process(token):
    reg, registry_sha = load_registry(token)
    archived = reg.setdefault("archived", {})
    consumed = set(reg.setdefault("consumed_ids", []))
    comments = list_comments(token)
    print(f"FC012_SEEN={len(comments)}")

    fc008 = [c for c in comments if kind_of(c.get("body", "")) == "FC008"]
    newest_fc008 = max((c.get("id") for c in fc008), default=None)

    purged = 0
    kept = 0
    pending_delete = []
    for c in comments:
        cid = str(c.get("id"))
        if cid in consumed:
            continue
        body = c.get("body", "")
        kind = kind_of(body)
        if kind == "KEEP":
            kept += 1
            continue
        if kind == "FC008" and c.get("id") == newest_fc008:
            kept += 1
            continue
        receipt = receipt_for(kind, body, c)
        if not receipt:
            kept += 1
            print(f"FC012_KEEP_NO_RECEIPT id={cid} kind={kind}")
            continue
        # Persist receipt first. Delete only after the registry write succeeds.
        archived[cid] = receipt
        consumed.add(cid)
        pending_delete.append((cid, kind))
        if len(pending_delete) >= 40:
            reg["consumed_ids"] = sorted(consumed)
            reg["updated_at"] = now()
            registry_sha = save_registry(token, reg, registry_sha)
            for did, dkind in pending_delete:
                if delete_comment(token, did):
                    purged += 1
                    print(f"FC012_PURGED id={did} kind={dkind}")
                else:
                    consumed.discard(did)
                    archived.pop(did, None)
                    kept += 1
            pending_delete.clear()

    if pending_delete:
        reg["consumed_ids"] = sorted(consumed)
        reg["updated_at"] = now()
        registry_sha = save_registry(token, reg, registry_sha)
        for did, dkind in pending_delete:
            if delete_comment(token, did):
                purged += 1
                print(f"FC012_PURGED id={did} kind={dkind}")
            else:
                consumed.discard(did)
                archived.pop(did, None)
                kept += 1

    # Persist only corrections after the last batch. Idle polls never write.
    if consumed != set(reg["consumed_ids"]):
        reg["consumed_ids"] = sorted(consumed)
        reg["updated_at"] = now()
        save_registry(token, reg, registry_sha)
    print(f"FC012_PURGED={purged}")
    print(f"FC012_KEPT={kept}")
    return purged


if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("FC012_FAIL: GITHUB_TOKEN required", file=sys.stderr)
        sys.exit(2)
    try:
        process(token)
    except Exception as exc:
        print(f"FC012_FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
