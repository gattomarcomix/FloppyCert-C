#!/usr/bin/env python3
"""FC011 on FloppyCert-C. Fail-closed. Persists classification. Does not claim RUNNING."""
import json
import os
import sys
import urllib.request

REGISTRY = "registry/fc011_requests.json"

def persist(data):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("FC011_FAIL: GITHUB_TOKEN required to persist", file=sys.stderr)
        return False
    repo = os.getenv("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert-C")
    body = {"message": "chore: update FC011 classification", "content": __import__("base64").b64encode((json.dumps(data, indent=2)+"\n").encode()).decode()}
    try:
        req = urllib.request.Request("https://api.github.com/repos/"+repo+"/contents/"+REGISTRY, headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer "+token, "User-Agent": "FloppyCert-FC011"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            existing = json.loads(resp.read())
            if existing and "sha" in existing:
                body["sha"] = existing["sha"]
    except Exception:
        pass
    put = urllib.request.Request("https://api.github.com/repos/"+repo+"/contents/"+REGISTRY, data=json.dumps(body).encode(), method="PUT", headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer "+token, "Content-Type": "application/json", "User-Agent": "FloppyCert-FC011"})
    with urllib.request.urlopen(put, timeout=30):
        return True

def main():
    if len(sys.argv) < 2 or sys.argv[1] != "process":
        print("FC011_FAIL: only process is local; submit and receipt go to the hub", file=sys.stderr)
        return 2
    try:
        with open(REGISTRY, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"FC011_FAIL: cannot read registry: {exc}", file=sys.stderr)
        return 2
    pending = [r for r in data.get("requests") or [] if r.get("state") == "PENDING"]
    print(f"FC011_PENDING={len(pending)}")
    changed = False
    for r in pending:
        cls = "USE_FC008" if r.get("service") == "CERT" else "DISPATCH_REQUIRED"
        if r.get("classification") != cls:
            r["classification"] = cls
            changed = True
        print(json.dumps({"event": "FC011_" + cls, "id": r.get("id"), "sha": r.get("sha"), "group": "C"}))
    if changed:
        persist(data)
    print("FC011_PROCESS_DONE")
    print("state remains PENDING until a run_id exists")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FC011_FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
