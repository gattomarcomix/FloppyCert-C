#!/usr/bin/env python3
"""IHR fan-out with queue semantics.

Public outboxes are message queues, not permanent archives.
Lifecycle: PUBLISHED → DELIVERED → CONSUMED → ACKNOWLEDGED → PURGED.

Only authorized metadata is stored. After all recipients have acknowledged,
the event files are deleted and the ID is recorded in a compact consumed registry
for deduplication and traceability.

Layout:
  outbox/<issuer>/<event-file>.json
  outbox/inbox/<recipient>/<event-file>.json
  outbox/consumed.json          # compact list of fully consumed event IDs
"""
import json
import os
import sys
import urllib.error
import urllib.request

REPOSITORIES = {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}
REPO = os.getenv("GITHUB_REPOSITORY")

def require_repository():
    if REPO not in REPOSITORIES:
        raise ValueError("IHR_BLOCKED_REPOSITORY_IDENTITY")
CONSUMED_PATH = "outbox/consumed.json"
PURGE_PATH = "outbox/purge_pending.json"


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
        from fc_api_budget import observe
        with observe("fc_ihr_fanout", req, token) as record:
            with urllib.request.urlopen(req, timeout=30) as resp:
                record(resp)
                raw = resp.read()
                return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def tree_entries(token, tree_sha):
    result = api("GET", f"/repos/{REPO}/git/trees/{tree_sha}", token)
    if result.get("truncated") is not False or not isinstance(result.get("tree"), list):
        raise RuntimeError("IHR_FANOUT_INCOMPLETE_TREE")
    return result["tree"]


def directory_entries(token, path, root_sha):
    tree_sha = root_sha
    for component in path.split("/"):
        matches = [item for item in tree_entries(token, tree_sha)
                   if item["path"] == component]
        if not matches:
            return []
        if len(matches) != 1 or matches[0]["type"] != "tree":
            raise RuntimeError(f"IHR_FANOUT_INVALID_DIRECTORY:{path}")
        tree_sha = matches[0]["sha"]
    return [{"name": item["path"], "path": path + "/" + item["path"],
             "type": "dir" if item["type"] == "tree" else "file",
             "sha": item["sha"]}
            for item in tree_entries(token, tree_sha)
            if item["type"] == "tree" or
               (item["type"] == "blob" and item["mode"] in ("100644", "100755"))]


def list_dir(token, path, root_sha):
    return [item for item in directory_entries(token, path, root_sha)
            if item["type"] == "file" and item["name"].endswith(".json")]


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


def delete_file(token, path, expected_sha=None):
    try:
        item = api("GET", f"/repos/{REPO}/contents/{path}", token)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return
        raise
    sha = item.get("sha")
    if not sha:
        raise RuntimeError("IHR_MISSING_DELETE_SHA")
    if expected_sha is not None and sha != expected_sha:
        raise RuntimeError(f"IHR_PURGE_FILE_CHANGED:{path}")
    api("DELETE", f"/repos/{REPO}/contents/{path}", token, {
        "message": f"IHR: purge consumed event {path}",
        "sha": sha,
    })


def load_consumed(token):
    try:
        data = get_json(token, CONSUMED_PATH)
        ids = data.get("ids") if isinstance(data, dict) else data
        if isinstance(ids, list) and all(isinstance(eid, str) and eid for eid in ids):
            return set(ids)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return set()
        raise
    raise RuntimeError("IHR_FANOUT_INVALID_CONSUMED_REGISTRY")


def save_consumed(token, ids):
    body = {"ids": sorted(ids)}
    put_file(
        token,
        CONSUMED_PATH,
        json.dumps(body, indent=2) + "\n",
        "IHR: update consumed registry",
    )


def resume_purge(token, consumed):
    try:
        pending = get_json(token, PURGE_PATH)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return
        raise
    if not isinstance(pending, dict):
        raise RuntimeError("IHR_INVALID_PURGE_JOURNAL")
    eid = pending.get("id")
    paths = pending.get("paths")
    expected = pending.get("expected_shas")
    if (not isinstance(eid, str) or not eid or not isinstance(paths, list)
            or not paths or any(not isinstance(p, str) or
                not p.startswith("outbox/") or not p.endswith(".json") or
                len(p.split("/")) < 3 or
                any(part in ("", ".", "..") for part in p.split("/"))
                for p in paths)):
        raise RuntimeError("IHR_INVALID_PURGE_JOURNAL")
    if (not isinstance(expected, dict) or set(expected) != set(paths)
            or any(not isinstance(sha, str) or len(sha) != 40 or
                   any(c not in "0123456789abcdef" for c in sha)
                   for sha in expected.values())):
        raise RuntimeError("IHR_INVALID_PURGE_SHA_MAP")
    consumed.add(eid)
    save_consumed(token, consumed)
    for path in paths:
        delete_file(token, path, expected[path])
    delete_file(token, PURGE_PATH)


def journal_purge(token, eid, paths, consumed):
    if file_exists(token, PURGE_PATH):
        raise RuntimeError("IHR_PURGE_ALREADY_PENDING")
    expected = {}
    for path in sorted(set(paths)):
        try:
            item = api("GET", f"/repos/{REPO}/contents/{path}", token)
        except RuntimeError as exc:
            if "HTTP 404" in str(exc):
                continue
            raise
        expected[path] = item["sha"]
    if not expected:
        raise RuntimeError("IHR_EMPTY_PURGE")
    body = {"id": eid, "paths": sorted(expected), "expected_shas": expected}
    api("PUT", f"/repos/{REPO}/contents/{PURGE_PATH}", token, {
        "branch": "main",
        "message": "IHR: persist pending purge",
        "content": __import__("base64").b64encode(
            (json.dumps(body) + "\n").encode("utf-8")).decode("ascii"),
    })
    resume_purge(token, consumed)


def fanout(token):
    require_repository()
    """Distribute, track acknowledgements, and purge fully consumed events."""
    copies = 0
    purged = 0
    consumed = load_consumed(token)
    resume_purge(token, consumed)

    head = api("GET", f"/repos/{REPO}/git/ref/heads/main", token)["object"]["sha"]
    root_sha = api("GET", f"/repos/{REPO}/git/commits/{head}", token)["tree"]["sha"]
    root = directory_entries(token, "outbox", root_sha)

    # Collect events separately so READY and ACK with the same id do not overwrite
    readys = {}   # id -> info
    acks = {}     # id -> list of info (multiple recipients may ACK)

    for entry in root:
        if entry.get("type") != "dir" or entry["name"] in ("inbox",):
            continue
        issuer_dir = entry["path"]
        for item in list_dir(token, issuer_dir, root_sha):
            path = item["path"]
            try:
                event = get_json(token, path)
            except Exception as exc:
                raise RuntimeError(f"IHR_FANOUT failed to read {path}: {exc}") from exc
            if not event:
                continue
            kind = event.get("event")
            eid = event.get("id", item["name"])
            if eid in consumed:
                continue
            if kind not in ("RECONCILIATION_READY", "RECONCILIATION_ACK"):
                continue

            targets = []
            if kind == "RECONCILIATION_READY":
                targets = event.get("recipients") or []
            elif kind == "RECONCILIATION_ACK":
                issuer = event.get("issuer") or event.get("from")
                if not issuer:
                    parts = path.split("/")
                    if len(parts) >= 2:
                        issuer = parts[1]
                targets = [issuer] if issuer else []

            info = {
                "kind": kind,
                "path": path,
                "name": item["name"],
                "targets": targets,
                "event": event,
            }
            if kind == "RECONCILIATION_READY":
                if eid in readys:
                    raise RuntimeError(f"IHR_FANOUT_DUPLICATE_READY:{eid}")
                readys[eid] = info
            else:
                acks.setdefault(eid, []).append(info)

    # Fan-out undelivered copies
    for eid, info in readys.items():
        for target in info["targets"]:
            dest = f"outbox/inbox/{target}/{info['name']}"
            if file_exists(token, dest):
                continue
            copy = dict(info["event"])
            copy["to"] = [target]
            put_file(
                token,
                dest,
                json.dumps(copy, indent=2) + "\n",
                f"IHR: fan-out RECONCILIATION_READY {eid} to {target}",
            )
            print(f"IHR_FANOUT_COPIED {info['path']} -> {dest}")
            copies += 1

    for eid, ack_list in acks.items():
        for info in ack_list:
            for target in info["targets"]:
                dest = f"outbox/inbox/{target}/{info['name']}"
                if file_exists(token, dest):
                    continue
                copy = dict(info["event"])
                copy["to"] = [target]
                put_file(
                    token,
                    dest,
                    json.dumps(copy, indent=2) + "\n",
                    f"IHR: fan-out RECONCILIATION_ACK {eid} to {target}",
                )
                print(f"IHR_FANOUT_COPIED {info['path']} -> {dest}")
                copies += 1

    # Purge READY events that have been acknowledged by all recipients
    for eid, info in list(readys.items()):
        recipients = set(info["targets"])
        if not recipients:
            continue
        # Count distinct recipients that have ACKed this id
        acked_recipients = set()
        for ack_info in acks.get(eid, []):
            recip = ack_info["event"].get("recipient")
            if recip:
                acked_recipients.add(recip)
            else:
                # Fallback: treat any ACK of this id as covering one recipient
                acked_recipients.add(ack_info["path"])
        if recipients.issubset(acked_recipients):
            # Purge READY original and inbox copies
            paths = [info["path"]]
            paths.extend(f"outbox/inbox/{target}/{info['name']}" for target in recipients)
            for ack_info in acks.get(eid, []):
                paths.append(ack_info["path"])
                paths.extend(f"outbox/inbox/{target}/{ack_info['name']}"
                             for target in ack_info["targets"])
            journal_purge(token, eid, paths, consumed)
            purged += 1
            print(f"IHR_PURGED {eid}")

    if consumed:
        save_consumed(token, consumed)

    print(f"IHR_FANOUT_COPIES={copies}")
    print(f"IHR_PURGED={purged}")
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
