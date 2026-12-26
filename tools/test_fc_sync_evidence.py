import unittest
from fc_blob_identity import git_blob_sha
from fc_sync_evidence import decide_verified_content


class EvidenceTests(unittest.TestCase):
    def decide(self, strategy, old=b"abc", new=b"abcd", previous=1,
               candidate=2, **overrides):
        policy = dict(schema_version=1, object_id="test.object",
                      strategy=strategy, authority="test.authority",
                      visibility="PRIVATE", freshness_seconds=60)
        args = dict(previous_blob=git_blob_sha(old) if isinstance(old, bytes) else None,
                    candidate_blob=git_blob_sha(new) if isinstance(new, bytes) else None,
                    authority_verified=True, freshness_verified=True)
        args.update(overrides)
        return decide_verified_content(policy, previous, candidate, old, new, **args)

    def test_strategy_matrix(self):
        for strategy, expected in (("AUTHORITATIVE", "ADVANCE"),
                                   ("MERGEABLE", "MERGE_REQUIRED"),
                                   ("APPEND_ONLY", "ADVANCE"),
                                   ("EXCLUSIVE", "HOLD")):
            with self.subTest(strategy=strategy):
                self.assertEqual(self.decide(strategy), expected)

    def test_tampered_content(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"):
            for field in ("previous_blob", "candidate_blob"):
                for bad in (None, "0"*40, git_blob_sha(b"altered")):
                    with self.subTest(strategy=strategy, field=field, bad=bad):
                        self.assertEqual(self.decide(strategy, **{field: bad}), "HOLD")

    def test_missing_bytes(self):
        for bad in (None, "abc", bytearray(b"abc")):
            self.assertEqual(self.decide("AUTHORITATIVE", old=bad), "HOLD")
            self.assertEqual(self.decide("AUTHORITATIVE", new=bad), "HOLD")

    def test_prefix(self):
        for new in (b"ab", b"xabc", b"abX", b""):
            self.assertEqual(self.decide("APPEND_ONLY", new=new), "CONFLICT")
        self.assertEqual(self.decide("APPEND_ONLY", old=b"", new=b"x"), "ADVANCE")
        self.assertEqual(self.decide("APPEND_ONLY", new=b"abc"), "ADVANCE")

    def test_generation(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"):
            self.assertEqual(self.decide(strategy, candidate=0), "ROLLBACK")
            self.assertEqual(self.decide(strategy, candidate=1), "CONFLICT")
            self.assertEqual(self.decide(strategy, candidate=1, new=b"abc"), "UNCHANGED")

    def test_attestations(self):
        for field in ("authority_verified", "freshness_verified"):
            for bad in (False, None, 1, "true"):
                self.assertEqual(self.decide("AUTHORITATIVE", **{field: bad}), "HOLD")

    def test_exclusive_identical_advance(self):
        self.assertEqual(self.decide("EXCLUSIVE", new=b"abc"), "HOLD")


class StreamTests(unittest.TestCase):
    def compare(self, old, new, strategy="APPEND_ONLY", fragment=65536,
                sizes=None, blobs=None, streams=None):
        import io
        from fc_sync_evidence import decide_verified_stream
        class Bounded(io.BytesIO):
            def read(self, n=-1):
                if not 0 <= n <= 65536:
                    raise AssertionError("unbounded read")
                return super().read(min(n, fragment))
        policy = dict(schema_version=1, object_id="test.object",
                      strategy=strategy, authority="test.authority",
                      visibility="PRIVATE", freshness_seconds=60)
        a, b = streams if streams is not None else (Bounded(old), Bounded(new))
        sizes = sizes if sizes is not None else (len(old), len(new))
        blobs = blobs if blobs is not None else (git_blob_sha(old), git_blob_sha(new))
        return decide_verified_stream(policy, 1, 2, a, b, *sizes, *blobs,
                                      authority_verified=True, freshness_verified=True)

    def test_equivalence(self):
        for n in (0, 1, 65535, 65536, 65537, 131073):
            old = b"a"*n
            for new in (old, old+b"x", old[:-1], b"x"+old):
                for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"):
                    with self.subTest(n=n, size=len(new), strategy=strategy):
                        self.assertEqual(self.compare(old, new, strategy),
                                         EvidenceTests().decide(strategy, old=old, new=new))

    def test_fragmented_reads(self):
        old = b"a"*65537
        for fragment in (1, 7, 4093, 65535):
            self.assertEqual(self.compare(old, old+b"x", fragment=fragment), "ADVANCE")
            self.assertEqual(self.compare(old, old[:-1]+b"x", fragment=fragment), "CONFLICT")

    def test_lengths(self):
        for sizes in ((2, 4), (4, 4), (3, 3), (3, 5), (-1, 4), (True, 4), (3, None)):
            self.assertEqual(self.compare(b"abc", b"abcd", sizes=sizes), "HOLD")

    def test_blob_mismatch(self):
        for blobs in ((None, git_blob_sha(b"abcd")),
                      (git_blob_sha(b"abc"), "0"*40)):
            self.assertEqual(self.compare(b"abc", b"abcd", blobs=blobs), "HOLD")

    def test_invalid_streams(self):
        import io
        class Broken:
            def read(self, n):
                raise OSError("read failure")
        class Invalid:
            def read(self, n):
                return "x"
        class Oversized:
            def read(self, n):
                return b"x"*(n+1)
        for bad in (Broken(), Invalid(), Oversized(), None):
            self.assertEqual(self.compare(b"abc", b"abcd", streams=(bad, io.BytesIO(b"abcd"))), "HOLD")
            self.assertEqual(self.compare(b"abc", b"abcd", streams=(io.BytesIO(b"abc"), bad)), "HOLD")
        shared = io.BytesIO(b"abc")
        self.assertEqual(self.compare(b"abc", b"abc", streams=(shared, shared)), "HOLD")


    def test_bounded_memory(self):
        import hashlib
        import tracemalloc
        from fc_sync_evidence import decide_verified_stream

        class Generated:
            def __init__(self, size):
                self.left = size

            def read(self, n):
                if not 0 <= n <= 65536:
                    raise AssertionError("unbounded read")
                n = min(n, self.left)
                self.left -= n
                return b"a"*n

        def blob(size):
            h = hashlib.sha1(b"blob " + str(size).encode("ascii") + b"\0")
            for offset in range(0, size, 65536):
                h.update(b"a"*min(65536, size-offset))
            return h.hexdigest()

        policy = dict(schema_version=1, object_id="test.object",
                      strategy="APPEND_ONLY", authority="test.authority",
                      visibility="PRIVATE", freshness_seconds=60)
        peaks = []
        for size in (262144, 16777216):
            old_blob, new_blob = blob(size), blob(size+1)
            tracemalloc.start()
            try:
                result = decide_verified_stream(
                    policy, 1, 2, Generated(size), Generated(size+1),
                    size, size+1, old_blob, new_blob,
                    authority_verified=True, freshness_verified=True)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertEqual(result, "ADVANCE")
            self.assertLess(peak, 1048576)
            peaks.append(peak)
        self.assertLessEqual(peaks[1], peaks[0]+262144)
        print("FCE_STREAM_PEAK_BYTES small=%d large=%d" % tuple(peaks))


if __name__ == "__main__":
    unittest.main()
