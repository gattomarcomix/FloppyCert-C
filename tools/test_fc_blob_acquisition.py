"""Regression tests for verified Git blob acquisition."""
import base64
import unittest
from fc_blob_acquisition import decode_verified_blob, decode_base64_chunks, acquire_verified_stream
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



class VerifiedStreamTests(unittest.TestCase):
    def test_verified_file(self):
        raw = b"hello\n"
        with acquire_verified_stream(iter(("aG", "Vsb", "G8K")), git_blob_sha(raw), len(raw)) as staged:
            self.assertEqual(staged.tell(), 0)
            self.assertEqual(staged.read(), raw)
        self.assertTrue(staged.closed)

    def test_large_pipeline(self):
        from fc_blob_identity import git_blob_sha_chunks
        raw = b"abc" * 16384
        encoded = "YWJj" * 16384
        count = 1025
        size = len(raw) * count
        expected = git_blob_sha_chunks((raw for _ in range(count)), size)
        with acquire_verified_stream((encoded for _ in range(count)), expected, size) as staged:
            self.assertEqual(git_blob_sha_chunks(iter(lambda: staged.read(65536), b""), size), expected)

    def test_cleanup_on_invalid_stream(self):
        import tempfile
        from unittest.mock import patch
        raw = b"hello\n"
        expected = git_blob_sha(raw)
        def interrupted():
            yield "aGVs"
            raise OSError("transport interrupted")
        for chunks, size, error in [
            (iter(("aGVsbG8L",)), 6, ValueError),
            (iter(("aGVs",)), 6, ValueError),
            (iter(("aGVsbG8K",)), 5, ValueError),
            (iter(("aGVs", "!!!!")), 6, ValueError),
            (interrupted(), 6, OSError),
        ]:
            with self.subTest(size=size, error=error):
                staged = tempfile.TemporaryFile(mode="w+b")
                try:
                    with patch("tempfile.TemporaryFile", return_value=staged):
                        with self.assertRaises(error):
                            acquire_verified_stream(chunks, expected, size)
                    self.assertTrue(staged.closed)
                finally:
                    staged.close()

    def test_cleanup_on_write_failure(self):
        from unittest.mock import Mock, patch
        for outcome in (0, OSError("disk full")):
            staged = Mock()
            if isinstance(outcome, Exception):
                staged.write.side_effect = outcome
            else:
                staged.write.return_value = outcome
            with patch("tempfile.TemporaryFile", return_value=staged):
                with self.assertRaises(OSError):
                    acquire_verified_stream(iter(("YQ==",)), git_blob_sha(b"a"), 1)
            staged.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
