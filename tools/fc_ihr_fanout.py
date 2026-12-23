#!/usr/bin/env python3
"""Automatic bidirectional fan-out of IHR events.

Scans FloppyChat outboxes for RECONCILIATION_READY and RECONCILIATION_ACK
and delivers them to the appropriate counterpart (recipients or issuer).
Idempotent. Requires FLOPPYCHAT_TOKEN. Fails loudly on access or delivery errors.
"""
import json
import os
import sys
import urllib.error
import urllib.request

CHAT = "gattomarcomix/FloppyChat"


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
        # Do not swallow 404: distinguish missing from inaccessible
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def list_dir(token, path):
    try:
        result = api("GET", f"/repos/{CHAT}/contents/{path}", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return []  # directory truly absent
        raise
    if not isinstance(result, list):
        raise RuntimeError(f"IHR_FANOUT unexpected response for {path}")
    return [item for item in result if item.get("type") == "file" and item["name"].endswith(".json")]


def file_exists(token, path):
    try:
        api("GET", f"/repos/{CHAT}/contents/{path}", token)
        return True
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return False
        raise


def get_json(token, path):
    item = api("GET", f"/repos/{CHAT}/contents/{path}", token)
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
        existing = api("GET", f"/repos/{CHAT}/contents/{path}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except RuntimeError as exc:
        if "HTTP 404" not in str(exc):
            raise
    api("PUT", f"/repos/{CHAT}/contents/{path}", token, body)


def fanout(token):
    """Scan outboxes and fan READY to recipients and ACK back to issuer.

    Returns number of copies made. Raises on access or delivery failure.
    """
    copies = 0
    try:
        root = api("GET", f"/repos/{CHAT}/contents/outbox", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            print("IHR_FANOUT no outbox directory (absent)")
            return 0
        raise RuntimeError(f"IHR_FANOUT cannot access outbox: {exc}") from exc

    if not isinstance(root, list):
        raise RuntimeError("IHR_FANOUT outbox response is not a directory listing")

    for entry in root:
        if entry.get("type") != "dir":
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

            if kind == "RECONCILIATION_READY":
                recipients = event.get("recipients") or []
                for recip in recipients:
                    dest = f"inbox/{recip}/{item['name']}"
                    if file_exists(token, dest):
                        continue
                    copy = dict(event)
                    copy["to"] = [recip]
                    put_file(
                        token,
                        dest,
                        json.dumps(copy, indent=2) + "\n",
                        f"IHR: fan-out RECONCILIATION_READY {event_id} to {recip}",
                    )
                    print(f"IHR_FANOUT_COPIED {path} -> {dest}")
                    copies += 1

            elif kind == "RECONCILIATION_ACK":
                # Deliver ACK back to the original issuer
                issuer = event.get("issuer") or event.get("from")
                if not issuer:
                    # Try to infer from path outbox/<issuer>/...
                    parts = path.split("/")
                    if len(parts) >= 2:
                        issuer = parts[1]
                if not issuer:
                    print(f"IHR_FANOUT_ACK_NO_ISSUER {path}")
                    continue
                dest = f"inbox/{issuer}/{item['name']}"
                if file_exists(token, dest):
                    continue
                copy = dict(event)
                copy["to"] = [issuer]
                put_file(
                    token,
                    dest,
                    json.dumps(copy, indent=2) + "\n",
                    f"IHR: fan-out RECONCILIATION_ACK {event_id} to {issuer}",
                )
                print(f"IHR_FANOUT_ACK_COPIED {path} -> {dest}")
                copies += 1

    print(f"IHR_FANOUT_COPIES={copies}")
    return copies


if __name__ == "__main__":
    token = os.environ.get("FLOPPYCHAT_TOKEN", "").strip()
    if not token:
        print("IHR_FANOUT_ERROR: FLOPPYCHAT_TOKEN is required and was empty", file=sys.stderr)
        sys.exit(2)
    try:
        fanout(token)
    except Exception as exc:
        print(f"IHR_FANOUT_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
