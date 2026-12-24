#!/usr/bin/env python3
"""FC011 on FloppyCert-C. Classify and dispatch. Associates run_id."""
import json
import os
import sys
import time
import urllib.request

REGISTRY = "registry/fc011_requests.json"
WORKFLOW_DEV = "floppyc-private-pilot.yml"   # R3 / DEV_TEST
WORKFLOW_CERT = "floppyc-private-pilot.yml"  # same workflow, different input semantics if needed

def api(method, path, token, payload=None):
    url = "https://api.github.com" + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "FloppyCert-FC011",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())

def persist(data, token, repo):
    body = {"message": "chore: FC011 dispatch update", "content": __import__("base64").b64encode((json.dumps(data, indent=2)+"\n").encode()).decode()}
    try:
        existing = api("GET", f"/repos/{repo}/contents/{REGISTRY}", token)
        body["sha"] = existing["sha"]
    except Exception:
        pass
    api("PUT", f"/repos/{repo}/contents/{REGISTRY}", token, body)

def dispatch_workflow(token, repo, workflow, sha):
    """Dispatch and return the run_id of the newly created run, or None."""
    before = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=5", token)
    before_ids = {r["id"] for r in before.get("workflow_runs", [])}
    api("POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", token, {
        "ref": "main",
        "inputs": {"source_sha": sha}
    })
    # Poll briefly for the new run
    for _ in range(8):
        time.sleep(3)
        after = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=5", token)
        for r in after.get("workflow_runs", []):
            if r["id"] not in before_ids and sha in (r.get("display_title") or ""):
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

    pending = [r for r in data.get("requests") or [] if r.get("state") == "PENDING"]
    print(f"FC011_PENDING={len(pending)}")
    changed = False
    for r in pending:
        sha = r.get("sha")
        service = r.get("service", "DEV_TEST")
        if not sha:
            print(f"FC011_SKIP id={r.get('id')} reason=no_sha")
            continue
        cls = "USE_FC008" if service == "CERT" else "DISPATCH_REQUIRED"
        r["classification"] = cls
        # Dispatch
        wf = WORKFLOW_CERT if service == "CERT" else WORKFLOW_DEV
        print(f"FC011_DISPATCHING id={r.get('id')} sha={sha} workflow={wf}")
        run_id = dispatch_workflow(token, repo, wf, sha)
        if run_id:
            r["state"] = "RUNNING"
            r["run_id"] = run_id
            r["dispatched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            print(f"FC011_DISPATCHED id={r.get('id')} run_id={run_id}")
            changed = True
        else:
            print(f"FC011_DISPATCH_FAILED id={r.get('id')} sha={sha}")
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
