#!/usr/bin/env python3
"""Schedule SHA-pinned FloppyC R3 / SAN / PERF pilots from public FloppyCert runners.

Only a published SHA is dispatched. A dispatch is not a certification.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from fc002_registry import registry
from fc_registry import load_registry, qualified_sha_for_plan

SOURCE = "gattomarcomix/FloppyC"
HUB = "gattomarcomix/FloppyCert"
FLEET = [HUB] + [HUB + "-" + c for c in "ABC"]
DEST = os.getenv("FC_WORKER") or os.getenv("GITHUB_REPOSITORY")
if DEST not in FLEET:
    raise RuntimeError("FC008: missing or unknown instance identity")
if os.getenv("GITHUB_REPOSITORY") and DEST != os.environ["GITHUB_REPOSITORY"]:
    raise RuntimeError("FC008: instance identity does not match checkout repository")


def owner(name):
    for group, lines, plans in [("A", "124", "ab"), ("B", "356", ""), ("C", "", "cd")]:
        if (name.startswith(("ci/group-" + group.lower() + "-", "ci/plan002-" + group.lower() + "-", "ci/fci-" + group.lower() + "-"))
                or any(name.startswith("line/" + i + "-") for i in lines)
                or any(name.startswith("plan/001-" + i + "-") for i in plans)):
            return HUB + "-" + group
    return HUB


WORKFLOW_R3 = "floppyc-private-pilot.yml"
WORKFLOW_SAN = "floppyc-san-gate-experimental.yml"
WORKFLOW_PERF = "floppyc-perf-gate-experimental.yml"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
RUN_RE_R3 = re.compile(r"^R3 SHA ([0-9a-f]{40})$")
RUN_RE_SAN = re.compile(r"^SAN SHA ([0-9a-f]{40})$")
RUN_RE_PERF = re.compile(r"^(?:PERF SHA|Paired PERF request) ([0-9a-f]{40})$")
MAX_NEW = 4
MAX_EXTRA = 2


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
            "User-Agent": "FloppyCert-federated-poller",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def pages(url, token, limit):
    for page in range(1, limit + 1):
        sep = "&" if "?" in url else "?"
        result = api("GET", f"{url}{sep}per_page=100&page={page}", token)
        if isinstance(result, list):
            items = result
        else:
            items = result.get("workflow_runs", [])
        yield from items
        if len(items) < 100:
            break


def eligible(name):
    return (
        name.startswith("line/")
        or name.startswith("plan/")
        or name in (
            "ci/group-a-core-executors",
            "ci/group-b-platform-native",
            "ci/group-c-abi-ffi",
        )
        or name.startswith("ci/plan002-")
        or name.startswith("ci/fci-")
    )


def is_integration(name):
    return name.startswith(("ci/group-", "ci/plan002-", "ci/fci-"))


def priority(name):
    if name.startswith("ci/group-"):
        return (0, name)
    if name.startswith("ci/plan002-") or name.startswith("ci/fci-"):
        return (1, name)
    if name.startswith("line/"):
        return (2, name)
    return (3, name)


def decision(runs, token):
    """Classify R3 dispatch history only. Never issue a certification here."""
    if not runs:
        return "NEW", None
    if any(r.get("status") != "completed" for r in runs):
        return "ACTIVE_OR_UNKNOWN", None
    if any(r.get("conclusion") == "success" for r in runs):
        return "SUCCESS_RECORDED", None
    if len(runs) != 1:
        return "MULTIPLE_RUNS_HOLD", None

    run = runs[0]
    rid = run.get("id")
    if (run.get("conclusion") != "failure" or run.get("run_attempt") != 1
            or run.get("head_branch") != "main" or type(rid) is not int or rid <= 0):
        return "REVIEW_OR_RETRY_LIMIT", None

    result = api("GET", f"/repos/{DEST}/actions/runs/{rid}/attempts/1/jobs", token)
    jobs = result.get("jobs")
    if result.get("total_count") != 1 or not isinstance(jobs, list) or len(jobs) != 1:
        return "UNKNOWN_JOBS_HOLD", None
    job = jobs[0]
    if (job.get("name") == "private-pilot" and job.get("run_id") == rid
            and job.get("status") == "completed" and job.get("conclusion") == "failure"
            and job.get("runner_id") == 0 and job.get("steps") == []):
        return "RETRY_PRE_RUNNER", rid
    return "FAILED_OR_UNVERIFIED", None



# Canonical LINE -> PLAN group mapping for alignment enforcement
LINE_TO_GROUP = {
    "1": "A", "2": "A", "4": "A",
    "3": "B", "5": "B", "6": "B",
}


def notify_gate_fail(dest_token, gate, sha, branch, run_id, reason):
    """Post a binding FAIL notification. LINE must address this before other work."""
    body = (
        f"{gate}_FAIL\n"
        f"branch: {branch}\n"
        f"sha: {sha}\n"
        f"run_id: {run_id}\n"
        f"reason: {reason}\n"
        f"BINDING: the LINE must work on this failure before any other objective.\n"
        f"FCP — gate failure is blocking."
    )
    try:
        api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": body})
        print(f"{gate}_FAIL_NOTIFIED sha={sha} branch={branch}")
    except Exception as exc:
        print(f"{gate}_FAIL_NOTIFY_ERROR {type(exc).__name__}")


def line_designation(name, designated):
    """Return (plan, sha) only from an explicit designation. No implicit mapping."""
    if not isinstance(name, str) or not name.startswith("line/"):
        return None
    number = name.split("/", 1)[1].split("-", 1)[0]
    if not isinstance(designated, dict):
        return None
    for plan, entry in designated.items():
        if not isinstance(entry, dict):
            continue
        lines = entry.get("lines") or []
        if number in lines:
            sha = entry.get("sha")
            return (plan, sha) if isinstance(sha, str) and len(sha) == 40 else None
    return None


def line_group(name):
    for n, g in LINE_TO_GROUP.items():
        if name.startswith(f"line/{n}-"):
            return g
    return None

def is_aligned(source_token, line_sha, plan_sha):
    """Return True if plan_sha is an ancestor of (or equal to) line_sha."""
    if line_sha == plan_sha:
        return True
    try:
        cmp = api("GET", f"/repos/{SOURCE}/compare/{plan_sha}...{line_sha}", source_token)
        # status: ahead / behind / diverged / identical
        return cmp.get("status") in ("ahead", "identical")
    except Exception:
        return False

def gate_decision(runs):
    if not runs:
        return "NEW"
    if any(r.get("status") != "completed" for r in runs):
        return "ACTIVE"
    if any(r.get("conclusion") == "success" for r in runs):
        return "SUCCESS"
    return "FAILED_OR_OTHER"


def main():
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH: FLOPPYC_REPO_TOKEN or GITHUB_TOKEN absent")

    # Load canonical registry (single source of truth for qualified baselines)
    try:
        canon = load_registry(dest_token)
        print(f"CANONICAL_REGISTRY generation={canon.get('generation')} plans={list(canon.get('plans', {}).keys())}")
    except Exception as exc:
        print(f"REGISTRY_ERROR {exc}", file=sys.stderr)
        raise

    branches = [
        b for b in pages(f"/repos/{SOURCE}/branches", source_token, 20)
        if eligible(b["name"])
    ]
    branches.sort(key=lambda b: priority(b["name"]))
    print(f"FEDERATED_BRANCHES_FOUND={len(branches)}")

    # Prefer canonical qualified SHA; fall back to current branch tip only if absent
    plan_baseline = {}  # plan_name -> sha
    for b in branches:
        n = b["name"]
        s = b["commit"]["sha"]
        if n.startswith("plan/001-"):
            # Map branch prefix to registry key
            key = None
            if n.startswith("plan/001-a") or n.startswith("plan/001-b"):
                key = "001.A"
            elif n.startswith("plan/001-c") or n.startswith("plan/001-d"):
                key = "001.C"
            qsha = qualified_sha_for_plan(canon, key) if key else None
            plan_baseline[n] = qsha if qsha else s
            if qsha:
                print(f"PLAN_BASELINE_CANONICAL plan={n} sha={qsha}")
            else:
                print(f"PLAN_BASELINE_TIP plan={n} sha={s}")
    print(f"PLAN_BASELINES={plan_baseline}")

    if DEST not in FLEET:
        raise RuntimeError("Unknown worker")

    history_r3 = {}
    history_san = {}
    history_perf = {}
    foreign = set()
    for peer in FLEET:
        if peer == DEST:
            continue
        for item in pages(f"/repos/{peer}/actions/workflows/{WORKFLOW_R3}/runs", dest_token, 20):
            match = RUN_RE_R3.fullmatch(item.get("display_title", ""))
            if match:
                foreign.add(match.group(1))

    for run in pages(f"/repos/{DEST}/actions/workflows/{WORKFLOW_R3}/runs", dest_token, 20):
        match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
        if match:
            history_r3.setdefault(match.group(1), []).append(run)

    for run in pages(f"/repos/{DEST}/actions/workflows/{WORKFLOW_SAN}/runs", dest_token, 5):
        match = RUN_RE_SAN.fullmatch(run.get("display_title", ""))
        if match:
            history_san.setdefault(match.group(1), []).append(run)

    for run in pages(f"/repos/{DEST}/actions/workflows/{WORKFLOW_PERF}/runs", dest_token, 5):
        match = RUN_RE_PERF.fullmatch(run.get("display_title", ""))
        if match:
            history_perf.setdefault(match.group(1), []).append(run)

    all_runs = [run for runs in history_r3.values() for run in runs]
    summary = registry(branches, all_runs)
    by_sha = {candidate["sha"]: candidate for candidate in summary["candidates"]}
    print(f"FC002_CANDIDATES={len(by_sha)}")

    seen = set()
    dispatched = 0
    retried = 0
    extra = 0
    for branch in branches:
        name = branch["name"]
        sha = branch["commit"]["sha"]
        if not SHA_RE.fullmatch(sha):
            raise RuntimeError(f"BLOCKED_INVALID_SHA branch={name}")
        if sha in seen:
            continue
        seen.add(sha)
        if owner(name) != DEST or sha in foreign:
            continue
        recorded = by_sha[sha]["r3_state"]
        if recorded.startswith("HOLD_") or recorded == "IN_PROGRESS_OR_UNKNOWN":
            print(f"FC002_RECONCILE_HOLD sha={sha} state={recorded}")
            continue
        try:
            state, rid = decision(history_r3.get(sha, []), dest_token)
        except (RuntimeError, OSError, ValueError) as exc:
            print(f"RECONCILE_BLOCKED sha={sha} error={type(exc).__name__}")
            continue
        print(f"R3_DECISION sha={sha} state={state}")
        if state not in ("NEW", "RETRY_PRE_RUNNER"):
            # Still consider extra gates for already-R3-certified integration SHAs
            if is_integration(name) and state == "SUCCESS_RECORDED" and extra < MAX_EXTRA:
                for wf, hist, label in (
                    (WORKFLOW_SAN, history_san, "SAN"),
                    (WORKFLOW_PERF, history_perf, "PERF"),
                ):
                    gstate = gate_decision(hist.get(sha, []))
                    if gstate == "NEW" and extra < MAX_EXTRA:
                        api(
                            "POST",
                            f"/repos/{DEST}/actions/workflows/{wf}/dispatches",
                            dest_token,
                            {"ref": "main", "inputs": {"source_sha": sha}},
                        )
                        print(f"DISPATCH_ACCEPTED sha={sha} gate={label}")
                        extra += 1
                        time.sleep(2)
            continue
        if dispatched + retried >= MAX_NEW:
            print("DEFERRED_RATE_LIMIT remaining candidates will be checked next poll")
            break
        if state == "RETRY_PRE_RUNNER":
            if retried:
                print(f"DEFERRED_RETRY sha={sha}")
                continue
            base = f"/repos/{DEST}/actions/runs/{rid}"
            live = api("GET", base, dest_token)
            if (live.get("id") != rid or live.get("run_attempt") != 1
                    or live.get("status") != "completed" or live.get("conclusion") != "failure"
                    or live.get("display_title") != f"R3 SHA {sha}"):
                print(f"RETRY_STALE_HOLD run_id={rid}")
                continue
            api("POST", base + "/rerun-failed-jobs", dest_token)
            retried += 1
            print(f"RETRY_ACCEPTED sha={sha} run_id={rid}")
            continue
        
        # Alignment enforcement: LINE must contain a qualified PLAN baseline of its group
        lg = line_group(name)
        if lg:
            group_plans = [ps for pn, ps in plan_baseline.items()
                           if (lg == "A" and (pn.startswith("plan/001-a") or pn.startswith("plan/001-b")))
                           or (lg == "C" and (pn.startswith("plan/001-c") or pn.startswith("plan/001-d")))]
            # A LINE is aligned if it contains at least one PLAN tip of its group
            aligned = any(is_aligned(source_token, sha, ps) for ps in group_plans) if group_plans else True
            if not aligned:
                psha = group_plans[0] if group_plans else "none"
                print(f"ALIGNMENT_FAIL branch={name} sha={sha} required_plan={psha} group={lg}")
                # Emit a motivated FAIL visible to the LINE
                fail_body = (
                    f"ALIGNMENT_FAIL\n"
                    f"branch: {name}\n"
                    f"sha: {sha}\n"
                    f"required_plan_sha: {psha}\n"
                    f"group: {lg}\n"
                    f"reason: LINE is not aligned to its reference PLAN baseline. "
                    f"R3 certification is blocked until the LINE realigns.\n"
                    f"FCP v1.9 — hierarchical alignment is mandatory."
                )
                try:
                    api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": fail_body})
                    print(f"ALIGNMENT_FAIL_NOTIFIED branch={name}")
                except Exception as exc:
                    print(f"ALIGNMENT_FAIL_NOTIFY_ERROR {type(exc).__name__}")
                continue

        api(
            "POST",
            f"/repos/{DEST}/actions/workflows/{WORKFLOW_R3}/dispatches",
            dest_token,
            {"ref": "main", "inputs": {"source_sha": sha}},
        )
        print(f"DISPATCH_ACCEPTED sha={sha} gate=R3_ONLY")
        dispatched += 1
        time.sleep(2)

    print(f"NEW_DISPATCHES={dispatched}")
    print(f"RETRIES_ACCEPTED={retried}")
    print(f"EXTRA_GATE_DISPATCHES={extra}")
    
    # Scan recent FAIL runs and emit binding notifications
    for gate, wf, title_re in (
        ("BUILD", WORKFLOW_R3, RUN_RE_R3),
        ("SAN", WORKFLOW_SAN, RUN_RE_SAN),
        ("PERF", WORKFLOW_PERF, RUN_RE_PERF),
    ):
        for run in pages(f"/repos/{DEST}/actions/workflows/{wf}/runs", dest_token, 2):
            if run.get("conclusion") != "failure":
                continue
            m = title_re.fullmatch(run.get("display_title", ""))
            if not m:
                continue
            sha = m.group(1)
            # Find owning branch
            branch = next((b["name"] for b in branches if b["commit"]["sha"] == sha), "unknown")
            if not branch.startswith("line/"):
                continue
            notify_gate_fail(dest_token, gate, sha, branch, run.get("id"), f"{gate} gate failed")

    print("CERTIFICATION_STATUS=CHECK_INDIVIDUAL_RUNS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FEDERATED_POLL_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
