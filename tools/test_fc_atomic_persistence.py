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



class LocalCASTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "object"

    def test_cas_creation_conflict_and_stale_writer(self):
        import hashlib
        from fc_atomic_persistence import exclusive_writer, read_cas_bytes
        with exclusive_writer(self.path):
            self.assertIsNone(read_cas_bytes(self.path, None))
            atomic_publish(self.path, lambda f: f.write(b"old"))
        digest = hashlib.sha256(b"old").hexdigest()
        with exclusive_writer(self.path):
            self.assertEqual(read_cas_bytes(self.path, digest), b"old")
            atomic_publish(self.path, lambda f: f.write(b"new"))
        with exclusive_writer(self.path):
            for stale in (None, digest, "invalid"):
                with self.assertRaisesRegex(ValueError, "LOCAL_CAS_CONFLICT"):
                    read_cas_bytes(self.path, stale)
        self.assertEqual(self.path.read_bytes(), b"new")

    def test_contention_and_exception_release(self):
        from fc_atomic_persistence import exclusive_writer
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            with exclusive_writer(self.path):
                with self.assertRaises(BlockingIOError):
                    with exclusive_writer(self.path):
                        self.fail("second writer acquired lock")
                raise RuntimeError("interrupted")
        with exclusive_writer(self.path):
            pass

    def test_process_exit_releases_lock(self):
        import subprocess
        import sys
        from fc_atomic_persistence import exclusive_writer
        code = ("import os, sys; from fc_atomic_persistence import exclusive_writer; "
                "lock = exclusive_writer(sys.argv[1]); lock.__enter__(); os._exit(17)")
        child = subprocess.run([sys.executable, "-c", code, str(self.path)],
                               cwd=Path(__file__).resolve().parent, timeout=10)
        self.assertEqual(child.returncode, 17)
        with exclusive_writer(self.path):
            pass

    def test_symlink_lock_rejected(self):
        from fc_atomic_persistence import exclusive_writer
        target = self.path.with_name("target")
        target.write_bytes(b"untouched")
        self.path.with_name("object.lock").symlink_to(target)
        with self.assertRaises(OSError):
            with exclusive_writer(self.path):
                self.fail("symlink lock accepted")
        self.assertEqual(target.read_bytes(), b"untouched")



class StreamingCASTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "object"

    def test_large_file_bounded_reads(self):
        import hashlib
        from fc_atomic_persistence import exclusive_writer, open_cas_stream
        block = b"abc" * 16384
        digest = hashlib.sha256()
        with self.path.open("wb") as handle:
            for _ in range(1025):
                handle.write(block)
                digest.update(block)
        with exclusive_writer(self.path):
            with patch.object(Path, "read_bytes", side_effect=AssertionError("unbounded read")):
                with open_cas_stream(self.path, digest.hexdigest(), block_size=4096) as handle:
                    self.assertEqual(handle.tell(), 0)
                    for _ in range(1025):
                        self.assertEqual(handle.read(len(block)), block)
                    self.assertEqual(handle.read(1), b"")
                self.assertTrue(handle.closed)

    def test_missing_empty_and_conflicts(self):
        import hashlib
        from fc_atomic_persistence import exclusive_writer, open_cas_stream
        with exclusive_writer(self.path):
            with open_cas_stream(self.path, None) as handle:
                self.assertIsNone(handle)
            with self.assertRaisesRegex(ValueError, "LOCAL_CAS_CONFLICT"):
                with open_cas_stream(self.path, "a"*64):
                    self.fail("missing file accepted")
            self.path.write_bytes(b"")
            with open_cas_stream(self.path, hashlib.sha256(b"").hexdigest()) as handle:
                self.assertEqual(handle.read(1), b"")
            for digest in (None, "invalid", "a"*64):
                with self.assertRaisesRegex(ValueError, "LOCAL_CAS_CONFLICT"):
                    with open_cas_stream(self.path, digest):
                        self.fail("conflict accepted")
            for size in (0, -1, True):
                with self.assertRaisesRegex(ValueError, "LOCAL_CAS_INVALID_BLOCK_SIZE"):
                    with open_cas_stream(self.path, None, block_size=size):
                        self.fail("invalid block size accepted")

    def test_interrupted_read_closes_handle(self):
        from unittest.mock import MagicMock
        from fc_atomic_persistence import exclusive_writer, open_cas_stream
        handle = MagicMock()
        handle.__enter__.return_value = handle
        handle.read.side_effect = [b"abc", OSError("read interrupted")]
        with exclusive_writer(self.path):
            with patch.object(Path, "open", return_value=handle):
                with self.assertRaisesRegex(OSError, "read interrupted"):
                    with open_cas_stream(self.path, "a"*64, block_size=3):
                        self.fail("unverified stream exposed")
        handle.__exit__.assert_called_once()
        self.assertEqual([c.args for c in handle.read.call_args_list], [(3,), (3,)])

    def test_consumer_exception_closes_handle(self):
        import hashlib
        from fc_atomic_persistence import exclusive_writer, open_cas_stream
        self.path.write_bytes(b"old")
        with exclusive_writer(self.path):
            with self.assertRaisesRegex(RuntimeError, "consumer failed"):
                with open_cas_stream(self.path, hashlib.sha256(b"old").hexdigest()) as handle:
                    raise RuntimeError("consumer failed")
            self.assertTrue(handle.closed)


if __name__ == "__main__":
    unittest.main()
