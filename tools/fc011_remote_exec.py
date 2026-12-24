#!/usr/bin/env python3
"""FC011 worker. Classify, dispatch once, associate run_id. Idempotent."""
import json
import os
import sys
import time
import urllib.request
import urllib.error

REGISTRY = "registry/fc011_requests.json"

def api(method, path, token, payload=None):
    url = "https://api.github.com" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "FloppyCert-FC011",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
            if resp.status == 204 or not body:
                return {}
            return json.loads(body.decode())
    except urllib.error.HTTPError as e:
        if e.code == 204:
            return {}
        raise

def persist(data, token, repo):
    body = {"message": "chore: FC011 update", "content": __import__("base64").b64encode((json.dumps(data, indent=2)+"\n").encode()).decode()}
    try:
        existing = api("GET", f"/repos/{repo}/contents/{REGISTRY}", token)
        if existing and "sha" in existing:
            body["sha"] = existing["sha"]
    except Exception:
        pass
    api("PUT", f"/repos/{repo}/contents/{REGISTRY}", token, body)

def find_run(token, repo, workflow, sha):
    runs = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=15", token)
    for r in runs.get("workflow_runs", []):
        if sha in (r.get("display_title") or ""):
            return r["id"]
    return None

def main():
    if len(sys.argv) < 2 or sys.argv[1] != "process":
        print("FC011_FAIL: only process is supported", file=sys.stderr)
        return 2
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("FC011_FAIL: GITHUB_TOKEN required", file=sys.stderr)
        return 2
    repo = os.getenv("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert-C")
    try:
        with open(REGISTRY, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"FC011_FAIL: cannot read registry: {exc}", file=sys.stderr)
        return 2

    # Only process PENDING that have never been dispatched
    candidates = [r for r in data.get("requests") or []
                  if r.get("state") == "PENDING" and not r.get("dispatched_at")]
    print(f"FC011_CANDIDATES={len(candidates)}")
    changed = False
    for r in candidates:
        sha = r.get("sha")
        if not sha:
            print(f"FC011_HOLD id={r.get('id')} reason=missing_sha")
            r["hold_reason"] = "missing_sha"
            changed = True
            continue
        service = r.get("service", "DEV_TEST")
        # For now both use R3; test-specific routing is not yet supported by the workflow
        wf = "floppyc-private-pilot.yml"
        print(f"FC011_DISPATCHING id={r.get('id')} sha={sha} service={service}")
        # Mark as dispatched BEFORE the call to prevent duplicates even if we crash
        r["dispatched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        r["dispatch_workflow"] = wf
        changed = True
        try:
            api("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", token, {
                "ref": "main",
                "inputs": {"source_sha": sha}
            })
        except Exception as exc:
            print(f"FC011_DISPATCH_ERROR id={r.get('id')} error={exc}")
            r["last_error"] = str(exc)
            continue
        # Try to observe the run (best effort, longer window)
        run_id = None
        for _ in range(12):
            time.sleep(5)
            run_id = find_run(token, repo, wf, sha)
            if run_id:
                break
        if run_id:
            r["state"] = "RUNNING"
            r["run_id"] = run_id
            print(f"FC011_DISPATCHED id={r.get('id')} run_id={run_id}")
        else:
            print(f"FC011_DISPATCHED_NO_RUN_YET id={r.get('id')} (will not re-dispatch)")
            r["state"] = "DISPATCHED_UNCONFIRMED"
    if changed:
        persist(data, token, repo)
    print("FC011_PROCESS_DONE")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FC011_FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
