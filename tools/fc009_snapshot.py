"""Validate local FC009 snapshots without granting qualification authority."""
import hashlib
import json
import re

AUTHORITY = "gattomarcomix/FloppyCert"
SHA = re.compile(r"[0-9a-f]{40}")

def validate_snapshot(snapshot, trusted_commit, trusted_blob, minimum_generation):
    """Trust anchors must come from independently authenticated authority evidence."""
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        raise ValueError("FC009_INVALID_SNAPSHOT")
    if snapshot.get("authority_repository") != AUTHORITY:
        raise ValueError("FC009_INVALID_SNAPSHOT_AUTHORITY")
    for key, trusted in (("authority_commit", trusted_commit), ("authority_blob", trusted_blob)):
        if not isinstance(trusted, str) or not SHA.fullmatch(trusted) or snapshot.get(key) != trusted:
            raise ValueError("FC009_UNTRUSTED_SNAPSHOT")
    registry = snapshot.get("registry")
    if not isinstance(registry, dict) or registry.get("schema_version") != 1 or not isinstance(registry.get("plans"), dict):
        raise ValueError("FC009_INVALID_SNAPSHOT_REGISTRY")
    generation = registry.get("generation")
    if type(generation) is not int or type(minimum_generation) is not int or minimum_generation < 0 or generation < minimum_generation:
        raise ValueError("FC009_STALE_SNAPSHOT")
    return registry

def verify_authority_bytes(snapshot, raw, trusted_commit, trusted_blob, minimum_generation):
    """Check exact original Git blob bytes, not a reserialized JSON approximation."""
    registry = validate_snapshot(snapshot, trusted_commit, trusted_blob, minimum_generation)
    if not isinstance(raw, bytes):
        raise ValueError("FC009_INVALID_AUTHORITY_BYTES")
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if digest != trusted_blob or json.loads(raw) != registry:
        raise ValueError("FC009_SNAPSHOT_CONTENT_MISMATCH")
    return registry
