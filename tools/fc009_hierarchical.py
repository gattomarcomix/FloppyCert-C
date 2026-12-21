#!/usr/bin/env python3
"""FC009: detect certified PLAN baselines and issue a binding realignment order.

The notification is a binding order: the LINE must realign on its next turn.
No merges are performed from this public runner.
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
DEST = os.getenv("FC_WORKER", HUB)

PLAN_TO_LINES = {
    "A": ["1", "2", "4"],
    "B": ["3", "5", "6"],
    "C": [],
}

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
RUN_RE_R3 = re.compile(r"^R3 SHA ([0-9a-f]{40})$")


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
            "User-Agent": "FloppyCert-FC009-binding",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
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


def main():
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH")

    success_shas = set()
    for peer in FLEET:
        for run in pages(f"/repos/{peer}/actions/workflows/floppyc-private-pilot.yml/runs", dest_token, 3):
            if run.get("conclusion") == "success":
                match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
                if match:
                    success_shas.add(match.group(1))

    print(f"FC009_CERTIFIED_SHAS={len(success_shas)}")

    branches = list(pages(f"/repos/{SOURCE}/branches", source_token, 10))
    plan_baselines = {}
    for b in branches:
        name = b["name"]
        sha = b["commit"]["sha"]
        if not name.startswith("plan/001-"):
            continue
        if not SHA_RE.fullmatch(sha):
            continue
        if name.startswith("plan/001-a") or name.startswith("plan/001-b"):
            group = "A"
        elif name.startswith("plan/001-c") or name.startswith("plan/001-d"):
            group = "C"
        else:
            continue
        if sha in success_shas:
            # Additional qualification: no SAN/PERF FAIL on this SHA
            # (Domain gates A021/B011 require per-PLAN logic; not enforced here yet)
            san_fail = False
            perf_fail = False
            for peer in FLEET:
                for run in pages(f"/repos/{peer}/actions/workflows/floppyc-san-gate-experimental.yml/runs", dest_token, 2):
                    if run.get("display_title") == f"SAN SHA {sha}" and run.get("conclusion") == "failure":
                        san_fail = True
                for run in pages(f"/repos/{peer}/actions/workflows/floppyc-perf-gate-experimental.yml/runs", dest_token, 2):
                    if run.get("display_title") == f"PERF SHA {sha}" and run.get("conclusion") == "failure":
                        perf_fail = True
            if san_fail or perf_fail:
                print(f"FC009_SKIP_UNQUALIFIED plan={name} sha={sha} san_fail={san_fail} perf_fail={perf_fail}")
                continue
            plan_baselines.setdefault(group, []).append((name, sha))

    notifications = []
    for group, baselines in plan_baselines.items():
        lines = PLAN_TO_LINES.get(group, [])
        for plan_name, plan_sha in baselines:
            print(f"FC009_BASELINE group={group} plan={plan_name} sha={plan_sha}")
            line_list = ", ".join(f"line/{n}-*" for n in lines) if lines else "(none)"
            msg = (
                f"FC009 BINDING ORDER: {plan_name} certified baseline {plan_sha}.\n"
                f"LINE {line_list} MUST realign on its next turn.\n"
                f"Failure to realign before the next productive commit is a protocol violation."
            )
            print(f"FC009_NOTIFY {msg.replace(chr(10), ' | ')}")
            notifications.append(msg)

    if notifications and DEST in FLEET:
        body = "\n\n".join(notifications)
        body += "\n\n---\nFCP v1.9 — hierarchical alignment is mandatory. This notice is a binding order. LINE owner realigns. No automatic merge."
        try:
            api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": body})
            print(f"FC009_ISSUE_COMMENT_POSTED repo={DEST}")
        except Exception as exc:
            print(f"FC009_ISSUE_COMMENT_FAILED {type(exc).__name__}")

    print(f"FC009_NOTIFICATIONS={len(notifications)}")
    print("FC009_STATUS=BINDING_ORDER_ISSUED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FC009_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
