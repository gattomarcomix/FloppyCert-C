"""FC003 artifact inspector: offline authenticated-response fixtures."""
import io
import json
import unittest
import zipfile

from fc003_artifact_inspector import inspect as inspect_node

REPO = "gattomarcomix/FloppyCert"

def inspect(*args, **kwargs):
    return inspect_node(*args, repository=REPO, **kwargs)

SHA = "a" * 40
RID = 123


def payload(log):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("r3-build.log", log)
    return out.getvalue()


def mock_get(url, token):
    if url.endswith("/artifacts?per_page=100"):
        return json.dumps({"total_count": 1, "artifacts": [
            {"name": "floppyc-r3-build-log", "id": 8, "size_in_bytes": 1000, "expired": False}
        ]}).encode()
    if url.endswith("/zip"):
        return payload("src/file.c:12:8: error: undeclared identifier")
    return json.dumps({"id": RID, "status": "completed", "conclusion": "failure",
                       "display_title": "R3 SHA " + SHA, "head_branch": "main",
                       "path": ".github/workflows/floppyc-private-pilot.yml",
                       "event": "workflow_dispatch",
                       "repository": {"full_name": REPO}}).encode()


class Tests(unittest.TestCase):
    def test_verified_failure(self):
        r = inspect(RID, SHA, "fake", get=mock_get)
        self.assertEqual(r["category"], "COMPILER_ERROR")
        self.assertIsNone(r["owner"])
        self.assertEqual(r["functional_certification"], "NOT_ESTABLISHED")

    def test_identity_hold(self):
        def altered(url, token):
            if url.endswith("/runs/123"):
                return json.dumps({"id": RID, "status": "completed", "conclusion": "success",
                                   "display_title": "R3 SHA " + SHA, "head_branch": "main"}).encode()
            return mock_get(url, token)
        self.assertEqual(inspect(RID, SHA, "fake", get=altered)["status"], "HOLD_RUN_IDENTITY")

    def test_missing_artifact(self):
        def altered(url, token):
            if url.endswith("/artifacts?per_page=100"):
                return b'{"total_count":0,"artifacts":[]}'
            return mock_get(url, token)
        self.assertEqual(inspect(RID, SHA, "fake", get=altered)["status"], "HOLD_ARTIFACT_IDENTITY")

    def test_malformed_size(self):
        def altered(url, token):
            if url.endswith("/artifacts?per_page=100"):
                return json.dumps({"total_count": 1, "artifacts": [
                    {"name": "floppyc-r3-build-log", "id": 8,
                     "size_in_bytes": "1000", "expired": False}]}).encode()
            return mock_get(url, token)
        self.assertEqual(inspect(RID, SHA, "fake", get=altered)["status"], "HOLD_ARTIFACT_SIZE")

    def test_wrong_workflow(self):
        def altered(url, token):
            if url.endswith("/runs/123"):
                run = json.loads(mock_get(url, token))
                run["path"] = ".github/workflows/other.yml"
                return json.dumps(run).encode()
            return mock_get(url, token)
        self.assertEqual(inspect(RID, SHA, "fake", get=altered)["status"], "HOLD_RUN_IDENTITY")

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            inspect(RID, "bad", "fake", get=mock_get)
        with self.assertRaises(ValueError):
            inspect(RID, SHA, "", get=mock_get)



    def test_large_artifact_stream(self):
        import hashlib
        raw = payload("ordinary build output\n"*200000 + "src/file.c:12:8: error: late diagnostic\n")
        self.assertGreater(len(raw), 3000000)
        class Bounded(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= 256*1024:
                    raise AssertionError("unbounded download")
                return super().read(size)
        def metadata(url, token):
            if url.endswith("/artifacts?per_page=100"):
                return json.dumps({"total_count":1,"artifacts":[
                    {"name":"floppyc-r3-build-log","id":8,"size_in_bytes":len(raw),
                     "expired":False,"digest":"sha256:"+hashlib.sha256(raw).hexdigest()}]}).encode()
            if url.endswith("/zip"):
                raise AssertionError("legacy byte download")
            return mock_get(url, token)
        result = inspect(RID, SHA, "fake", get=metadata,
                         download=lambda url,token:Bounded(raw))
        self.assertEqual(result["category"],"COMPILER_ERROR")
        result = inspect(RID, SHA, "fake", get=metadata,
                         download=lambda url,token:Bounded(raw[:-1]))
        self.assertEqual(result["status"],"HOLD_ARTIFACT_CONTENT")

    def test_paginated_artifact_identity(self):
        target = {"name": "floppyc-r3-build-log", "id": 1001,
                  "size_in_bytes": 1000, "expired": False}
        first = [{"name": "other", "id": i, "expired": False}
                 for i in range(1, 101)]
        def reader(duplicate=False):
            def get(url, token):
                if url.endswith("/artifacts?per_page=100"):
                    items = list(first)
                    if duplicate:
                        items[0] = dict(target, id=1)
                    return json.dumps({"total_count": 101, "artifacts": items}).encode()
                if url.endswith("/artifacts?per_page=100&page=2"):
                    return json.dumps({"total_count": 101, "artifacts": [target]}).encode()
                return mock_get(url, token)
            return get
        self.assertEqual(inspect(RID, SHA, "fake", get=reader())["category"],
                         "COMPILER_ERROR")
        self.assertEqual(inspect(RID, SHA, "fake", get=reader(True))["status"],
                         "HOLD_ARTIFACT_IDENTITY")


if __name__ == "__main__":
    unittest.main()
