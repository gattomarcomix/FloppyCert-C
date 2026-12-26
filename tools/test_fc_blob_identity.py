"""Regression tests for shared Git blob identity."""
import hashlib
import unittest
from fc_blob_identity import git_blob_sha


class BlobIdentityTests(unittest.TestCase):
    def test_known_empty(self):
        self.assertEqual(git_blob_sha(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")

    def test_known_hello(self):
        self.assertEqual(git_blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")

    def test_binary_and_large(self):
        for raw in (b"\x00\xff\r\n", bytes(range(256)) * 8192):
            expected = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
            self.assertEqual(git_blob_sha(raw), expected)

    def test_reject_non_bytes(self):
        for raw in ("hello", bytearray(b"hello"), None):
            with self.assertRaises(TypeError):
                git_blob_sha(raw)


if __name__ == "__main__":
    unittest.main()
