"""FC003 artifact inspector: offline authenticated-response fixtures."""
import io
import json
import unittest
import zipfile

from fc003_artifact_inspector import inspect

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
                       "repository": {"full_name": "gattomarcomix/FloppyCert-C"}}).encode()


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


if __name__ == "__main__":
    unittest.main()
