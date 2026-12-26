"""Regression tests for verified Git blob acquisition."""
import base64
import unittest
from fc_blob_acquisition import decode_verified_blob, decode_base64_chunks
from fc_blob_identity import git_blob_sha


class BlobAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.raw = b"hello\n"
        self.sha = git_blob_sha(self.raw)
        self.item = dict(sha=self.sha, encoding="base64",
                         content=base64.b64encode(self.raw).decode("ascii"),
                         size=len(self.raw))

    def test_valid(self):
        self.assertEqual(decode_verified_blob(self.item, self.sha), self.raw)
        self.assertEqual(decode_verified_blob(dict(self.item, content="aGVs\nbG8K"), self.sha), self.raw)

    def test_corruption(self):
        with self.assertRaisesRegex(ValueError, "BLOB_IDENTITY_MISMATCH"):
            decode_verified_blob(dict(self.item, content="aGVsbG8L"), self.sha)

    def test_truncation(self):
        with self.assertRaisesRegex(ValueError, "BLOB_SIZE_MISMATCH"):
            decode_verified_blob(dict(self.item, content="aGVs"), self.sha)

    def test_metadata(self):
        for changes in (dict(sha="0"*40), dict(encoding="utf8"), dict(size=True), dict(size=6.0), dict(content=None)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                decode_verified_blob(dict(self.item, **changes), self.sha)

    def test_invalid_input(self):
        for item, sha in ((None, self.sha), (self.item, "main"), (dict(self.item, content="!!!!"), self.sha)):
            with self.assertRaises(ValueError):
                decode_verified_blob(item, sha)



class IncrementalBase64Tests(unittest.TestCase):
    def test_all_partitions(self):
        for raw in (b"", b"a", b"ab", b"abc", b"abcd", b"abcde", b"\x00\xff\x80"):
            encoded = base64.b64encode(raw).decode("ascii")
            for mask in range(1 << max(0, len(encoded)-1)):
                cuts = [0] + [i for i in range(1, len(encoded)) if mask & (1 << (i-1))] + [len(encoded)]
                chunks = (encoded[a:b] for a,b in zip(cuts, cuts[1:]))
                self.assertEqual(b"".join(decode_base64_chunks(chunks)), raw)

    def test_whitespace_and_large_stream(self):
        self.assertEqual(b"".join(decode_base64_chunks([" Y", "\nQ", "=", "= ", "\t"])), b"a")
        block = "YWJj" * 16384
        count = 1025
        digest = __import__("hashlib").sha256()
        oracle = __import__("hashlib").sha256()
        size = 0
        for raw in decode_base64_chunks(block for _ in range(count)):
            digest.update(raw)
            size += len(raw)
        for _ in range(count):
            oracle.update(b"abc" * 16384)
        self.assertEqual(size, count * 49152)
        self.assertEqual(digest.digest(), oracle.digest())

    def test_invalid_streams(self):
        for chunks in (["Y"], ["YQ"], ["YQ="], ["YQ==", "YQ=="],
                       ["YQ==YQ=="], ["YQ==Y"], ["!!!!"], ["Y=Q="],
                       ["YWJj", "!!!!"], ["YWJj", None], ["éAAA"]):
            with self.subTest(chunks=chunks), self.assertRaises(ValueError):
                list(decode_base64_chunks(iter(chunks)))


if __name__ == "__main__":
    unittest.main()
