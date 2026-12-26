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
