"""Shared verification of immutable Git REST blob responses."""
import base64
import re
from fc_blob_identity import git_blob_sha


def decode_verified_blob(item, expected):
    """Return exact bytes only after metadata, size and object identity checks."""
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("BLOB_INVALID_IDENTITY")
    if not isinstance(item, dict) or item.get("sha") != expected or item.get("encoding") != "base64":
        raise ValueError("BLOB_INVALID_METADATA")
    encoded = item.get("content")
    if not isinstance(encoded, str):
        raise ValueError("BLOB_INVALID_CONTENT")
    raw = base64.b64decode("".join(encoded.split()), validate=True)
    if type(item.get("size")) is not int or item["size"] != len(raw):
        raise ValueError("BLOB_SIZE_MISMATCH")
    if git_blob_sha(raw) != expected:
        raise ValueError("BLOB_IDENTITY_MISMATCH")
    return raw
