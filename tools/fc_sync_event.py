"""Shared classification of authenticated authoritative push events."""
import re

SHA = re.compile(r"[0-9a-f]{40}")


def authoritative_change(repository, branch, before, after, changed_paths,
                         *, authority, authoritative_path):
    """Classify a push without granting authority or scheduling any work.

    Caller authenticates provenance and supplies object-specific authority.
    Replica pushes cannot trigger authoritative fanout.
    """
    if not isinstance(authority, str) or not authority or not isinstance(authoritative_path, str) or not authoritative_path:
        raise ValueError("FCE_INVALID_SYNC_POLICY")
    if repository != authority or branch != "refs/heads/main":
        return False
    if (not isinstance(before, str) or not SHA.fullmatch(before)
            or not isinstance(after, str) or not SHA.fullmatch(after)
            or before == "0" * 40 or after == "0" * 40):
        raise ValueError("FCE_INVALID_SYNC_EVENT")
    if not isinstance(changed_paths, (list, tuple, set)) or any(
            not isinstance(path, str) for path in changed_paths):
        raise ValueError("FCE_INVALID_SYNC_PATHS")
    return before != after and authoritative_path in changed_paths


def synchronization_identity(authority, path, generation, blob):
    """Stable identity of an authenticated object version, not a delivery ID."""
    import hashlib
    import json
    from fc_generation import require_minimum_generation
    if not isinstance(authority, str) or not authority or not isinstance(path, str) or any(p in ("", ".", "..") for p in path.split("/")):
        raise ValueError("FCE_INVALID_SYNC_OBJECT")
    require_minimum_generation(generation, 0)
    if not isinstance(blob, str) or not SHA.fullmatch(blob) or blob == "0"*40:
        raise ValueError("FCE_INVALID_SYNC_BLOB")
    payload = json.dumps(["FCE_SYNC_V1", authority, path, generation, blob],
                         ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def classify_synchronization(authority, path, current, incoming, trusted_floor):
    """Compare authenticated version tuples (generation, blob).

    A missing local version requires an independent trusted floor. A trigger
    and a periodic observation use the same identity and reconciliation rule.
    This is a state-based decision, not a durable delivery receipt.
    """
    from fc_generation import compare_generation, require_minimum_generation
    generation, blob = incoming
    identity = synchronization_identity(authority, path, generation, blob)
    require_minimum_generation(trusted_floor, 0)
    if current is not None:
        previous, previous_blob = current
        synchronization_identity(authority, path, previous, previous_blob)
        status = compare_generation(previous, generation, previous_blob == blob)
        if status in ("ROLLBACK", "CONFLICT"):
            return status, identity
    else:
        status = "ADVANCE"
    if generation < trusted_floor:
        return "ROLLBACK", identity
    return status, identity
