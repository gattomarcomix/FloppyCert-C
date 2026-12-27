"""Legacy local lookups for machine consumers only. No chat CLI."""
import json

REGISTRY = "registry/authorized_branches.json"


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


if __name__ == "__main__":
    raise SystemExit("Retired CLI. See FCP section 11.")
