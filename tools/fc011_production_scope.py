"""Production scope validation only; not authentication or publication authority."""

import re

REPOSITORY = "gattomarcomix/FloppyC"
ACTOR = re.compile(r"(?:LINE-[0-7]|PLAN-001\.[A-D]|PLAN-002\.[A-C])")
RESERVED = frozenset(("main", "integration", "master"))

def validate_scope(actor, repository, branch, registry):
    """Actor must be independently authenticated by the caller."""
    if type(actor) is not str or not ACTOR.fullmatch(actor):
        return False
    if repository != REPOSITORY or type(branch) is not str or not branch:
        return False
    if type(registry) is not dict or type(registry.get("schema_version")) is not int or registry["schema_version"] != 1:
        return False
    reserved = registry.get("reserved")
    rows = registry.get("associations")
    if type(reserved) is not list or any(type(x) is not str for x in reserved):
        return False
    if branch in RESERVED or branch in reserved:
        return False
    if type(rows) is not list or any(type(x) is not dict for x in rows):
        return False
    matches = [x for x in rows if x.get("actor") == actor and x.get("repository") == repository]
    if len(matches) != 1:
        return False
    branches = matches[0].get("authorized_branches")
    return (type(branches) is list and all(type(x) is str for x in branches)
            and len(set(branches)) == len(branches) and branch in branches)
