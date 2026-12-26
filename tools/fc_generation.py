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
