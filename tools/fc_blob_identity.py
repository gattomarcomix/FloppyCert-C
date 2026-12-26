"""Shared immutable Git blob identity primitives."""
import hashlib


def git_blob_sha(raw):
    """Return the SHA-1 Git object identity of exact bytes."""
    if not isinstance(raw, bytes):
        raise TypeError("Git blob requires bytes")
    digest = hashlib.sha1()
    digest.update(b"blob " + str(len(raw)).encode("ascii") + b"\0")
    digest.update(raw)
    return digest.hexdigest()
