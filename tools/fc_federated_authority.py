"""Pure authorization checks against an independently authenticated policy.

Membership alone grants nothing. This module does not authenticate policy,
persist generations, transfer fences or dispatch work.
"""
from fc_federated_identity import is_federated_worker
from fc_object_contract import validate_object_contract


def authorized_worker(contract, binding, authenticated_worker, *,
                      policy_verified=False, operation="publish"):
    """Check an exact object/authority binding and explicit operation grant.

    The caller must bind the trusted policy to the current authoritative head.
    Transfer authorization does not replace the atomic fencing transaction.
    """
    if policy_verified is not True or not is_federated_worker(authenticated_worker):
        return False
    if operation not in ("publish", "transfer"):
        return False
    try:
        policy = validate_object_contract(contract)
        if type(binding) is not dict or set(binding) != {
                "object_id", "authority", "publish", "transfer"}:
            return False
        if (binding["object_id"] != policy["object_id"]
                or binding["authority"] != policy["authority"]):
            return False
        for key in ("publish", "transfer"):
            workers = binding[key]
            if type(workers) is not list:
                return False
            if not all(is_federated_worker(worker) for worker in workers):
                return False
            if len(set(workers)) != len(workers):
                return False
        if operation == "transfer" and policy["strategy"] != "EXCLUSIVE":
            return False
        return authenticated_worker in binding[operation]
    except (ValueError, TypeError, KeyError):
        return False
