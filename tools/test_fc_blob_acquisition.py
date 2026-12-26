"""Regression tests for verified Git blob acquisition."""
import base64
import unittest
from fc_blob_acquisition import decode_verified_blob, decode_base64_chunks, acquire_verified_stream, acquire_raw_response, acquire_github_blob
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



class RawResponseTests(unittest.TestCase):
    def response(self, raw=b"hello\n", status=200, headers=None):
        import io
        from unittest.mock import Mock
        stream = io.BytesIO(raw)
        response = Mock()
        response.status = status
        response.headers = headers if headers is not None else {"Content-Type": "application/octet-stream"}
        response.read.side_effect = stream.read
        return response

    def test_bounded_reads(self):
        raw = bytes(range(256)) * 1025
        response = self.response(raw)
        with acquire_raw_response(response, git_blob_sha(raw), len(raw), 257) as staged:
            self.assertEqual(staged.read(), raw)
        self.assertGreater(response.read.call_count, 1)
        self.assertTrue(all(call.args == (257,) for call in response.read.call_args_list))
        response.close.assert_not_called()

    def test_reject_headers_before_read(self):
        for status, headers in [(206, {"Content-Type": "application/octet-stream"}),
                                (200, {"Content-Type": "application/json"}),
                                (200, {"Content-Type": "application/octet-stream", "Content-Encoding": "gzip"})]:
            response = self.response(status=status, headers=headers)
            with self.assertRaises(ValueError):
                acquire_raw_response(response, git_blob_sha(b""), 0)
            response.read.assert_not_called()

    def test_invalid_body(self):
        for raw, size in [(b"hell", 6), (b"hello!", 6), (b"hello\n!", 6)]:
            with self.assertRaises(ValueError):
                acquire_raw_response(self.response(raw), git_blob_sha(b"hello\n"), size, 2)
        response = self.response()
        response.read.side_effect = None
        response.read.return_value = b"oversized"
        with self.assertRaisesRegex(ValueError, "BLOB_INVALID_HTTP_BLOCK"):
            acquire_raw_response(response, git_blob_sha(b"hello\n"), 6, 2)
        for size in (0, -1, True, 1.5):
            response = self.response()
            with self.assertRaisesRegex(ValueError, "BLOB_INVALID_BLOCK_SIZE"):
                acquire_raw_response(response, git_blob_sha(b""), 0, size)
            response.read.assert_not_called()



class GitHubTransportTests(unittest.TestCase):
    def test_exact_request_and_response_ownership(self):
        from unittest.mock import MagicMock, patch
        raw = b"hello\n"
        sha = git_blob_sha(raw)
        response = RawResponseTests().response(raw)
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch("urllib.request.build_opener", return_value=opener) as build:
            with acquire_github_blob("owner/repo", sha, len(raw), "test-token", 2) as staged:
                self.assertEqual(staged.read(), raw)
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, f"https://api.github.com/repos/owner/repo/git/blobs/{sha}")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            self.assertEqual(request.get_header("Accept"), "application/vnd.github.raw+json")
            self.assertEqual(opener.open.call_args.kwargs, {"timeout": 30})
            handler = build.call_args.args[0]
            self.assertIsNone(handler.redirect_request(request, None, 302, "", {}, "https://example.invalid"))
            opener.open.return_value.__exit__.assert_called_once()

    def test_invalid_parameters_before_network(self):
        from unittest.mock import patch
        valid = ("owner/repo", git_blob_sha(b""), 0, "test-token", 65536)
        for index, value in [(0, "../repo"), (0, "owner/repo?x"), (1, "main"),
                             (2, True), (2, -1), (3, ""), (3, "bad\ntoken"), (4, 0)]:
            args = list(valid)
            args[index] = value
            with self.subTest(index=index, value=value):
                with patch("urllib.request.build_opener") as build:
                    with self.assertRaises(ValueError):
                        acquire_github_blob(*args)
                    build.assert_not_called()

    def test_http_failure_and_corruption_cleanup(self):
        import io
        import urllib.error
        from unittest.mock import MagicMock, patch
        sha = git_blob_sha(b"hello\n")
        for status in (302, 401, 403, 404, 429, 500):
            body = io.BytesIO(b"error")
            opener = MagicMock()
            opener.open.side_effect = urllib.error.HTTPError("https://api.github.com/", status, "error", {}, body)
            with patch("urllib.request.build_opener", return_value=opener):
                with self.assertRaisesRegex(ValueError, "BLOB_HTTP_STATUS"):
                    acquire_github_blob("owner/repo", sha, 6, "test-token")
            self.assertTrue(body.closed)
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = RawResponseTests().response(b"hello!")
        with patch("urllib.request.build_opener", return_value=opener):
            with self.assertRaisesRegex(ValueError, "BLOB_IDENTITY_MISMATCH"):
                acquire_github_blob("owner/repo", sha, 6, "test-token")
        opener.open.return_value.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
