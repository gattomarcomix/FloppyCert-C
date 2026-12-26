#!/usr/bin/env python3
"""Read-only cross-repository infrastructure alignment audit."""
import json
import os
import sys
import urllib.request
from pathlib import Path

REPOS = ("FloppyCert", "FloppyCert-A", "FloppyCert-B", "FloppyCert-C")
POLICY = Path(__file__).resolve().parents[1] / "config/alignment_guard.json"


def api(repo, suffix, token):
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "FloppyCert-alignment-guard"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(
        "https://api.github.com/repos/gattomarcomix/" + repo + suffix,
        headers=headers)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def inventory(repo, token):
    head = api(repo, "/git/ref/heads/main", token)["object"]["sha"]
    root = api(repo, "/git/commits/" + head, token)["tree"]["sha"]
    files = {}
    pending = [("", root)]
    while pending:
        prefix, sha = pending.pop()
        result = api(repo, "/git/trees/" + sha, token)
        if result.get("truncated") is not False:
            raise ValueError("ALIGNMENT_INCOMPLETE_TREE:" + repo)
        for item in result["tree"]:
            path = prefix + item["path"]
            if item["type"] == "tree":
                if prefix or path in ("tools", "docs", "config", ".github"):
                    pending.append((path + "/", item["sha"]))
            elif item["type"] == "blob":
                files[path] = item["sha"]
    return head, files


def reconciliation_plan(inventories, approved_blobs):
    """Plan repairs from independently approved blob identities; never elect a winner."""
    import re
    if set(inventories) != set(REPOS):
        raise ValueError("ALIGNMENT_INCOMPLETE_INVENTORY")
    plan = []
    for path, expected in sorted(approved_blobs.items()):
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
            raise ValueError("ALIGNMENT_INVALID_APPROVED_BLOB")
        sources = [repo for repo in REPOS if inventories[repo].get(path) == expected]
        targets = [repo for repo in REPOS if inventories[repo].get(path) != expected]
        if targets:
            plan.append({"path": path, "expected": expected, "sources": sources,
                         "targets": targets, "status": "READY" if sources else "HOLD_NO_APPROVED_SOURCE"})
    return plan


def audit(policy, inventories):
    if (policy["schema_version"] != 1 or policy["branch"] != "main"
            or tuple(policy["repositories"]) != REPOS
            or set(inventories) != set(REPOS)):
        raise ValueError("ALIGNMENT_INVALID_POLICY")
    common = set(policy["common"]) | {"config/alignment_guard.json",
                                      "tools/fc_alignment_guard.py"}
    variants = policy["observed_variants"]
    if common.intersection(variants):
        raise ValueError("ALIGNMENT_OVERLAPPING_POLICY")
    issues = []
    for path in sorted(common):
        values = {repo: inventories[repo].get(path) for repo in REPOS}
        if None in values.values() or len(set(values.values())) != 1:
            issues.append({"path": path, "kind": "COMMON_DRIFT", "actual": values})
    for path, expected in sorted(variants.items()):
        if set(expected) != set(REPOS):
            raise ValueError("ALIGNMENT_INVALID_VARIANT:" + path)
        actual = {repo: inventories[repo].get(path) for repo in REPOS}
        if actual != expected:
            issues.append({"path": path, "kind": "VARIANT_DRIFT",
                           "expected": expected, "actual": actual})
    shared = set.intersection(*(set(inventories[r]) for r in REPOS))
    for path in sorted(shared - common - set(variants)):
        if path.startswith(("tools/", "docs/", "config/", ".github/workflows/")):
            issues.append({"path": path, "kind": "UNCLASSIFIED_SHARED"})
    return issues


def main():
    policy = json.loads(POLICY.read_text(encoding="utf-8"))
    token = os.environ.get("GITHUB_TOKEN", "")
    snapshots = {repo: inventory(repo, token) for repo in REPOS}
    issues = audit(policy, {repo: value[1] for repo, value in snapshots.items()})
    print(json.dumps({"status": "DRIFT" if issues else "BASELINE_MATCH",
                      "heads": {repo: value[0] for repo, value in snapshots.items()},
                      "issues": issues,
                      "variant_review_status": policy["variant_status"],
                      "variant_review_count": len(policy["observed_variants"])},
                     indent=2))
    return 1 if issues else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("ALIGNMENT_ERROR:" + str(exc), file=sys.stderr)
        sys.exit(2)
