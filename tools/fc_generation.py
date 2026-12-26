"""Shared monotonic generation checks for authenticated objects."""


def compare_generation(previous, candidate, same_content):
    """Compare generations within one already authenticated object identity.

    Authentication, object scope and persistent trust anchors belong to caller.
    same_content must be an explicit boolean from the object's equality policy.
    """
    if (type(previous) is not int or previous < 0
            or type(candidate) is not int or candidate < 0
            or type(same_content) is not bool):
        raise ValueError("FCE_INVALID_GENERATION")
    if candidate < previous:
        return "ROLLBACK"
    if candidate == previous:
        return "UNCHANGED" if same_content else "CONFLICT"
    return "ADVANCE"


def require_minimum_generation(generation, minimum):
    """Reject invalid or stale generation relative to an authenticated floor."""
    if (type(generation) is not int or generation < 0
            or type(minimum) is not int or minimum < 0):
        raise ValueError("FCE_INVALID_GENERATION")
    if generation < minimum:
        raise ValueError("FCE_STALE_GENERATION")
    return generation


def reconcile_generation_floor(local, trusted, candidate):
    """Combine authenticated external floor and optional local high-water mark.

    Missing local state never implies generation zero. The external floor is
    mandatory and must be independently authenticated and fresh by the caller.
    This function cannot detect rollback of both trust sources.
    """
    require_minimum_generation(trusted, 0)
    if local is not None:
        require_minimum_generation(local, 0)
    floor = trusted if local is None else max(local, trusted)
    require_minimum_generation(candidate, floor)
    return candidate


def persist_generation_floor(path, trusted, candidate, expected_digest):
    """Advance a local high-water mark under cooperative lock and digest CAS.

    The caller must bind path and trusted floor to the same authenticated
    object identity. A restored local file is not independent trust evidence.
    """
    import json
    from fc_atomic_persistence import atomic_publish, exclusive_writer, open_cas_stream
    from pathlib import Path
    path = Path(path)
    require_minimum_generation(trusted, 0)
    require_minimum_generation(candidate, trusted)
    with exclusive_writer(path):
        with open_cas_stream(path, expected_digest, "FCE_FLOOR_CAS_CONFLICT") as handle:
            if handle is None:
                local = None
            else:
                record = json.load(handle)
                if (not isinstance(record, dict)
                        or set(record) != {"schema_version", "generation"}
                        or type(record["schema_version"]) is not int
                        or record["schema_version"] != 1):
                    raise ValueError("FCE_INVALID_FLOOR_RECORD")
                local = require_minimum_generation(record["generation"], 0)
        generation = reconcile_generation_floor(local, trusted, candidate)
        if local == generation:
            return "UNCHANGED"
        raw = (json.dumps({"schema_version": 1, "generation": generation},
                          sort_keys=True) + "\n").encode("utf-8")
        atomic_publish(path, lambda handle: handle.write(raw))
        return "ADVANCE"
