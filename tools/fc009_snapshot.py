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
    bundle_path = directory / "fc009_verified_bundle.json"
    with bundle_path.open(encoding="utf-8") as handle:
        bundle = json.load(handle)
    if (not isinstance(bundle, dict) or bundle.get("schema_version") != 1
            or not isinstance(bundle.get("authority_bytes_hex"), str)):
        raise ValueError("FC009_INVALID_LOCAL_BUNDLE")
    return verify_authority_bytes(
        bundle.get("snapshot"), bytes.fromhex(bundle["authority_bytes_hex"]),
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


def persist_verified_bundle(path, snapshot, raw, trusted_commit, trusted_blob,
                            minimum_generation, expected_digest, *,
                            previous_trust=None):
    """Atomic local replacement with cooperative exclusive writer lock.

    Existing bundle digest is a CAS precondition. POSIX kernel locks recover on exit.
    Trust anchors must be authenticated outside this function.
    """
    import os
    import tempfile
    import fcntl
    from pathlib import Path
    path = Path(path)
    incoming = verify_authority_bytes(snapshot, raw, trusted_commit, trusted_blob,
                                      minimum_generation)
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    temporary = None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = path.read_bytes() if path.exists() else None
        actual = hashlib.sha256(previous).hexdigest() if previous is not None else None
        if actual != expected_digest:
            raise ValueError("FC009_BUNDLE_CAS_CONFLICT")
        if previous is not None:
            current = json.loads(previous)
            if previous_trust is None or len(previous_trust) != 3:
                raise ValueError("FC009_PREVIOUS_TRUST_REQUIRED")
            if current.get("schema_version") != 1:
                raise ValueError("FC009_INVALID_LOCAL_BUNDLE")
            old_snapshot = current["snapshot"]
            old_raw = bytes.fromhex(current["authority_bytes_hex"])
            old_registry = verify_authority_bytes(
                old_snapshot, old_raw, *previous_trust)
            if reconcile_verified_registry(old_registry, incoming) == "UNCHANGED":
                return "UNCHANGED"
        bundle = {"schema_version": 1, "snapshot": snapshot,
                  "authority_bytes_hex": raw.hex()}
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=path.parent, delete=False) as handle:
            temporary = handle.name
            json.dump(bundle, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return "ADVANCE"
    finally:
        if temporary is not None:
            os.unlink(temporary)
        os.close(fd)


def synchronize_local_bundle(root, fetch_authority, previous_trust, incoming_trust):
    """Refresh historical evidence from an authenticated transport adapter.

    The caller supplies independently authenticated (commit, blob, generation)
    anchors. Transport failures propagate without changing the local bundle.
    This operation never grants qualification or emits binding orders.
    """
    from pathlib import Path
    path = Path(root) / "registry" / "fc009_verified_bundle.json"
    previous = path.read_bytes()
    current = json.loads(previous)
    if current.get("schema_version") != 1:
        raise ValueError("FC009_INVALID_LOCAL_BUNDLE")
    verify_authority_bytes(current["snapshot"],
                           bytes.fromhex(current["authority_bytes_hex"]),
                           *previous_trust)
    commit, blob, minimum = incoming_trust
    raw = fetch_authority(commit, blob)
    if not isinstance(raw, bytes):
        raise ValueError("FC009_INVALID_AUTHORITY_BYTES")
    snapshot = {"schema_version": 1, "authority_repository": AUTHORITY,
                "authority_commit": commit, "authority_blob": blob,
                "registry": json.loads(raw)}
    status = persist_verified_bundle(
        path, snapshot, raw, commit, blob, minimum,
        hashlib.sha256(previous).hexdigest(), previous_trust=previous_trust)
    return {"status": status, "generation": snapshot["registry"]["generation"],
            "binding_orders_allowed": False}


def registry_sync_event(repository, branch, before, after, changed_paths):
    """Classify a verified push event; caller must authenticate event provenance.

    A missed event is recovered by comparing authoritative registry generations
    during the periodic poll. Replica writes must not trigger another fanout.
    """
    if repository != AUTHORITY or branch != "refs/heads/main":
        return False
    if (not isinstance(before, str) or not SHA.fullmatch(before)
            or not isinstance(after, str) or not SHA.fullmatch(after)
            or before == "0" * 40 or after == "0" * 40):
        raise ValueError("FC009_INVALID_SYNC_EVENT")
    if not isinstance(changed_paths, (list, tuple, set)) or any(
            not isinstance(path, str) for path in changed_paths):
        raise ValueError("FC009_INVALID_SYNC_PATHS")
    return before != after and "registry/qualified_baselines.json" in changed_paths
