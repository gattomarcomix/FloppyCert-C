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
