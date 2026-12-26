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


def git_blob_sha_chunks(chunks, size):
    """Hash a bounded-memory byte stream with exact declared length."""
    if type(size) is not int or size < 0:
        raise ValueError("BLOB_INVALID_SIZE")
    digest = hashlib.sha1()
    digest.update(b"blob " + str(size).encode("ascii") + b"\0")
    received = 0
    for chunk in chunks:
        if not isinstance(chunk, bytes):
            raise TypeError("Git blob chunks require bytes")
        received += len(chunk)
        if received > size:
            raise ValueError("BLOB_SIZE_MISMATCH")
        digest.update(chunk)
    if received != size:
        raise ValueError("BLOB_SIZE_MISMATCH")
    return digest.hexdigest()
