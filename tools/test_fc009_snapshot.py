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

if __name__ == "__main__":
    unittest.main()
