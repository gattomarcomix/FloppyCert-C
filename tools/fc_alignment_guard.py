#!/usr/bin/env python3
"""Read-only cross-repository infrastructure alignment audit."""
import json
import os
import sys
import urllib.request
from pathlib import Path
from fc_blob_identity import git_blob_sha
from fc_blob_acquisition import decode_verified_blob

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
    from fc_api_budget import observe
    with observe("fc_alignment_guard", req, token) as record:
        with urllib.request.urlopen(req, timeout=30) as response:
            record(response)
            return json.load(response)


def inventory(repo, token, tree_cache=None):
    head = api(repo, "/git/ref/heads/main", token)["object"]["sha"]
    root = api(repo, "/git/commits/" + head, token)["tree"]["sha"]
    files = {}
    pending = [("", root)]
    while pending:
        prefix, sha = pending.pop()
        result = (api(repo, "/git/trees/" + sha, token) if tree_cache is None
                  else tree_cache.get(repo, sha, token))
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


def acquire_approved_blob(path, expected, sources, token, fetch=None):
    """Acquire immutable bytes from any eligible replica, verifying Git blob identity."""
    import re
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("ALIGNMENT_INVALID_APPROVED_BLOB")
    if not isinstance(path, str) or not path or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("ALIGNMENT_INVALID_PATH")
    if not sources or any(repo not in REPOS for repo in sources):
        raise ValueError("ALIGNMENT_INVALID_SOURCES")
    fetch = api if fetch is None else fetch
    for repo in dict.fromkeys(sources):
        try:
            item = fetch(repo, "/git/blobs/" + expected, token)
            return decode_verified_blob(item, expected)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    raise ValueError("ALIGNMENT_NO_VERIFIED_BLOB")


def acquire_approved_stream(path, expected, size, sources, token, fetch=None):
    """Acquire a verified temporary file from an eligible replica.

    Size and identity must originate from approved metadata. The caller
    owns the returned file. Never fall back to an unbounded JSON read.
    """
    import re
    from fc_blob_acquisition import acquire_github_blob
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("ALIGNMENT_INVALID_APPROVED_BLOB")
    if type(size) is not int or size < 0:
        raise ValueError("ALIGNMENT_INVALID_SIZE")
    if not isinstance(path, str) or not path or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("ALIGNMENT_INVALID_PATH")
    if not sources or any(repo not in REPOS for repo in sources):
        raise ValueError("ALIGNMENT_INVALID_SOURCES")
    fetch = acquire_github_blob if fetch is None else fetch
    for repo in dict.fromkeys(sources):
        try:
            return fetch("gattomarcomix/" + repo, expected, size, token)
        except (OSError, ValueError):
            continue
    raise ValueError("ALIGNMENT_NO_VERIFIED_BLOB")


def apply_verified_blob(repo, path, expected, previous, raw, read_current, compare_and_swap):
    """Apply one approved blob using an injected atomic conditional writer.

    The writer must enforce the observed revision and blob in one operation.
    No unconditional retry or overwrite is permitted.
    """
    import re
    if repo not in REPOS or not isinstance(path, str) or not path.startswith(("config/", "tools/", "docs/", ".github/workflows/")) or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("ALIGNMENT_INVALID_TARGET")
    if not isinstance(raw, bytes) or not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("ALIGNMENT_INVALID_APPROVED_BLOB")
    if git_blob_sha(raw) != expected:
        raise ValueError("ALIGNMENT_BLOB_MISMATCH")
    head, current = read_current(repo, path)
    if current == expected:
        return "ALREADY_ALIGNED"
    if current != previous:
        return "HOLD_CONCURRENT_CHANGE"
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("ALIGNMENT_INVALID_HEAD")
    if compare_and_swap(repo, path, head, current, raw) is not True:
        return "HOLD_CONCURRENT_CHANGE"
    _, observed = read_current(repo, path)
    return "ALIGNED" if observed == expected else "HOLD_POSTFLIGHT_DRIFT"


def git_compare_and_swap(repo, path, head, previous, raw, execute):
    """Use GitHub's expectedHeadOid atomic commit contract on explicit main.

    execute is an authenticated GraphQL transport; no force update or retry.
    """
    import base64
    import re
    if repo not in REPOS or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("ALIGNMENT_INVALID_TARGET")
    if not isinstance(path, str) or not path.startswith(("config/", "tools/", "docs/")) or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("ALIGNMENT_INVALID_PATH")
    if not isinstance(raw, bytes):
        raise ValueError("ALIGNMENT_INVALID_CONTENT")
    from fc_remote_cas import commit_file_cas
    return commit_file_cas("gattomarcomix/" + repo, "main", path, head, raw,
                           "Alignment: reconcile approved " + path, execute) is not None



def reconcile_approved(inventories, approved_blobs, token, read_current, writer, fetch=None):
    """Run one bounded reconciliation pass against independently approved identities."""
    results = []
    for item in reconciliation_plan(inventories, approved_blobs):
        path, expected = item["path"], item["expected"]
        if item["status"] != "READY":
            results.append({"path": path, "status": item["status"]})
            continue
        if not path.startswith(("config/", "tools/", "docs/")):
            results.append({"path": path, "status": "HOLD_UNSUPPORTED_PATH"})
            continue
        try:
            raw = acquire_approved_blob(path, expected, item["sources"], token, fetch)
        except ValueError:
            results.append({"path": path, "status": "HOLD_NO_VERIFIED_BLOB"})
            continue
        for repo in item["targets"]:
            status = apply_verified_blob(repo, path, expected, inventories[repo].get(path),
                                         raw, read_current, writer)
            results.append({"path": path, "repo": repo, "status": status})
    return results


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
    cache_root = os.getenv("FC_ALIGNMENT_TREE_CACHE")
    if cache_root:
        from fc_alignment_tree_cache import PersistentTreeCache
        cache = PersistentTreeCache(api, cache_root)
        snapshots = {repo: inventory(repo, token, tree_cache=cache) for repo in REPOS}
        print("FC_ALIGNMENT_CACHE " + json.dumps({"hits": cache.hits, "misses": cache.misses}))
    else:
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
