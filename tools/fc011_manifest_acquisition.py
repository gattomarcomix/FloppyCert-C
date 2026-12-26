"""Staged immutable manifest acquisition; caller supplies trusted approval."""
import json
import re
import base64
from urllib.parse import quote

def acquire_manifest(api, token, path, revision, approved_revision):
    """Read private manifest at an independently approved immutable revision."""
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid_manifest_revision")
    if revision != approved_revision:
        raise ValueError("manifest_revision_not_approved")
    if not isinstance(path, str) or not re.fullmatch(r"inbox/LINE-0/[A-Za-z0-9_.-]+\.json", path):
        raise ValueError("invalid_manifest_path")
    if not token:
        raise ValueError("missing_private_manifest_token")
    item = api("GET", "/repos/gattomarcomix/FloppyChat/contents/" + quote(path, safe="/") + "?ref=" + revision, token)
    if item.get("_error") or item.get("type") != "file" or item.get("path") != path or item.get("encoding") != "base64":
        raise ValueError("manifest_unavailable")
    raw = base64.b64decode("".join(item["content"].split()), validate=True)
    import hashlib
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if blob != item.get("sha"):
        raise ValueError("manifest_blob_mismatch")
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("duplicate_manifest_key")
            result[k] = v
        return result
    document = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(document, dict):
        raise ValueError("invalid_manifest_document")
    return document
