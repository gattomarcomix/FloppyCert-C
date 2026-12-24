#!/usr/bin/env python3
"""FC011 worker. Classify, dispatch, associate run_id. Handles 204 and missing SHA."""
import json
import os
import sys
import time
import urllib.request
import urllib.error

REGISTRY = "registry/fc011_requests.json"

def api(method, path, token, payload=None):
    """API call that tolerates 204 No Content."""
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

def find_new_run(token, repo, workflow, sha, before_ids):
    for _ in range(10):
        time.sleep(3)
        runs = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=10", token)
        for r in runs.get("workflow_runs", []):
            if r["id"] not in before_ids and sha in (r.get("display_title") or ""):
                return r["id"]
    return None

def dispatch(token, repo, workflow, sha, extra_inputs=None):
    before = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=10", token)
    before_ids = {r["id"] for r in before.get("workflow_runs", [])}
    inputs = {"source_sha": sha}
    if extra_inputs:
        inputs.update(extra_inputs)
    api("POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", token, {
        "ref": "main",
        "inputs": inputs
    })
    return find_new_run(token, repo, workflow, sha, before_ids)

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
        test_name = r.get("test")  # optional specific test
        if not sha:
            print(f"FC011_HOLD id={r.get('id')} reason=missing_sha")
            r["hold_reason"] = "missing_sha"
            changed = True
            continue
        # Choose workflow / inputs based on service
        if service == "CERT":
            wf = "floppyc-private-pilot.yml"
            extra = {}
        else:
            # DEV_TEST: still R3 for now, but pass test name if present
            wf = "floppyc-private-pilot.yml"
            extra = {"test": test_name} if test_name else {}
        print(f"FC011_DISPATCHING id={r.get('id')} sha={sha} service={service} workflow={wf}")
        try:
            run_id = dispatch(token, repo, wf, sha, extra)
        except Exception as exc:
            print(f"FC011_DISPATCH_ERROR id={r.get('id')} error={type(exc).__name__}: {exc}")
            r["last_error"] = str(exc)
            changed = True
            continue
        if run_id:
            r["state"] = "RUNNING"
            r["run_id"] = run_id
            r["dispatched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            print(f"FC011_DISPATCHED id={r.get('id')} run_id={run_id}")
            changed = True
        else:
            print(f"FC011_DISPATCH_NO_RUN id={r.get('id')}")
            r["last_error"] = "dispatch_accepted_but_no_run_observed"
            changed = True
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
