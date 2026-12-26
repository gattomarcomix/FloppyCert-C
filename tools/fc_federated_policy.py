"""Read policy evidence from the exact authoritative Git head.

Transport authentication remains the responsibility of the trusted reader.
No policy is installed or activated by this module.
"""
import json
from fc_federated_identity import HUB
from fc_blob_identity import git_blob_sha
from fc_remote_cas import observe_remote_file


def read_pinned_policy(expected_head, policy_path, read, read_blob):
    """Return parsed policy only when head and raw blob identity match."""
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("FCE_DUPLICATE_POLICY_FIELD")
            result[key] = value
        return result

    try:
        head, oid = observe_remote_file(HUB, "main", policy_path, read)
        if head != expected_head or oid is None:
            return None
        raw = read_blob(HUB, oid)
        if type(raw) is not bytes or git_blob_sha(raw) != oid:
            return None
        policy = json.loads(raw, object_pairs_hook=unique_pairs,
                            parse_constant=_reject_constant)
        return policy if type(policy) is dict else None
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return None


def _reject_constant(value):
    raise ValueError("FCE_INVALID_POLICY_CONSTANT")


def validate_pinned_policy(policy, policy_path):
    """Validate exact schema and disjoint paths; return a detached snapshot.

    The caller must select policy_path from trusted configuration, not from
    an untrusted request. This does not grant any operation to any worker.
    """
    from fc_object_contract import validate_object_contract
    from fc_federated_identity import is_federated_worker
    if type(policy) is not dict or set(policy) != {
            "contract", "binding", "fence_path", "object_path"}:
        raise ValueError("FCE_INVALID_POLICY_SCHEMA")
    contract = validate_object_contract(policy["contract"])
    if contract["strategy"] != "EXCLUSIVE":
        raise ValueError("FCE_INVALID_POLICY_STRATEGY")
    binding = policy["binding"]
    if type(binding) is not dict or set(binding) != {
            "object_id", "authority", "publish", "transfer"}:
        raise ValueError("FCE_INVALID_POLICY_BINDING")
    if (binding["object_id"] != contract["object_id"]
            or binding["authority"] != contract["authority"]):
        raise ValueError("FCE_INVALID_POLICY_BINDING")
    for key in ("publish", "transfer"):
        workers = binding[key]
        if (type(workers) is not list
                or not all(is_federated_worker(w) for w in workers)
                or len(set(workers)) != len(workers)):
            raise ValueError("FCE_INVALID_POLICY_GRANTS")
    paths = (policy_path, policy["fence_path"], policy["object_path"])
    for path in paths:
        if (type(path) is not str
                or any(p in ("", ".", "..") for p in path.split("/"))
                or any(ord(c) < 32 or ord(c) == 127 or c == "\\" for c in path)):
            raise ValueError("FCE_INVALID_POLICY_PATH")
    for i, left in enumerate(paths):
        for right in paths[i+1:]:
            if left == right or left.startswith(right+"/") or right.startswith(left+"/"):
                raise ValueError("FCE_OVERLAPPING_POLICY_PATH")
    return dict(contract=contract, binding=dict(
        object_id=binding["object_id"], authority=binding["authority"],
        publish=list(binding["publish"]), transfer=list(binding["transfer"])),
        fence_path=paths[1], object_path=paths[2])


def validate_generation_policy(policy, policy_path):
    """Validate versioned policy with an authoritative generation path.

    Legacy policies remain readable by validate_pinned_policy, but cannot
    authorize the generation-aware publication path.
    """
    if type(policy) is not dict or set(policy) != {
            "schema_version", "contract", "binding", "fence_path",
            "object_path", "generation_path"}:
        raise ValueError("FCE_INVALID_GENERATION_POLICY_SCHEMA")
    if type(policy["schema_version"]) is not int or policy["schema_version"] != 2:
        raise ValueError("FCE_INVALID_GENERATION_POLICY_VERSION")
    base = validate_pinned_policy({key: policy[key] for key in
        ("contract", "binding", "fence_path", "object_path")}, policy_path)
    path = policy["generation_path"]
    if (type(path) is not str
            or any(p in ("", ".", "..") for p in path.split("/"))
            or any(ord(c) < 32 or ord(c) == 127 or c == chr(92) for c in path)):
        raise ValueError("FCE_INVALID_GENERATION_POLICY_PATH")
    for other in (policy_path, base["fence_path"], base["object_path"]):
        if path == other or path.startswith(other+"/") or other.startswith(path+"/"):
            raise ValueError("FCE_OVERLAPPING_POLICY_PATH")
    return dict(base, schema_version=2, generation_path=path)
