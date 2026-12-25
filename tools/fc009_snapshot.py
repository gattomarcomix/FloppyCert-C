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


def load_local_snapshot(root, trusted_commit, trusted_blob, minimum_generation):
    """Read local evidence using independently supplied trust anchors.

    This is historical evidence only; it cannot authorize binding orders.
    """
    from pathlib import Path
    directory = Path(root) / "registry"
    with (directory / "fc009_qualified_snapshot.json").open(encoding="utf-8") as handle:
        snapshot = json.load(handle)
    with (directory / "fc009_authority_evidence.json").open(encoding="utf-8") as handle:
        evidence = json.load(handle)
    if (evidence.get("schema_version") != 1
            or evidence.get("authority_repository") != AUTHORITY
            or evidence.get("authority_commit") != trusted_commit
            or evidence.get("authority_blob") != trusted_blob
            or evidence.get("encoding") != "utf-8"
            or not isinstance(evidence.get("authority_text"), str)):
        raise ValueError("FC009_INVALID_LOCAL_EVIDENCE")
    return verify_authority_bytes(snapshot, evidence["authority_text"].encode("utf-8"),
                                  trusted_commit, trusted_blob, minimum_generation)


def load_registry_for_mode(mode, coordinated_loader, local_loader):
    """Return registry and explicit authority scope; never silently fall back."""
    if mode == "coordinated":
        return {"registry": coordinated_loader(), "binding_orders_allowed": True}
    if mode == "independent":
        return {"registry": local_loader(), "binding_orders_allowed": False}
    raise ValueError("FC009_INVALID_OPERATION_MODE")


def reconcile_verified_registry(current, incoming):
    """Compare already authenticated registries before any persistent write.

    Equal generations must have equal contents. Never silently roll back.
    """
    for registry in (current, incoming):
        if (not isinstance(registry, dict) or registry.get("schema_version") != 1
                or type(registry.get("generation")) is not int
                or registry["generation"] < 0
                or not isinstance(registry.get("plans"), dict)):
            raise ValueError("FC009_INVALID_RECONCILIATION_REGISTRY")
    previous, candidate = current["generation"], incoming["generation"]
    if candidate < previous:
        raise ValueError("FC009_RECONCILIATION_ROLLBACK")
    if candidate == previous:
        if incoming != current:
            raise ValueError("FC009_RECONCILIATION_CONFLICT")
        return "UNCHANGED"
    return "ADVANCE"
