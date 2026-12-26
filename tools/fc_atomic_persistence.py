"""Shared POSIX atomic file publication primitive."""
import os
import tempfile
from pathlib import Path


def atomic_publish(path, write):
    """Publish through a same-directory temporary file.

    Caller owns authorization and any required writer lock/CAS.
    write receives a binary file. A directory fsync failure after replace
    means publication may already have occurred; caller must reconcile.
    """
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w+b", dir=path.parent, delete=False) as handle:
            temporary = handle.name
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if temporary is not None:
            os.unlink(temporary)


from contextlib import contextmanager


@contextmanager
def exclusive_writer(path):
    """Cooperative nonblocking POSIX lock for one destination.

    The lock inode must remain in place; all writers must use this lock.
    Kernel releases the lock on process exit.
    """
    import fcntl
    path = Path(path)
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def read_cas_bytes(path, expected_digest, conflict="LOCAL_CAS_CONFLICT"):
    """Read and compare under the caller's exclusive writer lock.

    None means the destination must not exist. Returns exact prior bytes.
    """
    import hashlib
    import re
    if expected_digest is not None and (
            not isinstance(expected_digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected_digest)):
        raise ValueError(conflict)
    try:
        previous = Path(path).read_bytes()
    except FileNotFoundError:
        previous = None
    actual = hashlib.sha256(previous).hexdigest() if previous is not None else None
    if actual != expected_digest:
        raise ValueError(conflict)
    return previous
