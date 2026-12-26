"""Regression tests for shared atomic publication."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fc_atomic_persistence import atomic_publish


class AtomicPublicationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.path = self.root / "object"
        self.path.write_bytes(b"old")

    def check_only_destination(self, expected):
        self.assertEqual(self.path.read_bytes(), expected)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_success_and_creation(self):
        atomic_publish(self.path, lambda f: f.write(b"new"))
        self.check_only_destination(b"new")
        self.path.unlink()
        atomic_publish(self.path, lambda f: f.write(b"created"))
        self.check_only_destination(b"created")

    def test_partial_write_failure(self):
        def write(handle):
            handle.write(b"partial")
            raise OSError("disk full")
        with self.assertRaises(OSError):
            atomic_publish(self.path, write)
        self.check_only_destination(b"old")

    def test_file_fsync_failure(self):
        with patch("fc_atomic_persistence.os.fsync", side_effect=OSError("sync failed")):
            with self.assertRaises(OSError):
                atomic_publish(self.path, lambda f: f.write(b"new"))
        self.check_only_destination(b"old")

    def test_replace_failure(self):
        with patch("fc_atomic_persistence.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                atomic_publish(self.path, lambda f: f.write(b"new"))
        self.check_only_destination(b"old")

    def test_directory_fsync_failure_after_publication(self):
        with patch("fc_atomic_persistence.os.fsync", side_effect=[None, OSError("directory sync failed")]):
            with self.assertRaises(OSError):
                atomic_publish(self.path, lambda f: f.write(b"new"))
        self.check_only_destination(b"new")

    def test_incremental_write(self):
        block = b"abc" * 16384
        def write(handle):
            for _ in range(1025):
                if handle.write(block) != len(block):
                    raise OSError("short write")
        atomic_publish(self.path, write)
        self.assertEqual(self.path.stat().st_size, len(block)*1025)
        with self.path.open("rb") as handle:
            for _ in range(1025):
                self.assertEqual(handle.read(len(block)), block)
            self.assertEqual(handle.read(1), b"")
        self.assertEqual(list(self.root.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
