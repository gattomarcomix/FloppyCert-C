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
