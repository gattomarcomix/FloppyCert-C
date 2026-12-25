"""Staged universal queue admission. No production activation."""
import re

def validate_queue(document, rid, sha, selector):
    if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", rid):
        raise ValueError("invalid_request_id")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("invalid_sha")
    rows = document.get("requests")
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("invalid_queue")
    matches = [r for r in rows if r.get("id") == rid or r.get("request_id") == rid]
    if len(matches) != 1:
        raise ValueError("request_identity_not_unique")
    row = matches[0]
    if row.get("id", row.get("request_id")) != rid or ("request_id" in row and row["request_id"] != rid):
        raise ValueError("request_identity_conflict")
    dispatched = row.get("dispatched_at")
    if (row.get("service") != "DEV_TEST" or row.get("sha") != sha
            or (row.get("test") or "") != selector or row.get("state") != "PENDING"
            or not isinstance(dispatched, str) or not dispatched.strip()):
        raise ValueError("request_not_authorized_or_not_dispatched")
    if selector in ("", "smoke", "build") and row.get("execution"):
        raise ValueError("legacy_selector_must_not_override_execution")
    return row
