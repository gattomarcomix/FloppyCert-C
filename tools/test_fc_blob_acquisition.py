"""Regression tests for verified Git blob acquisition."""
import base64
import unittest
from fc_blob_acquisition import decode_verified_blob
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


if __name__ == "__main__":
    unittest.main()
