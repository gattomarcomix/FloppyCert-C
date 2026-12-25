"""Offline tests for FC009 snapshot integrity and trust boundaries."""
import hashlib
import json
import unittest
from fc009_snapshot import verify_authority_bytes, AUTHORITY

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.raw = b'{"schema_version":1,"generation":3,"plans":{}}\n'
        self.blob = hashlib.sha1(b"blob " + str(len(self.raw)).encode() + b"\0" + self.raw).hexdigest()
        self.commit = "a" * 40
        self.snapshot = dict(schema_version=1, authority_repository=AUTHORITY,
                             authority_commit=self.commit, authority_blob=self.blob,
                             registry=json.loads(self.raw))

    def verify(self, minimum=3, raw=None):
        return verify_authority_bytes(self.snapshot, self.raw if raw is None else raw,
                                      self.commit, self.blob, minimum)

    def test_valid(self):
        self.assertEqual(self.verify()["generation"], 3)

    def test_stale(self):
        with self.assertRaises(ValueError):
            self.verify(4)

    def test_false_authority(self):
        self.snapshot["authority_repository"] = AUTHORITY + "-A"
        with self.assertRaises(ValueError):
            self.verify()

    def test_untrusted_commit(self):
        self.snapshot["authority_commit"] = "b" * 40
        with self.assertRaises(ValueError):
            self.verify()

    def test_tampered_registry(self):
        self.snapshot["registry"]["generation"] = 4
        with self.assertRaises(ValueError):
            self.verify()

    def test_tampered_bytes(self):
        with self.assertRaises(ValueError):
            self.verify(raw=self.raw + b" ")

class PersistenceTests(unittest.TestCase):
    def test_atomic_bundle(self):
        import tempfile
        from pathlib import Path
        from fc009_snapshot import persist_verified_bundle
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            def write(generation, expected, trust=None):
                registry = {"schema_version": 1, "generation": generation, "plans": {}}
                raw = json.dumps(registry).encode()
                blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
                commit = "a" * 40
                snapshot = dict(schema_version=1, authority_repository=AUTHORITY,
                                authority_commit=commit, authority_blob=blob, registry=registry)
                return persist_verified_bundle(path, snapshot, raw, commit, blob, 0, expected, previous_trust=trust)
            self.assertEqual(write(3, None), "ADVANCE")
            original = path.read_bytes()
            digest = hashlib.sha256(original).hexdigest()
            previous = json.loads(original)["snapshot"]
            trust = ("a" * 40, previous["authority_blob"], 3)
            with self.assertRaisesRegex(ValueError, "FC009_PREVIOUS_TRUST_REQUIRED"):
                write(4, digest)
            with self.assertRaisesRegex(ValueError, "FC009_UNTRUSTED_SNAPSHOT"):
                write(4, digest, ("b" * 40, trust[1], 3))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(write(3, digest, trust), "UNCHANGED")
            with self.assertRaises(ValueError):
                write(2, digest, trust)
            with self.assertRaises(ValueError):
                write(4, None)
            self.assertEqual(path.read_bytes(), original)
            lock = path.with_name(path.name + ".lock")
            import fcntl
            import subprocess
            import sys
            child = subprocess.Popen(
                [sys.executable, "-c",
                 "import fcntl,sys; f=open(sys.argv[1],'a'); "
                 "fcntl.flock(f,fcntl.LOCK_EX); print('LOCKED',flush=True); "
                 "sys.stdin.read()", str(lock)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(), "LOCKED")
                with self.assertRaises(BlockingIOError):
                    write(4, digest, trust)
                self.assertEqual(path.read_bytes(), original)
            finally:
                child.kill()
                child.communicate(timeout=10)
            self.assertEqual(write(4, digest, trust), "ADVANCE")
            self.assertTrue(lock.exists())
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_equal_generation_conflict(self):
        from fc009_snapshot import reconcile_verified_registry
        current = {"schema_version": 1, "generation": 3, "plans": {}}
        incoming = dict(current, plans={"001.A": {"qualification": "HOLD"}})
        with self.assertRaises(ValueError):
            reconcile_verified_registry(current, incoming)


if __name__ == "__main__":
    unittest.main()
