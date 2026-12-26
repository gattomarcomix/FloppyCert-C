"""Staged node-independent source policy. No dispatch or authorization side effects."""

def resolve_source_policy(request, authorized_historical=False):
    """Select source verification mode using independently verified authorization.

    authorized_historical must be supplied by a trusted admission layer, never
    copied from the request. CERT remains branch-head only.
    """
    service = request.get("service")
    policy = request.get("source_policy", "branch_head")
    if service not in ("CERT", "DEV_TEST"):
        raise ValueError("unsupported_service")
    if policy not in ("branch_head", "historical_commit"):
        raise ValueError("invalid_source_policy")
    if policy == "historical_commit":
        if service != "DEV_TEST" or authorized_historical is not True:
            raise ValueError("historical_source_not_authorized")
    return policy


def verify_historical_manifest(request, manifest):
    """Match a manifest already retrieved and authenticated by trusted intake.

    This checks binding, not provenance of the supplied document itself.
    """
    if not isinstance(manifest, dict) or not isinstance(request, dict):
        return False
    rows = manifest.get("requests")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return False
    rid = request.get("id")
    if not isinstance(rid, str) or not rid:
        return False
    matches = [row for row in rows if row.get("id") == rid or row.get("request_id") == rid]
    if len(matches) != 1:
        return False
    row = matches[0]
    if row.get("id") != rid or row.get("request_id", rid) != rid:
        return False
    if request.get("request_id", rid) != rid:
        return False
    if request.get("service") != "DEV_TEST" or request.get("source_policy") != "historical_commit":
        return False
    if not isinstance(request.get("requester"), str) or not request["requester"].strip():
        return False
    if manifest.get("requester") != request["requester"]:
        return False
    for key in ("repository", "branch", "sha", "service", "test", "source_policy"):
        if not isinstance(request.get(key), str) or request[key] != row.get(key):
            return False
    # Bind execution parameters to the authenticated immutable manifest.
    import json
    for key in ("execution", "timeout_seconds", "expected_results", "artifacts", "command", "expected_test_count"):
        if (key in request) != (key in row):
            return False
        if key in request and json.dumps(request[key], sort_keys=True, allow_nan=False) != json.dumps(row[key], sort_keys=True, allow_nan=False):
            return False
    if request["repository"] != "gattomarcomix/FloppyC" or not request["branch"]:
        return False
    import re
    if not re.fullmatch(r"[0-9a-f]{40}", request["sha"]):
        return False
    return True
