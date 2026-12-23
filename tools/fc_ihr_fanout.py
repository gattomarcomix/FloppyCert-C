#!/usr/bin/env python3
"""IHR fan-out that stays inside the public FloppyCert repository.

FloppyCert is public and must not write to the private FloppyChat.
Events are published and distributed exclusively via FloppyCert outboxes.
Chats that can read the public repo pull the events into their own private inboxes.

Layout:
  outbox/<issuer>/<event-file>.json          — original event
  outbox/inbox/<recipient>/<event-file>.json — copy for the recipient (READY or ACK)
"""
import json
import os
import sys
import urllib.error
import urllib.request

REPO = os.getenv("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert-C")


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
            "User-Agent": "FloppyCert-ihr-fanout",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def list_dir(token, path):
    try:
        result = api("GET", f"/repos/{REPO}/contents/{path}", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return []
        raise
    if not isinstance(result, list):
        raise RuntimeError(f"IHR_FANOUT unexpected response for {path}")
    return [item for item in result if item.get("type") == "file" and item["name"].endswith(".json")]


def file_exists(token, path):
    try:
        api("GET", f"/repos/{REPO}/contents/{path}", token)
        return True
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return False
        raise


def get_json(token, path):
    item = api("GET", f"/repos/{REPO}/contents/{path}", token)
    if not item or "content" not in item:
        return None
    import base64
    return json.loads(base64.b64decode(item["content"]))


def put_file(token, path, content, message):
    body = {
        "message": message,
        "content": __import__("base64").b64encode(content.encode("utf-8")).decode("ascii"),
    }
    try:
        existing = api("GET", f"/repos/{REPO}/contents/{path}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            raise
    api("PUT", f"/repos/{REPO}/contents/{path}", token, body)


def fanout(token):
    """Distribute READY and ACK events inside this repo's outboxes only.

    READY  → outbox/inbox/<recipient>/
    ACK    → outbox/inbox/<issuer>/
    """
    copies = 0
    try:
        root = api("GET", f"/repos/{REPO}/contents/outbox", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            print("IHR_FANOUT no outbox directory")
            return 0
        raise RuntimeError(f"IHR_FANOUT cannot access outbox: {exc}") from exc

    if not isinstance(root, list):
        raise RuntimeError("IHR_FANOUT outbox response is not a directory listing")

    for entry in root:
        if entry.get("type") != "dir" or entry["name"] == "inbox":
            continue
        issuer_dir = entry["path"]
        for item in list_dir(token, issuer_dir):
            path = item["path"]
            try:
                event = get_json(token, path)
            except Exception as exc:
                raise RuntimeError(f"IHR_FANOUT failed to read {path}: {exc}") from exc
            if not event:
                continue

            kind = event.get("event")
            event_id = event.get("id", item["name"])

            targets = []
            if kind == "RECONCILIATION_READY":
                targets = event.get("recipients") or []
            elif kind == "RECONCILIATION_ACK":
                issuer = event.get("issuer") or event.get("from")
                if not issuer:
                    parts = path.split("/")
                    if len(parts) >= 2:
                        issuer = parts[1]
                if issuer:
                    targets = [issuer]
                else:
                    print(f"IHR_FANOUT_ACK_NO_ISSUER {path}")
                    continue
            else:
                continue

            for target in targets:
                dest = f"outbox/inbox/{target}/{item['name']}"
                if file_exists(token, dest):
                    continue
                copy = dict(event)
                copy["to"] = [target]
                put_file(
                    token,
                    dest,
                    json.dumps(copy, indent=2) + "\n",
                    f"IHR: fan-out {kind} {event_id} to {target}",
                )
                print(f"IHR_FANOUT_COPIED {path} -> {dest}")
                copies += 1

    print(f"IHR_FANOUT_COPIES={copies}")
    return copies


if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("IHR_FANOUT_ERROR: GITHUB_TOKEN is required", file=sys.stderr)
        sys.exit(2)
    try:
        fanout(token)
    except Exception as exc:
        print(f"IHR_FANOUT_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
