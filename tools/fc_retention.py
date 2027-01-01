#!/usr/bin/env python3
"""Retention and quarantine for operational messages.

Public FloppyCert outboxes are always maintained (no private access needed).
FloppyChat is maintained only when FLOPPYCHAT_TOKEN is present and has write access.

Rules:
- Quarantine after QUARANTINE_DAYS (default 3).
- Delete from current branch after PURGE_DAYS from quarantine (default 7).
- Never quarantine: unacquired messages, pending certifications, unresolved failures.
- Multi-recipient messages wait for all expected receipts.
- Essential receipt is kept in a compact registry. Git history retains deleted files.

Configurable via environment:
  FC_QUARANTINE_DAYS (default 3)
  FC_PURGE_DAYS (default 7)
"""
import copy
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

CERT_REPO = os.environ.get("GITHUB_REPOSITORY")
HUB = "gattomarcomix/FloppyCert"
if CERT_REPO not in {HUB, HUB + "-A", HUB + "-B", HUB + "-C"}:
    raise RuntimeError("RETENTION: invalid instance identity")
CHAT_REPO = "gattomarcomix/FloppyChat"
QUARANTINE_DAYS = int(os.getenv("FC_QUARANTINE_DAYS", "3"))
PURGE_DAYS = int(os.getenv("FC_PURGE_DAYS", "7"))
RECEIPT_PATH = "registry/retention_receipts.json"

PROTECTED_STATUSES = {"PENDING", "FAIL", "FAILED", "HOLD", "UNRESOLVED", "ACTIVE"}
PROTECTED_EVENTS = {"CERT_REQUEST", "CERTIFICATION_PENDING", "FAILURE", "FAIL"}


def observe_budget(method, token, response):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    alias = next((key for key in ("GITHUB_TOKEN", "FLOPPYC_REPO_TOKEN", "FLOPPYCHAT_TOKEN")
                  if token and token == os.getenv(key)), "other")
    headers = response.headers
    fields = ("Resource", "Limit", "Remaining", "Used", "Reset")
    budget = " ".join(f"{key}={headers.get('X-RateLimit-' + key, '?')}" for key in fields)
    print(f"T27_R2 fc_retention {alias} {method} {response.code} {budget}", file=sys.stderr)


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
            "User-Agent": "FloppyCert-retention",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        from fc_api_budget import observe
        with observe("fc_retention", req, token) as record:
            with urllib.request.urlopen(req, timeout=30) as resp:
                record(resp)
                raw = resp.read()
                return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def now():
    return datetime.now(timezone.utc)


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def is_protected(event):
    """Never quarantine unacquired, pending certs, or unresolved failures."""
    if not isinstance(event, dict):
        return True
    status = str(event.get("status", "")).upper()
    etype = str(event.get("event") or event.get("type") or "").upper()
    if status in PROTECTED_STATUSES or etype in PROTECTED_EVENTS:
        return True
    if event.get("acquired") is False or event.get("consumed") is False:
        return True
    recipients = event.get("recipients") or []
    if recipients and event.get("event") == "RECONCILIATION_READY":
        if not event.get("all_acked"):
            return True
    return False


def list_dir(token, repo, path):
    try:
        result = api("GET", f"/repos/{repo}/contents/{path}", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return []
        raise
    if not isinstance(result, list):
        return []
    return [i for i in result if i.get("type") == "file"]


def get_json(token, repo, path):
    item = api("GET", f"/repos/{repo}/contents/{path}", token)
    if not item or "content" not in item:
        return None
    import base64
    try:
        return json.loads(base64.b64decode(item["content"]))
    except Exception:
        return None


def file_age(token, repo, path, event):
    """Prefer message timestamp, else last commit date of the path."""
    if isinstance(event, dict):
        ts = parse_ts(event.get("timestamp") or event.get("created_at"))
        if ts:
            return ts
    try:
        commits = api("GET", f"/repos/{repo}/commits?path={path}&per_page=1", token)
        if isinstance(commits, list) and commits:
            return parse_ts(commits[0].get("commit", {}).get("committer", {}).get("date"))
    except Exception:
        pass
    return None


def delete_file(token, repo, path):
    try:
        item = api("GET", f"/repos/{repo}/contents/{path}", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return False
        raise
    sha = item.get("sha")
    if not sha:
        return False
    api("DELETE", f"/repos/{repo}/contents/{path}", token, {
        "message": f"retention: purge {path}",
        "sha": sha,
    })
    return True


def move_to_quarantine(token, repo, src, dest_dir):
    try:
        item = api("GET", f"/repos/{repo}/contents/{src}", token)
    except RuntimeError:
        return False
    if not item or "content" not in item:
        return False
    name = src.rsplit("/", 1)[-1]
    dest = f"{dest_dir}/{name}"
    body = {
        "message": f"retention: quarantine {src}",
        "content": item["content"],
    }
    try:
        existing = api("GET", f"/repos/{repo}/contents/{dest}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            return False
    api("PUT", f"/repos/{repo}/contents/{dest}", token, body)
    delete_file(token, repo, src)
    return True


def load_receipts(token):
    try:
        data = get_json(token, CERT_REPO, RECEIPT_PATH)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"quarantined": [], "purged": []}


def save_receipts(token, data):
    body = {
        "message": "chore: update retention receipts",
        "content": __import__("base64").b64encode(
            (json.dumps(data, indent=2) + "\n").encode("utf-8")
        ).decode("ascii"),
    }
    try:
        existing = api("GET", f"/repos/{CERT_REPO}/contents/{RECEIPT_PATH}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except Exception:
        pass
    api("PUT", f"/repos/{CERT_REPO}/contents/{RECEIPT_PATH}", token, body)


def process_repo(token, repo, roots, receipts):
    q_count = 0
    p_count = 0
    quarantine_root = "quarantine"
    cutoff_q = now() - timedelta(days=QUARANTINE_DAYS)
    cutoff_p = now() - timedelta(days=QUARANTINE_DAYS + PURGE_DAYS)

    for root in roots:
        try:
            listing = api("GET", f"/repos/{repo}/contents/{root}", token)
        except RuntimeError as exc:
            if "HTTP 404" in str(exc):
                continue
            listing = list_dir(token, repo, root)
        dirs = [e["path"] for e in listing if isinstance(listing, list) and e.get("type") == "dir"] if isinstance(listing, list) else []
        files = [e for e in listing if e.get("type") == "file"] if isinstance(listing, list) else []
        candidates = [(root, files)] + [(d, list_dir(token, repo, d)) for d in dirs]

        for base, files in candidates:
            for f in files:
                path = f["path"]
                if path.endswith((".gitkeep", "README.md", "consumed.json")):
                    continue
                event = get_json(token, repo, path) if path.endswith(".json") else None
                if is_protected(event):
                    continue
                ts = file_age(token, repo, path, event)
                if ts is None:
                    continue

                if base.startswith(quarantine_root) and ts < cutoff_p:
                    if delete_file(token, repo, path):
                        receipts.setdefault("purged", []).append({
                            "path": path,
                            "repo": repo,
                            "purged_at": now().isoformat(),
                            "id": (event or {}).get("id"),
                        })
                        p_count += 1
                        print(f"RETENTION_PURGED {repo}/{path}")
                elif not base.startswith(quarantine_root) and ts < cutoff_q:
                    dest = f"{quarantine_root}/{base}"
                    if move_to_quarantine(token, repo, path, dest):
                        receipts.setdefault("quarantined", []).append({
                            "path": path,
                            "repo": repo,
                            "quarantined_at": now().isoformat(),
                            "id": (event or {}).get("id"),
                        })
                        q_count += 1
                        print(f"RETENTION_QUARANTINED {repo}/{path}")

    return q_count, p_count


def main():
    cert_token = os.environ.get("GITHUB_TOKEN", "").strip()
    chat_token = os.environ.get("FLOPPYCHAT_TOKEN", "").strip() if CERT_REPO == HUB else ""
    if not cert_token:
        print("RETENTION_ERROR: GITHUB_TOKEN required", file=sys.stderr)
        sys.exit(2)

    receipts = load_receipts(cert_token)
    original = copy.deepcopy(receipts)
    roots = ["outbox"] if CERT_REPO == HUB else ["outbox", "quarantine"]
    q1, p1 = process_repo(cert_token, CERT_REPO, roots, receipts)

    q2 = p2 = 0
    if chat_token:
        try:
            q2, p2 = process_repo(chat_token, CHAT_REPO, ["broadcast", "inbox", "outbox"], receipts)
        except Exception as exc:
            print(f"RETENTION_CHAT_SKIPPED {exc}", file=sys.stderr)
    else:
        print("RETENTION_CHAT_SKIPPED no FLOPPYCHAT_TOKEN (public outboxes still maintained)")

    if receipts != original:
        save_receipts(cert_token, receipts)
    print(f"RETENTION_QUARANTINED={q1 + q2} RETENTION_PURGED={p1 + p2}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"RETENTION_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
