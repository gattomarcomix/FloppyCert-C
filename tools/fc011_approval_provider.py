"""Staged approval provider backed by an independently trusted immutable index."""
import re
from copy import deepcopy

def build_approval_lookup(index):
    """Caller must authenticate the index before constructing the provider."""
    if not isinstance(index, dict) or type(index.get("schema_version")) is not int or index["schema_version"] != 1:
        raise ValueError("invalid_approval_index")
    rows = index.get("approvals")
    if not isinstance(rows, list):
        raise ValueError("invalid_approval_index")
    records = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("scope"), dict):
            raise ValueError("invalid_approval_record")
        rid = row["scope"].get("request_id")
        if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", rid) or rid in records:
            raise ValueError("invalid_or_duplicate_approval_id")
        records[rid] = deepcopy(row)
    def lookup(rid):
        if not isinstance(rid, str):
            return None
        return deepcopy(records.get(rid))
    return lookup

def load_pinned_approval_index(raw, trusted_digest):
    """Digest must come from trusted deployment configuration, never the request."""
    import hashlib
    import hmac
    import json
    if not isinstance(raw, bytes) or not isinstance(trusted_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", trusted_digest):
        raise ValueError("invalid_approval_pin")
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), trusted_digest):
        raise ValueError("approval_index_digest_mismatch")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_approval_key")
            result[key] = value
        return result
    return build_approval_lookup(json.loads(raw, object_pairs_hook=unique))

def deployment_approval_lookup(root, trusted_environment):
    """Read fixed deployment path; pin comes only from protected worker environment."""
    from pathlib import Path
    digest = trusted_environment.get("FC011_APPROVAL_INDEX_SHA256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("approval_trust_root_not_configured")
    path = Path(root) / "config" / "fc011_approval_index.json"
    return load_pinned_approval_index(path.read_bytes(), digest)
