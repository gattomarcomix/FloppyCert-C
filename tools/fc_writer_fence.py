"""Pure fencing transitions; persistence must use an atomic shared CAS.

A fence is not a lease, credential or distributed lock. The trusted store
must bind the fence and protected object publication to the same CAS.
"""
import re

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")


def validate_fence(state):
    if not isinstance(state, dict) or set(state) != {"object_id", "epoch", "writer"}:
        raise ValueError("FCE_INVALID_FENCE")
    if type(state["epoch"]) is not int or state["epoch"] < 0:
        raise ValueError("FCE_INVALID_FENCE_EPOCH")
    for key in ("object_id", "writer"):
        value = state[key]
        if key == "writer":
            from fc_federated_identity import is_federated_worker
            if is_federated_worker(value):
                continue
        if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
            raise ValueError("FCE_INVALID_FENCE_IDENTITY")
    return dict(state)


def next_fence(current, writer):
    """Propose a new epoch, including when reacquiring for the same writer.

    Caller must authorize the writer and atomically replace current.
    Never reconstruct a missing current state from an untrusted request.
    """
    state = validate_fence(current)
    return validate_fence(dict(object_id=state["object_id"],
                               epoch=state["epoch"]+1, writer=writer))


def fence_matches(current, presented, object_id, authenticated_writer):
    """Check a snapshot only; true does not authorize a later write."""
    try:
        actual = validate_fence(current)
        claimed = validate_fence(presented)
    except ValueError:
        return False
    return (actual == claimed
            and isinstance(object_id, str)
            and isinstance(authenticated_writer, str)
            and actual["object_id"] == object_id
            and actual["writer"] == authenticated_writer)
