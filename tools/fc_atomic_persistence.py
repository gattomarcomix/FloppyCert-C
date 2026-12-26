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
