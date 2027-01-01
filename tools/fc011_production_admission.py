"""Production admission binding; caller must supply independently authenticated evidence."""
import hashlib
import json
import re
from fc011_production_scope import validate_scope

def request_digest(request):
    return hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()

def admit(request, registry, lookup_authenticated):
    """No authority is derived from request fields alone. No write side effects."""
    if (type(request) is not dict or request.get("service") != "DEV_TEST"
            or request.get("test") != "patch_exec_private_build"
            or request.get("source_policy", "branch_head") != "branch_head"
            or "execution" in request):
        return False
    rid = request.get("id")
    if type(rid) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", rid):
        return False
    manifest = request.get("patch_exec")
    if type(manifest) is not dict or manifest.get("publication_authorized") is not False:
        return False
    if manifest.get("request_id") != rid:
        return False
    actor = request.get("requester")
    repo, branch = manifest.get("repository"), manifest.get("branch")
    if not validate_scope(actor, repo, branch, registry):
        return False
    if manifest.get("actor") != actor or request.get("repository") != repo or request.get("branch") != branch:
        return False
    head = manifest.get("expected_head")
    if type(head) is not str or not re.fullmatch(r"[0-9a-f]{40}", head) or request.get("sha") != head:
        return False
    try:
        evidence = lookup_authenticated(rid)
        expected = dict(request_id=rid, actor=actor, repository=repo, branch=branch,
                        expected_head=head, request_digest=request_digest(request))
    except (ValueError, TypeError, KeyError):
        return False
    return (type(evidence) is dict and evidence.get("revoked") is False
            and evidence.get("scope") == expected)


def admit_owner_ingress(request, registry, event, env):
    """Bind DEV_TEST to an authenticated owner push; not independent chat identity.

    Caller must verify that the request is the sole added file in the exact
    event commit before invoking this function.
    """
    try:
        sender = event["sender"]
        repository = event["repository"]
        if not (sender["login"] == env["GITHUB_ACTOR"] == "gattomarcomix"
                and sender["id"] == repository["owner"]["id"]
                and repository["full_name"] == env["GITHUB_REPOSITORY"] == "gattomarcomix/FloppyCert-C"
                and repository["fork"] is False
                and env["GITHUB_RUN_ATTEMPT"] == "1"
                and repository["private"] is False
                and env["GITHUB_EVENT_NAME"] == "push"
                and event["ref"] == "refs/heads/main"
                and event["forced"] is False
                and event["after"] == env["GITHUB_SHA"] == env["GITHUB_WORKFLOW_SHA"]):
            return False
        m = request["patch_exec"]
        scope = dict(request_id=request["id"], actor=request["requester"],
                     repository=m["repository"], branch=m["branch"],
                     expected_head=m["expected_head"], request_digest=request_digest(request))
        return admit(request, registry, lambda rid: dict(revoked=False, scope=scope)
                     if rid == scope["request_id"] else None)
    except (KeyError, TypeError, ValueError):
        return False
