#!/usr/bin/env python3
"""FC010 — Guaranteed Failure Reporting.

Every certification request must produce a terminal diagnostic message.
Absence of an outcome is itself an error that must be detected and reported.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

SOURCE = "gattomarcomix/FloppyC"
HUB = "gattomarcomix/FloppyCert"
FLEET = [HUB] + [HUB + "-" + c for c in "ABC"]
DEST = os.getenv("FC_WORKER") or os.getenv("GITHUB_REPOSITORY")
if DEST not in FLEET or (os.getenv("GITHUB_REPOSITORY") and DEST != os.environ["GITHUB_REPOSITORY"]):
    raise RuntimeError("FC010: invalid instance identity")

FAILURE_CONCLUSIONS = {
    "failure",
    "timed_out",
    "cancelled",
    "startup_failure",
    "action_required",
    "stale",
}

RUN_RE_R3 = re.compile(r"^R3 SHA ([0-9a-f]{40})$")
RUN_RE_SAN = re.compile(r"^SAN SHA ([0-9a-f]{40})$")
RUN_RE_PERF = re.compile(r"^(?:PERF SHA|Paired PERF request) ([0-9a-f]{40})$")

WORKFLOWS = {
    "BUILD": ("floppyc-private-pilot.yml", RUN_RE_R3),
    "SAN": ("floppyc-san-gate-experimental.yml", RUN_RE_SAN),
    "PERF": ("floppyc-perf-gate-experimental.yml", RUN_RE_PERF),
}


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
            "User-Agent": "FloppyCert-FC010",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        from fc_api_budget import observe
        with observe("fc010_failure_reporting", req, token) as record:
            with urllib.request.urlopen(req, timeout=30) as resp:
                record(resp)
                raw = resp.read()
                return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def pages(url, token, limit=5):
    for page in range(1, limit + 1):
        sep = "&" if "?" in url else "?"
        result = api("GET", f"{url}{sep}per_page=100&page={page}", token)
        items = result if isinstance(result, list) else result.get("workflow_runs", [])
        yield from items
        if len(items) < 100:
            break


def classify_failure(run, token, target=None):
    target = target or DEST
    """Return a diagnostic code and details for a non-success run."""
    conclusion = run.get("conclusion") or "unknown"
    run_id = run.get("id")
    details = {
        "conclusion": conclusion,
        "run_id": run_id,
        "steps_available": 0,
        "logs_available": False,
        "api_error": None,
        "source_failure": "UNDETERMINED",
    }

    if conclusion == "timed_out":
        details["source_failure"] = "CERT_TIMEOUT"
        return "CERT_TIMEOUT", details
    if conclusion == "cancelled":
        details["source_failure"] = "CERT_CANCELLED"
        return "CERT_CANCELLED", details
    if conclusion == "startup_failure":
        details["source_failure"] = "RUNNER_FAIL"
        return "RUNNER_FAIL", details
    if conclusion == "action_required":
        details["source_failure"] = "WORKFLOW_FAIL"
        return "WORKFLOW_FAIL", details

    # Try to inspect jobs for more detail
    try:
        jobs = api("GET", f"/repos/{target}/actions/runs/{run_id}/jobs", token)
        job_list = jobs.get("jobs") or []
        details["steps_available"] = sum(len(j.get("steps") or []) for j in job_list)
        if not job_list:
            details["source_failure"] = "RUNNER_FAIL"
            return "RUNNER_FAIL", details
        for job in job_list:
            if job.get("runner_id") == 0 and not job.get("steps"):
                details["source_failure"] = "RUNNER_FAIL"
                details["api_error"] = "BlobNotFound or runner never started"
                return "RUNNER_FAIL", details
        details["source_failure"] = "WORKFLOW_FAIL"
        return "WORKFLOW_FAIL", details
    except Exception as exc:
        details["api_error"] = f"{type(exc).__name__}: {exc}"
        details["source_failure"] = "LOG_UNAVAILABLE"
        return "CERT_UNKNOWN_FAIL", details


def format_notification(code, gate, sha, branch, details, target=None):
    target = target or DEST
    lines = [
        code,
        f"gate: {gate}",
        f"branch: {branch}",
        f"sha: {sha}",
        f"run_id: {details.get('run_id')}",
        f"run_attempt: {details.get('run_attempt', 1)}",
        f"conclusion: {details.get('conclusion')}",
        f"steps_available: {details.get('steps_available')}",
        f"logs_available: {details.get('logs_available')}",
        f"api_error: {details.get('api_error') or 'none'}",
        f"source_failure: {details.get('source_failure')}",
        "promotion: BLOCKED",
        f"action_owner: {target}",
        "BINDING: certification request ended without a clean success. Investigate before further promotion.",
        "FCP FC010 — every certification request must have a terminal diagnostic.",
    ]
    return "\n".join(lines)


def notify(token, body):
    """Post the notification. Raise on failure so the caller can retry or record NOTIFICATION_FAIL."""
    api("POST", f"/repos/{DEST}/issues/1/comments", token, {"body": body})


def notification_key(body):
    fields = {}
    lines = (body or "").splitlines()
    if not lines or lines[0] not in {"WORKFLOW_FAIL", "RUNNER_FAIL", "CERT_TIMEOUT", "CERT_CANCELLED", "CERT_UNKNOWN_FAIL", "BUILD_FAIL", "SAN_FAIL", "PERF_FAIL"}:
        return None
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()
    gate = fields.get("gate") or lines[0].removesuffix("_FAIL")
    sha = fields.get("sha", "")
    rid = fields.get("run_id", "")
    attempt = fields.get("run_attempt", "1")
    if gate not in WORKFLOWS or not re.fullmatch(r"[0-9a-f]{40}", sha) or not rid.isdecimal() or not attempt.isdecimal():
        return None
    return gate, sha, int(rid), int(attempt)


def notified_keys(token, target=None):
    target = target or DEST
    # Read the durable FC012 archive without the Contents API base64 size limit.
    req = urllib.request.Request(
        f"https://api.github.com/repos/{target}/contents/registry/comment_queue.json?ref=main",
        headers={"Accept": "application/vnd.github.raw+json", "Authorization": "Bearer " + token,
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "FloppyCert-FC010"})
    from fc_api_budget import observe
    with observe("fc010_failure_reporting", req, token) as record:
        with urllib.request.urlopen(req, timeout=30) as resp:
            record(resp)
            registry = json.load(resp)
    archived = registry["archived"]
    if not isinstance(archived, dict):
        raise RuntimeError("FC010: malformed FC012 archive")
    keys = {notification_key(entry.get("body", "")) for entry in archived.values()}
    # Read live comments after the archive; no silent pagination truncation.
    page = 1
    while True:
        comments = api("GET", f"/repos/{target}/issues/1/comments?per_page=100&page={page}", token)
        if not isinstance(comments, list):
            raise RuntimeError("FC010: malformed comment listing")
        keys.update(notification_key(c.get("body", "")) for c in comments
                    if c.get("user", {}).get("login") == "github-actions[bot]")
        if len(comments) < 100:
            break
        page += 1
    keys.discard(None)
    return keys


def scan_and_report(token, branches, already_notified=None, *, target=None, leader=None):
    """Scan recent runs and emit a diagnostic for every non-success certification.

    Returns the number of notifications issued.
    """
    target = target or DEST
    if target not in FLEET or (target != DEST and leader is None):
        raise RuntimeError('FC010: unauthorized target')
    already = set(already_notified or ()) | (notified_keys(token, target) if leader else notified_keys(token))
    issued = 0
    sha_to_branch = {b["commit"]["sha"]: b["name"] for b in branches}

    for gate, (wf, title_re) in WORKFLOWS.items():
        for run in pages(f"/repos/{target}/actions/workflows/{wf}/runs", token, 5):
            if run.get("status") != "completed":
                continue
            conclusion = run.get("conclusion")
            if conclusion == "success" or conclusion not in FAILURE_CONCLUSIONS:
                continue
            m = title_re.fullmatch(run.get("display_title", ""))
            if not m:
                continue
            sha = m.group(1)
            run_id = run.get("id")
            attempt = run.get("run_attempt")
            if type(run_id) is not int or type(attempt) is not int or attempt < 1:
                raise RuntimeError("FC010: invalid run identity")
            key = (gate, sha, run_id, attempt)
            if key in already:
                continue

            # Resolve branch: prefer current HEAD match, fall back to any known branch or "unknown"
            branch = sha_to_branch.get(sha, "unknown")
            # Still report even if branch is unknown or not a line/ branch
            code, details = classify_failure(run, token, target) if leader else classify_failure(run, token)
            details["run_attempt"] = attempt
            body = format_notification(code, gate, sha, branch, details, target) if leader else format_notification(code, gate, sha, branch, details)
            try:
                if leader is None:
                    notify(token, body)
                else:
                    effect = json.dumps(['FC010', target, *key], separators=(',', ':'))
                    if not leader.notify_once(effect, lambda: api('POST', f'/repos/{target}/issues/1/comments', token, {'body': body})):
                        already.add(key)
                        continue
                print(f"FC010_NOTIFIED {code} gate={gate} sha={sha} branch={branch} run={run_id}")
                issued += 1
                already.add(key)
            except Exception as exc:
                # Notification itself failed — record and re-raise so the poller does not silently succeed
                print(f"FC010_NOTIFICATION_FAIL {code} gate={gate} sha={sha} error={type(exc).__name__}", file=sys.stderr)
                raise RuntimeError(f"NOTIFICATION_FAIL for {gate} {sha}") from exc

    print(f"FC010_ISSUED={issued}")
    return issued


if __name__ == "__main__":
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise SystemExit("no token")
    # Minimal standalone: report on recent runs without branch context
    scan_and_report(token, [])
