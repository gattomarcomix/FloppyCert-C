#!/usr/bin/env python3
"""BG001 Branch Guard — fail-closed preflight and postflight.

Usage:
  python3 tools/fc_branch_guard.py preflight --actor LINE-1 --repo gattomarcomix/FloppyC --branch line/1
  python3 tools/fc_branch_guard.py postflight --actor LINE-1 --repo gattomarcomix/FloppyC --branch line/1 --sha <sha>

Exit 0 on PASS. Non-zero on FAIL or BLOCKED. No fallback.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

REGISTRY = "registry/authorized_branches.json"


def api(method, url, token):
    req = urllib.request.Request(
        "https://api.github.com" + url,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "FloppyCert-branch-guard",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code}") from exc


def load_registry():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def authorized(registry, actor, repo, branch):
    reserved = set(registry.get("reserved") or [])
    matches = [
        a for a in registry.get("associations") or []
        if a.get("actor") == actor and a.get("repository") == repo
    ]
    if not matches:
        return False, "NO_ASSOCIATION"
    allowed = set()
    for a in matches:
        allowed.update(a.get("authorized_branches") or [])
    if branch not in allowed:
        return False, "NOT_AUTHORIZED"
    if branch in reserved and actor != "FloppyCert-poller":
        return False, "RESERVED_BRANCH"
    return True, "OK"


def preflight(args, token):
    if not args.branch:
        print("BRANCH_GUARD_FAIL: explicit branch required", file=sys.stderr)
        return 2
    registry = load_registry()
    ok, reason = authorized(registry, args.actor, args.repo, args.branch)
    if not ok:
        print(f"BRANCH_GUARD_FAIL: {reason} actor={args.actor} repo={args.repo} branch={args.branch}", file=sys.stderr)
        return 2
    try:
        ref = api("GET", f"/repos/{args.repo}/git/ref/heads/{args.branch}", token)
    except RuntimeError as exc:
        print(f"BRANCH_GUARD_FAIL: branch not verifiable: {exc}", file=sys.stderr)
        return 2
    sha = (ref.get("object") or {}).get("sha", "")
    print(json.dumps({
        "status": "PASS",
        "preflight": "PASS",
        "actor": args.actor,
        "repository": args.repo,
        "authorized_branch": args.branch,
        "target_branch": args.branch,
        "head_before": sha,
        "incident": None,
    }, indent=2))
    return 0


def postflight(args, token):
    if not args.branch or not args.sha:
        print("BRANCH_GUARD_FAIL: branch and sha required", file=sys.stderr)
        return 2
    registry = load_registry()
    ok, reason = authorized(registry, args.actor, args.repo, args.branch)
    if not ok:
        print(f"BRANCH_GUARD_FAIL: {reason}", file=sys.stderr)
        return 2
    try:
        ref = api("GET", f"/repos/{args.repo}/git/ref/heads/{args.branch}", token)
    except RuntimeError as exc:
        print(f"BRANCH_GUARD_FAIL: cannot verify branch: {exc}", file=sys.stderr)
        return 2
    head = (ref.get("object") or {}).get("sha", "")
    if head != args.sha and not head.startswith(args.sha):
        print(f"BRANCH_GUARD_FAIL: sha {args.sha} is not HEAD of {args.branch} (head={head})", file=sys.stderr)
        return 2
    print(json.dumps({
        "status": "PASS",
        "postflight": "PASS",
        "actor": args.actor,
        "repository": args.repo,
        "authorized_branch": args.branch,
        "target_branch": args.branch,
        "head_after": head,
        "incident": None,
    }, indent=2))
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["preflight", "postflight"])
    parser.add_argument("--actor", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", default="")
    parser.add_argument("--sha", default="")
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("BRANCH_GUARD_FAIL: GITHUB_TOKEN required", file=sys.stderr)
        return 2
    if args.command == "preflight":
        return preflight(args, token)
    return postflight(args, token)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"BRANCH_GUARD_FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
