#!/usr/bin/env python3
"""FC011 definitive worker.
- Early persist of dispatch intention (with optimistic concurrency via sha)
- Unique request_id propagated to workflow
- Reconcile DISPATCHED_UNCONFIRMED
- Distinguish certain API rejection from uncertain outcome
- Acquire terminal result and publish receipt
- DEV_TEST uses dedicated workflow with test selector
- CERT reuses FC008 path (posts /fc008 poll)
"""
import json
import os
import sys
import time
import urllib.request
import urllib.error

REGISTRY = "registry/fc011_requests.json"
RECEIPTS = "registry/fc011_receipts"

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
                return {"_status": resp.status}
            return json.loads(body.decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        return {"_error": True, "_status": e.code, "_body": body}

def persist(data, token, repo):
    """Optimistic concurrency: include current sha."""
    body = {"message": "chore: FC011 update", "content": __import__("base64").b64encode((json.dumps(data, indent=2)+"\n").encode()).decode()}
    existing = api("GET", f"/repos/{repo}/contents/{REGISTRY}", token)
    if existing and not existing.get("_error") and "sha" in existing:
        body["sha"] = existing["sha"]
    result = api("PUT", f"/repos/{repo}/contents/{REGISTRY}", token, body)
    if result.get("_error"):
        print(f"FC011_PERSIST_FAIL status={result.get('_status')}")
        return False
    return True

def find_run_by_request(token, repo, workflow, request_id, after_ts):
    runs = api("GET", f"/repos/{repo}/actions/workflows/{workflow}/runs?per_page=20", token)
    if runs.get("_error"):
        return None
    for r in runs.get("workflow_runs", []):
        title = r.get("display_title") or ""
        if request_id in title and r.get("created_at", "") >= after_ts:
            return r
    return None

def publish_receipt(token, repo, request):
    rid = request.get("id", "unknown")
    path = f"{RECEIPTS}/{rid}.json"
    receipt = {
        "request_id": rid,
        "sha": request.get("sha"),
        "service": request.get("service"),
        "run_id": request.get("run_id"),
        "conclusion": request.get("conclusion"),
        "state": request.get("state"),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    body = {"message": f"receipt: FC011 {rid}", "content": __import__("base64").b64encode((json.dumps(receipt, indent=2)+"\n").encode()).decode()}
    existing = api("GET", f"/repos/{repo}/contents/{path}", token)
    if existing and not existing.get("_error") and "sha" in existing:
        body["sha"] = existing["sha"]
    api("PUT", f"/repos/{repo}/contents/{path}", token, body)
    print(f"FC011_RECEIPT id={rid}")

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

    requests = data.setdefault("requests", [])
    changed = False

    # --- Reconcile DISPATCHED_UNCONFIRMED and RUNNING ---
    for r in requests:
        state = r.get("state")
        if state not in ("DISPATCHED_UNCONFIRMED", "RUNNING"):
            continue
        sha = r.get("sha")
        after = r.get("dispatched_at", "")
        wf = r.get("dispatch_workflow", "")
        req_id = r.get("id", "")
        if not sha or not after or not wf:
            continue
        run = find_run_by_request(token, repo, wf, req_id, after)
        if not run and state == "DISPATCHED_UNCONFIRMED":
            print(f"FC011_STILL_UNCONFIRMED id={req_id}")
            continue
        if run:
            r["run_id"] = run["id"]
            conclusion = run.get("conclusion")
            status = run.get("status")
            if status == "completed" and conclusion:
                r["state"] = "PASS" if conclusion == "success" else "FAIL"
                r["conclusion"] = conclusion
                publish_receipt(token, repo, r)
                print(f"FC011_TERMINAL id={req_id} conclusion={conclusion}")
            else:
                r["state"] = "RUNNING"
                print(f"FC011_RUNNING id={req_id} run_id={run['id']}")
            changed = True

    # --- Process PENDING never dispatched ---
    for r in requests:
        if r.get("state") != "PENDING" or r.get("dispatched_at"):
            continue
        sha = r.get("sha")
        service = r.get("service", "DEV_TEST")
        req_id = r.get("id", "")
        if not sha:
            print(f"FC011_HOLD id={req_id} reason=missing_sha")
            r["hold_reason"] = "missing_sha"
            changed = True
            continue

        if service == "CERT":
            # Reuse FC008: post a poll comment, do not dispatch a new workflow
            r["dispatched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            r["dispatch_workflow"] = "fc008"
            r["state"] = "DISPATCHED_UNCONFIRMED"
            persist(data, token, repo)
            result = api("POST", f"/repos/{repo}/issues/1/comments", token, {"body": f"/fc008 poll\nrequest_id: {req_id}\nsha: {sha}"})
            if result.get("_error"):
                print(f"FC011_FC008_ERROR id={req_id} status={result.get('_status')}")
                r["last_error"] = f"fc008_post_{result.get('_status')}"
                r["state"] = "PENDING"  # certain rejection, allow retry
                r.pop("dispatched_at", None)
            else:
                print(f"FC011_FC008_POSTED id={req_id}")
            persist(data, token, repo)
            changed = True
            continue

        # DEV_TEST: dedicated workflow
        wf = "fc011-devtest.yml"
        test = r.get("test", "")
        r["dispatched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        r["dispatch_workflow"] = wf
        r["state"] = "DISPATCHED_UNCONFIRMED"
        if not persist(data, token, repo):
            print(f"FC011_PERSIST_ABORT id={req_id}")
            continue
        print(f"FC011_STAMPED id={req_id} sha={sha} test={test}")
        result = api("POST", f"/repos/{repo}/actions/workflows/{wf}/dispatches", token, {
            "ref": "main",
            "inputs": {"source_sha": sha, "request_id": req_id, "test": test}
        })
        if result.get("_error"):
            status = result.get("_status")
            print(f"FC011_DISPATCH_REJECTED id={req_id} status={status}")
            r["last_error"] = f"dispatch_{status}"
            # Certain rejection (4xx): revert to PENDING for retry
            if status and 400 <= status < 500:
                r["state"] = "PENDING"
                r.pop("dispatched_at", None)
            # 5xx or network: leave DISPATCHED_UNCONFIRMED (uncertain)
            persist(data, token, repo)
            continue
        # Observe
        run = None
        for _ in range(6):
            time.sleep(5)
            run = find_run_by_request(token, repo, wf, req_id, r["dispatched_at"])
            if run:
                break
        if run:
            r["state"] = "RUNNING"
            r["run_id"] = run["id"]
            print(f"FC011_DISPATCHED id={req_id} run_id={run['id']}")
        else:
            print(f"FC011_UNCONFIRMED id={req_id}")
        persist(data, token, repo)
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
