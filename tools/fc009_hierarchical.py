#!/usr/bin/env python3
"""FC009 v1.9: detect certified PLAN baselines, notify, and attempt controlled merge onto subordinate LINEs.

Constraints (FCP v1.9):
- PLAN must have R3 SUCCESS before merge is offered.
- Non-fast-forward merge commit; message references PLAN SHA and FCP version.
- On conflict: abort, notify owner, no force-push.
- After success: FC008 will certify the new LINE SHA (poller picks it up).
- Original LINE history is preserved; merge is reversible by owner.
- Does not authorize promotion or arbitrary merges.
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
            "User-Agent": "FloppyCert-FC009-v19",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"GitHub API {method} {url}: HTTP {exc.code} {err_body}") from exc


def pages(url, token, limit=5):
    for page in range(1, limit + 1):
        sep = "&" if "?" in url else "?"
        result = api("GET", f"{url}{sep}per_page=100&page={page}", token)
        items = result if isinstance(result, list) else result.get("workflow_runs", [])
        yield from items
        if len(items) < 100:
            break


def attempt_merge(source_token, line_branch, plan_sha, plan_name):
    """Attempt non-ff merge of plan_sha into line_branch. Returns (status, detail)."""
    try:
        # Get current tip of LINE branch
        ref = api("GET", f"/repos/{SOURCE}/git/ref/heads/{line_branch}", source_token)
        line_sha = ref["object"]["sha"]
        if line_sha == plan_sha:
            return "ALREADY_ALIGNED", line_sha

        # Create merge commit via API
        merge_msg = f"FCP v1.9 FC009: merge certified PLAN baseline {plan_sha} ({plan_name}) into {line_branch}"
        result = api(
            "POST",
            f"/repos/{SOURCE}/merges",
            source_token,
            {
                "base": line_branch,
                "head": plan_sha,
                "commit_message": merge_msg,
            },
        )
        new_sha = result.get("sha", "")
        return "MERGED", new_sha
    except RuntimeError as exc:
        msg = str(exc)
        if "409" in msg or "Conflict" in msg or "merge conflict" in msg.lower():
            return "CONFLICT", msg
        return "ERROR", msg


def main():
    source_token = os.environ.get("FLOPPYC_REPO_TOKEN", "")
    dest_token = os.environ.get("GITHUB_TOKEN", "")
    if not source_token or not dest_token:
        raise RuntimeError("BLOCKED_AUTH")

    # Collect R3 SUCCESS SHAs across fleet
    success_shas = set()
    for peer in FLEET:
        for run in pages(f"/repos/{peer}/actions/workflows/floppyc-private-pilot.yml/runs", dest_token, 3):
            if run.get("conclusion") == "success":
                match = RUN_RE_R3.fullmatch(run.get("display_title", ""))
                if match:
                    success_shas.add(match.group(1))

    print(f"FC009_CERTIFIED_SHAS={len(success_shas)}")

    # Find PLAN branches with certified tips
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
            plan_baselines.setdefault(group, []).append((name, sha))

    notifications = []
    merges_done = 0
    conflicts = 0

    for group, baselines in plan_baselines.items():
        lines = PLAN_TO_LINES.get(group, [])
        for plan_name, plan_sha in baselines:
            print(f"FC009_BASELINE group={group} plan={plan_name} sha={plan_sha}")
            for line_num in lines:
                # Find matching LINE branch (line/N-*)
                line_branch = None
                for b in branches:
                    if b["name"].startswith(f"line/{line_num}-"):
                        line_branch = b["name"]
                        break
                if not line_branch:
                    print(f"FC009_SKIP no branch for line/{line_num}-*")
                    continue

                status, detail = attempt_merge(source_token, line_branch, plan_sha, plan_name)
                print(f"FC009_MERGE line={line_branch} plan={plan_sha} status={status} detail={detail[:120]}")
                if status == "MERGED":
                    merges_done += 1
                    notifications.append(f"MERGED {line_branch} <- {plan_sha} ({plan_name}) new={detail}")
                elif status == "CONFLICT":
                    conflicts += 1
                    notifications.append(f"CONFLICT {line_branch} <- {plan_sha} ({plan_name}) — owner must resolve")
                elif status == "ALREADY_ALIGNED":
                    notifications.append(f"ALIGNED {line_branch} already at {plan_sha}")
                else:
                    notifications.append(f"ERROR {line_branch}: {detail[:200]}")

    # Post summary to issue #1
    if notifications and DEST in FLEET:
        body = "FC009 v1.9 controlled alignment results:\n\n" + "\n".join(notifications)
        body += f"\n\nMerges: {merges_done}  Conflicts: {conflicts}"
        body += "\n\nFCP v1.9 — controlled PLAN→LINE merge. Conflicts returned to owner. No promotion."
        try:
            api("POST", f"/repos/{DEST}/issues/1/comments", dest_token, {"body": body})
            print(f"FC009_ISSUE_COMMENT_POSTED repo={DEST}")
        except Exception as exc:
            print(f"FC009_ISSUE_COMMENT_FAILED {type(exc).__name__}")

    print(f"FC009_MERGES={merges_done}")
    print(f"FC009_CONFLICTS={conflicts}")
    print("FC009_STATUS=CONTROLLED_MERGE_ATTEMPTED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FC009_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
