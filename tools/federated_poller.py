#!/usr/bin/env python3
"""Schedule SHA-pinned FloppyC R3 / SAN / PERF pilots from public FloppyCert runners.

Only a published SHA is dispatched. A dispatch is not a certification.
"""
import json
import base64
from pathlib import Path
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from fc_cert_admission import reserved_keys
from fc002_registry import registry
from fc_federated_identity import HUB, FLEET, resolve_worker
from fc_registry import load_registry, qualified_sha_for_plan, update_plan, save_registry_local
from fc_blocks import load_blocks, auto_resolve_policy_blocks, save_blocks_local
from fc010_failure_reporting import scan_and_report as fc010_scan
from fc_applicability import applicability, should_block, format_applicability_notice

SOURCE = "gattomarcomix/FloppyC"
DEST = resolve_worker(os.getenv("GITHUB_REPOSITORY"), os.getenv("FC_WORKER"))
if DEST is None:
    raise RuntimeError("FC008: missing, unknown or mismatched instance identity")


def parse_routes(raw, fleet):
    """Map existing work groups to authenticated fleet members only."""
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("FC008 duplicate route")
        return dict(pairs)
    routes = json.loads(raw, object_pairs_hook=unique)
    if type(routes) is not dict or set(routes) != {"A", "B", "C"}:
        raise ValueError("FC008 incomplete routing")
    if any(type(node) is not str or node not in fleet for node in routes.values()):
        raise ValueError("FC008 unauthorized destination")
    return routes


ROUTES = parse_routes((Path(__file__).resolve().parents[1] /
                       "config/fc_poll_routes.json").read_text(encoding="utf-8"), FLEET)


def owner(name):
    for group, lines, plans in [("A", "124", "ab"), ("B", "356", ""), ("C", "", "cd")]:
        if (name.startswith(("ci/group-" + group.lower() + "-", "ci/plan002-" + group.lower() + "-", "ci/fci-" + group.lower() + "-"))
                or any(name.startswith("line/" + i + "-") for i in lines)
                or any(name.startswith("plan/001-" + i + "-") for i in plans)):
            return ROUTES[group]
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
            if url.startswith("/repos/" + SOURCE + "/"):
                from fc009_hierarchical import observe_budget
                observe_budget(method, token, resp, "federated_poller")
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        if url.startswith("/repos/" + SOURCE + "/"):
            from fc009_hierarchical import observe_budget
            observe_budget(method, token, exc, "federated_poller")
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


def explicit_reservations(token, target=None):
    item = api("GET", f"/repos/{target or DEST}/contents/registry/fc011_requests.json?ref=main", token)
    data = json.loads(base64.b64decode(item["content"]))
    return reserved_keys(data["requests"])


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


def decision(runs, token, target=None):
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

    result = api("GET", f"/repos/{target or DEST}/actions/runs/{rid}/attempts/1/jobs", token)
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
        from fc_applicability import is_ancestor
        return is_ancestor(source_token, plan_sha, line_sha)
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


def observe_r5():
    """Report the shared bootstrap ref. Observation never grants write authority."""
    import subprocess
    ref = "refs/heads/r5-coordination"
    initial = "b8c0d400aa8190ac8376ee0c135246c5113b7b62"
    if HUB != "gattomarcomix/FloppyCert":
        raise ValueError("unexpected R5 hub")
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", "--refs",
         "https://github.com/" + HUB + ".git", ref],
        env={"PATH": os.environ["PATH"], "GIT_TERMINAL_PROMPT": "0",
             "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
        cwd="/", timeout=12, check=True, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True)
    fields = result.stdout.split()
    if len(fields) != 2 or fields[1] != ref or not re.fullmatch("[0-9a-f]{40}", fields[0]):
        raise ValueError("ambiguous R5 ref")
    return fields[0], "IDLE" if fields[0] == initial else "UNVERIFIED"


def report_r5():
    try:
        tip, status = observe_r5()
        print(f"R5_OBSERVATION={status} tip={tip} worker={DEST} grant=NONE")
    except Exception as exc:
        print(f"R5_OBSERVATION=UNAVAILABLE error={type(exc).__name__} worker={DEST} grant=NONE")


def refresh_hub(target, branches, canon, history_r3, dest_token, leader=None):
    # Auto-update canonical registry on hub when a PLAN tip has successful R3
    if target == HUB and (DEST == HUB or leader is not None):
        if leader is not None:
            from fc_r5_registry import read_registry, write_registry
            old_sha, fresh = read_registry(api, dest_token, 'registry/qualified_baselines.json')
            canon.clear()
            canon.update(fresh)
        updated = False
        for b in branches:
            n = b["name"]
            s = b["commit"]["sha"]
            if not n.startswith("plan/001-"):
                continue
            key = None
            if n.startswith("plan/001-a") or n.startswith("plan/001-b"):
                key = "001.A"
            elif n.startswith("plan/001-c") or n.startswith("plan/001-d"):
                key = "001.C"
            if not key:
                continue
            state, _ = decision(history_r3.get(s, []), dest_token, target)
            if state == "SUCCESS_RECORDED":
                current = qualified_sha_for_plan(canon, key)
                if current != s:
                    update_plan(canon, key, candidate_sha=s, qualified_sha=s, r3="PASS", qualification="QUALIFIED", branch=n)
                    print(f"REGISTRY_UPDATE plan={key} sha={s}")
                    updated = True
        if updated:
            if leader is None:
                save_registry_local(canon)
            else:
                write_registry(api, dest_token, leader, "registry/qualified_baselines.json", old_sha, canon)
            print("REGISTRY_SAVED")


def histories(target, dest_token, cache, include_peers):
    def r3_runs(repo):
        if repo not in cache:
            cache[repo] = list(pages(f"/repos/{repo}/actions/workflows/{WORKFLOW_R3}/runs", dest_token, 20))
        return cache[repo]

    history_r3 = {}
    history_san = {}
    history_perf = {}
    foreign = set()
    for peer in (FLEET if include_peers else ()):
        if peer == target:
            continue
        for item in r3_runs(peer):
            match = RUN_RE_R3.fullmatch(item.get("display_title", ""))
            if match:
                foreign.add(match.group(1))

    for run in r3_runs(target):
        match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
        if match:
            history_r3.setdefault(match.group(1), []).append(run)

    for run in pages(f"/repos/{target}/actions/workflows/{WORKFLOW_SAN}/runs", dest_token, 5):
        match = RUN_RE_SAN.fullmatch(run.get("display_title", ""))
        if match:
            history_san.setdefault(match.group(1), []).append(run)

    for run in pages(f"/repos/{target}/actions/workflows/{WORKFLOW_PERF}/runs", dest_token, 5):
        match = RUN_RE_PERF.fullmatch(run.get("display_title", ""))
        if match:
            history_perf.setdefault(match.group(1), []).append(run)

    return history_r3, history_san, history_perf, foreign


def schedule_target(target, dest_token, branches, canon, plan_baseline, source_token, leader, cache):
    def submit(method, url, token, body=None):
        if leader is None:
            return api(method, url, token, body)
        key = json.dumps([url, body], sort_keys=True, separators=(",", ":"))
        if url.endswith("/comments"):
            return leader.notify_once(key, lambda: api(method, url, token, body))
        return leader.dispatch(key, lambda: api(method, url, token, body))

    history_r3, history_san, history_perf, foreign = histories(target, dest_token, cache, True)
    all_runs = [run for runs in history_r3.values() for run in runs]
    summary = registry(branches, all_runs)
    by_sha = {candidate["sha"]: candidate for candidate in summary["candidates"]}
    print(f"FC002_CANDIDATES={len(by_sha)}")

    refresh_hub(target, [b for b in branches if not b.get("historical")], canon, history_r3, dest_token, leader)

    reservations = explicit_reservations(dest_token, target)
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
        if owner(name) != target or sha in foreign:
            continue
        if any((sha, gate) in reservations for gate in ("R3", "SAN", "PERF")):
            print(f"FC011_RESERVED sha={sha}; automatic dispatch deferred")
            continue
        recorded = by_sha[sha]["r3_state"]
        if recorded.startswith("HOLD_") or recorded == "IN_PROGRESS_OR_UNKNOWN":
            print(f"FC002_RECONCILE_HOLD sha={sha} state={recorded}")
            continue
        try:
            state, rid = decision(history_r3.get(sha, []), dest_token, target)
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
                        submit(
                            "POST",
                            f"/repos/{target}/actions/workflows/{wf}/dispatches",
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
            base = f"/repos/{target}/actions/runs/{rid}"
            live = api("GET", base, dest_token)
            if (live.get("id") != rid or live.get("run_attempt") != 1
                    or live.get("status") != "completed" or live.get("conclusion") != "failure"
                    or live.get("display_title") != f"R3 SHA {sha}"):
                print(f"RETRY_STALE_HOLD run_id={rid}")
                continue
            submit("POST", base + "/rerun-failed-jobs", dest_token)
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
                    submit("POST", f"/repos/{target}/issues/1/comments", dest_token, {"body": fail_body})
                    print(f"ALIGNMENT_FAIL_NOTIFIED branch={name}")
                except Exception as exc:
                    print(f"ALIGNMENT_FAIL_NOTIFY_ERROR {type(exc).__name__}")
                    raise
                continue

        submit(
            "POST",
            f"/repos/{target}/actions/workflows/{WORKFLOW_R3}/dispatches",
            dest_token,
            {"ref": "main", "inputs": {"source_sha": sha}},
        )
        print(f"DISPATCH_ACCEPTED sha={sha} gate=R3_ONLY")
        dispatched += 1
        time.sleep(2)

    print(f"NEW_DISPATCHES={dispatched}")
    print(f"RETRIES_ACCEPTED={retried}")
    print(f"EXTRA_GATE_DISPATCHES={extra}")


    return history_r3, history_san, history_perf


def main():
    if os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch", "issue_comment"):
        report_r5()
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH: FLOPPYC_REPO_TOKEN or GITHUB_TOKEN absent")

    authority_token = os.environ.get("FLOPPYCERT_DISPATCH_TOKEN", "")
    mode = "legacy"
    if (os.getenv("FC_R5_CONTROL") == "1" or
            "/.github/workflows/floppycert-federated-poller.yml@" in os.getenv("GITHUB_WORKFLOW_REF", "")):
        if os.getenv("GITHUB_REF") != "refs/heads/main":
            raise RuntimeError("R5 requires main")
        control = api("GET", f"/repos/{HUB}/contents/control.json?ref=r5-poller", authority_token)
        config = json.loads(base64.b64decode(control["content"]))
        mode = config["mode"]
        if config["version"] != 1 or mode not in ("legacy", "active", "drain"):
            raise RuntimeError("Invalid R5 configuration")
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                print(f"mode={mode}", file=output)
        print(f"R5_MODE={mode}")
        if mode == "drain":
            return

    if mode == "active":
        from fc_r5_events import handoff
        handoff(None, source_token)

    # Every worker can audit independently of LINE 0.
    try:
        from fc_alignment_guard import main as alignment_audit
        alignment_status = alignment_audit()
        print(f"INFRA_ALIGNMENT_EXIT={alignment_status} worker={DEST}")
    except Exception as exc:
        print(f"INFRA_ALIGNMENT_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"INFRA_ALIGNMENT_EXIT=2 worker={DEST}")

    # Load canonical registry (single source of truth for qualified baselines)
    try:
        if mode == 'active':
            from fc_r5_registry import read_registry, write_registry
            _, canon = read_registry(api, authority_token, 'registry/qualified_baselines.json')
        else:
            canon = load_registry(dest_token)
        print(f"CANONICAL_REGISTRY generation={canon.get('generation')} plans={list(canon.get('plans', {}).keys())}")
    except Exception as exc:
        print(f"REGISTRY_ERROR {exc}", file=sys.stderr)
        raise

    # Auto-resolve policy-aligned administrative blocks (hub only)
    if DEST == HUB and mode != 'active':
        try:
            blocks = load_blocks(dest_token)
            if auto_resolve_policy_blocks(blocks, canon):
                save_blocks_local(blocks)
                print("BLOCKS_REGISTRY_SAVED_LOCAL")
        except Exception as exc:
            print(f"BLOCKS_AUTO_RESOLVE_ERROR {type(exc).__name__}: {exc}", file=sys.stderr)

    def discover():
        for page in range(1, 21):
            batch = api("GET", f"/repos/{SOURCE}/branches?per_page=100&page={page}", source_token)
            if not isinstance(batch, list):
                raise ValueError("invalid branch response")
            yield from sorted((b for b in batch if eligible(b["name"])), key=lambda b: priority(b["name"]))
            if len(batch) < 100:
                return
        raise RuntimeError("incomplete source snapshot")

    events = None
    if mode == "active":
        from fc_r5_events import Journal, acquire_events, rows, commit_signal
        from fc_r5_leader import acquire
        from fc009_hierarchical import resolve_qualified_registry
        trigger = commit_signal(os.getenv("GITHUB_EVENT_NAME"))
        store = Journal(authority_token)
        leader = None if trigger else acquire(authority_token, DEST)

        def aliases():
            qualified = resolve_qualified_registry(canon, source_token)
            return {v["qualified_sha"]: qualified[v["branch"]] for v in canon["plans"].values()
                    if v.get("qualification") == "QUALIFIED"}

        def compare(base, tip):
            return api("GET", f"/repos/{SOURCE}/compare/{base}...{tip}", source_token)

        events = acquire_events(store, trigger, leader, discover, aliases, compare)
        if events.get("review"):
            print("::warning::R5 unresolved source ranges", len(events["review"]))
        if trigger:
            leader = acquire(authority_token, DEST)
        if not events["at"]:
            print("R5_FOLLOWER_BOOTSTRAP_PENDING")
            return
        handoff(dict(tips=events["tips"], resolved=events["resolved"], dirty=events["dirty"]), source_token)
        branches = rows(events["tips"])
        cache_before = dict(events["checks"])
        from fc_applicability import use_checks
        use_checks(events["checks"])
        print("T27_R2 acquired_tips", len(branches), "pending", len(events["pending"]))
    else:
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
            if events and qsha:
                plan_baseline[n] = events["resolved"].get(qsha, qsha)
            if qsha:
                print(f"PLAN_BASELINE_CANONICAL plan={n} sha={qsha}")
            else:
                print(f"PLAN_BASELINE_TIP plan={n} sha={s}")
    print(f"PLAN_BASELINES={plan_baseline}")

    if DEST not in FLEET:
        raise RuntimeError("Unknown worker")

    cache = {}
    if mode == "active":
        if leader:
            pending = events["pending"]
            extra_rows = [dict(name=name, commit=dict(sha=sha), historical=True)
                          for sha, name in pending.items() if sha not in events["tips"].values()]
            ordered = branches + extra_rows
            owners = {}
            for entry in ordered:
                owners.setdefault(entry["commit"]["sha"], entry["name"])
            original_pending = dict(pending)
            if events["dirty"]:
                print("::warning::R5 retrying previously acquired work only")
            old_sha, blocks = read_registry(api, authority_token, 'registry/blocks.json')
            if auto_resolve_policy_blocks(blocks, canon):
                write_registry(api, authority_token, leader, 'registry/blocks.json', old_sha, blocks)
            for target in FLEET:
                if not leader.tick():
                    raise RuntimeError("R5 leadership lost before target")
                print(f"R5_SUPERVISOR={DEST} epoch={leader.epoch} target={target}")
                results = schedule_target(target, authority_token, ordered, canon,
                                          plan_baseline, source_token, leader, cache)
                fc010_scan(authority_token, extra_rows + branches, target=target, leader=leader)
                for sha in list(pending):
                    name = owners[sha]
                    if owner(name) != target:
                        continue
                    r3, san, perf = (gate_decision(h.get(sha, [])) for h in results)
                    if r3 == "SUCCESS" and (not is_integration(name) or
                            all(x not in ("ACTIVE", "NEW") for x in (san, perf))):
                        del pending[sha]
                    elif r3 == "FAILED_OR_OTHER" and all(
                            x.get("conclusion") in ("failure", "timed_out", "cancelled", "startup_failure")
                            for x in results[0][sha]):
                        status, _ = decision(results[0][sha], authority_token, target)
                        if status in ("FAILED_OR_UNVERIFIED", "REVIEW_OR_RETRY_LIMIT"):
                            del pending[sha]
                if target == DEST:
                    history_r3, history_san, history_perf = results
        else:
            print("R5_FOLLOWER")
            history_r3, history_san, history_perf, _ = histories(DEST, dest_token, cache, False)
            # Followers must not update canonical registries.
    else:
        history_r3, history_san, history_perf = schedule_target(
            DEST, dest_token, branches, canon, plan_baseline, source_token, None, cache)

    # FC010: guaranteed failure reporting for every non-success certification run
    # Covers BUILD/SAN/PERF, all failure conclusions, plan/ and ci/ branches, unknown SHAs.
    # Raises on notification failure so the poller does not silently succeed.
    try:
        if mode != 'active':
            fc010_scan(dest_token, branches)
    except Exception as exc:
        print(f"FC010_FAILED {exc}", file=sys.stderr)
        raise

    # Applicability: for each recent non-success PERF/SAN SHA, determine which current line tips are affected
    line_tips = {b["name"]: b["commit"]["sha"] for b in branches if b["name"].startswith("line/")}
    for gate, hist in (("PERF", history_perf), ("SAN", history_san), ("BUILD", history_r3)):
        for sha, runs in hist.items():
            if not any(r.get("conclusion") in ("failure", "timed_out", "cancelled", "startup_failure") for r in runs):
                continue
            affected = []
            for lname, lsha in line_tips.items():
                result = applicability(source_token, lsha, sha)
                if should_block(result):
                    affected.append(lname)
            notice = format_applicability_notice(
                owner=DEST,
                sha=sha,
                gate=gate,
                result="RECEIVED" if affected else "NOT_RECEIVED",
                affected_lines=affected,
                reason="code-following applicability check",
            )
            print(f"APPLICABILITY gate={gate} sha={sha} affected={affected or 'none'}")
            # Optional: post only when there are affected lines (avoid noise)
            if affected:
                try:
                    if mode != "active":
                        api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": notice})
                    elif leader:
                        key = json.dumps(["applicability", DEST, notice], sort_keys=True)
                        leader.notify_once(key, lambda: api("POST", f"/repos/{DEST}/issues/1/comments", authority_token, {"body": notice}))
                except Exception as exc:
                    print(f"APPLICABILITY_NOTIFY_ERROR {type(exc).__name__}")

    if events is not None and (cache_before != events["checks"] or
                               (leader and original_pending != events["pending"])):
        try:
            if len(events["checks"]) > 4500:
                events["checks"] = dict(list(events["checks"].items())[-4500:])
            store.save(events)
        except urllib.error.HTTPError as exc:
            if exc.code != 409:
                raise
            print("R5 newer acquisition retained, reconcile again next tick")
    print("CERTIFICATION_STATUS=CHECK_INDIVIDUAL_RUNS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FEDERATED_POLL_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
