"""Regression tests for shared Git blob identity."""
import hashlib
import unittest
from fc_blob_identity import git_blob_sha, git_blob_sha_chunks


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



class IncrementalIdentityTests(unittest.TestCase):
    def test_partition_equivalence(self):
        raw = bytes(range(256)) * 17
        for width in (1, 3, 64, 257, 4096, len(raw)):
            with self.subTest(width=width):
                chunks = (raw[i:i+width] for i in range(0, len(raw), width))
                self.assertEqual(git_blob_sha_chunks(chunks, len(raw)), git_blob_sha(raw))
        self.assertEqual(git_blob_sha_chunks(iter(()), 0), git_blob_sha(b""))
        self.assertEqual(git_blob_sha_chunks(iter((b"", b"hello", b"", b"\n")), 6),
                         "ce013625030ba8dba906f756967f9e9ca394464a")

    def test_large_generated_stream(self):
        block = bytes(range(256)) * 256
        count = 1025
        size = len(block) * count
        oracle = hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0")
        for _ in range(count):
            oracle.update(block)
        self.assertEqual(git_blob_sha_chunks((block for _ in range(count)), size),
                         oracle.hexdigest())

    def test_exact_length_and_types(self):
        for chunks, size in (((b"a",), 2), ((b"ab",), 1), ((b"a", b"b"), 1),
                             ((b"a",), 0)):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "BLOB_SIZE_MISMATCH"):
                git_blob_sha_chunks(iter(chunks), size)
        for size in (-1, True, 1.0, None):
            with self.assertRaisesRegex(ValueError, "BLOB_INVALID_SIZE"):
                git_blob_sha_chunks(iter(()), size)
        for chunk in ("a", bytearray(b"a"), None):
            with self.assertRaises(TypeError):
                git_blob_sha_chunks(iter((chunk,)), 1)


if __name__ == "__main__":
    unittest.main()
