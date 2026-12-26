"""Exclusive publication adapter for a single trusted repository branch.

The fence and protected file must reside on the same branch. All ownership
transfers and protected writes must use conditional commits on that branch.
Caller supplies authenticated writer identity and authorized paths.
"""
import json
from fc_writer_fence import fence_matches
from fc_blob_identity import git_blob_sha
from fc_remote_cas import observe_remote_file, remote_file_transaction


def fenced_publish(repository, branch, fence_path, object_path, object_id,
                   authenticated_writer, presented, expected_head,
                   previous_blob, raw, message, read, read_blob, execute):
    """Read fence at a pinned head, then publish only against that same head.

    read_blob(repository, oid) returns authenticated raw Git blob bytes.
    No retry or authority transfer is performed here.
    """
    if fence_path == object_path:
        return ("HOLD_FENCE_PATH", None)
    head, fence_blob = observe_remote_file(repository, branch, fence_path, read)
    if head != expected_head or fence_blob is None:
        return ("HOLD_FENCE_PRECONDITION", None)
    try:
        data = read_blob(repository, fence_blob)
        if not isinstance(data, bytes) or git_blob_sha(data) != fence_blob:
            return ("HOLD_FENCE_IDENTITY", None)
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("FCE_DUPLICATE_FENCE_FIELD")
                result[key] = value
            return result
        current = json.loads(data, object_pairs_hook=unique_pairs)
    except (OSError, RuntimeError, ValueError, TypeError):
        return ("HOLD_FENCE_UNVERIFIED", None)
    if not fence_matches(current, presented, object_id, authenticated_writer):
        return ("HOLD_STALE_FENCE", None)
    return remote_file_transaction(repository, branch, object_path,
                                   expected_head, previous_blob, raw,
                                   message, read, execute)


def transfer_fence(repository, branch, fence_path, object_id, expected_head,
                   expected_fence, new_writer, message, read, read_blob, execute,
                   *, transfer_authorized=False):
    """Advance the existing fence through the same branch CAS as publication.

    Authorization is an external trusted attestation, not a credential.
    Missing state cannot bootstrap an epoch. No retry on uncertain outcomes.
    """
    from fc_writer_fence import validate_fence, next_fence
    if transfer_authorized is not True:
        return ("HOLD_TRANSFER_AUTHORITY", None)
    try:
        expected = validate_fence(expected_fence)
        if expected["object_id"] != object_id:
            return ("HOLD_FENCE_IDENTITY", None)
        proposed = next_fence(expected, new_writer)
        head, oid = observe_remote_file(repository, branch, fence_path, read)
        if head != expected_head or oid is None:
            return ("HOLD_FENCE_PRECONDITION", None)
        raw = read_blob(repository, oid)
        if not isinstance(raw, bytes) or git_blob_sha(raw) != oid:
            return ("HOLD_FENCE_IDENTITY", None)
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("FCE_DUPLICATE_FENCE_FIELD")
                result[key] = value
            return result
        current = validate_fence(json.loads(raw, object_pairs_hook=unique_pairs))
        if current != expected:
            return ("HOLD_STALE_FENCE", None)
        candidate = (json.dumps(proposed, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        return ("HOLD_FENCE_UNVERIFIED", None)
    return remote_file_transaction(repository, branch, fence_path,
                                   expected_head, oid, candidate,
                                   message, read, execute)


def reconcile_exclusive(contract, previous, candidate, previous_raw,
                        candidate_raw, previous_blob, candidate_blob, *,
                        repository, branch, fence_path, object_path,
                        authenticated_writer, presented, expected_head,
                        message, read, read_blob, execute,
                        authority_verified=False, freshness_verified=False):
    """Classify verified bytes and route advances only through fenced CAS.

    The trusted caller binds policy, generations, blob identities and paths
    to the same object and expected head. No standalone ADVANCE is returned.
    """
    from fc_object_contract import validate_object_contract
    from fc_sync_decision import decide_exclusive
    try:
        policy = validate_object_contract(contract)
        if policy["strategy"] != "EXCLUSIVE":
            return ("HOLD", None)
        if not isinstance(previous_raw, bytes) or not isinstance(candidate_raw, bytes):
            return ("HOLD", None)
        if (git_blob_sha(previous_raw) != previous_blob
                or git_blob_sha(candidate_raw) != candidate_blob):
            return ("HOLD", None)
        decision = decide_exclusive(
            policy, previous, candidate, previous_raw == candidate_raw,
            authority_verified=authority_verified, identity_verified=True,
            freshness_verified=freshness_verified,
            exclusive_writer_verified=True)
        if decision != "ADVANCE":
            return (decision, None)
        return fenced_publish(
            repository, branch, fence_path, object_path, policy["object_id"],
            authenticated_writer, presented, expected_head, previous_blob,
            candidate_raw, message, read, read_blob, execute)
    except (ValueError, TypeError, OSError, RuntimeError, KeyError):
        return ("HOLD", None)
