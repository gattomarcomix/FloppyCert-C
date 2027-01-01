import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fc011_private_build import execute, git, git_blob_sha
from fc011_production_admission import request_digest


class PrivateBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git(self.root, "init", "-q")
        (self.root / "sample.c").write_bytes(b"int x;\n")
        git(self.root, "add", "sample.c")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        sha = self.sha = git(self.root, "rev-parse", "HEAD").strip().decode()
        raw = b"--- a/sample.c\n+++ b/sample.c\n@@ -1 +1 @@\n-int x;\n+int y;\n"
        self.scope = dict(request_id="demo", actor="LINE-1", repository="gattomarcomix/FloppyC",
                          branch="line/1-core", expected_head=sha)
        self.m = dict(**self.scope, publication_authorized=False, patch_version=2, path="sample.c",
                      patch_size=len(raw), patch_sha256=hashlib.sha256(raw).hexdigest(),
                      patch_base64=base64.b64encode(raw).decode(), preimage=git_blob_sha(b"int x;\n"),
                      expected_postimage=git_blob_sha(b"int y;\n"))
        self.row = dict(id="demo", requester="LINE-1", repository=self.scope["repository"],
                        branch="line/1-core", sha=sha, service="DEV_TEST", state="PENDING",
                        dispatched_at="2027-01-01T00:00:00Z", test="patch_exec_private_build", patch_exec=self.m)
        self.registry = json.loads(Path("registry/authorized_branches.json").read_text())
        self.live = sha
        self.revoked = False

    def invoke(self):
        def lookup(rid):
            return dict(revoked=self.revoked, scope=dict(self.scope, request_digest=request_digest(self.row)))
        return execute(self.root, dict(requests=[self.row]), "demo", self.sha,
                       self.registry, lookup, lambda *args: self.live)

    def test_temporary(self):
        def inspect(root):
            self.candidate = root
            self.assertFalse((root / ".git").exists())
            self.assertEqual((root / "sample.c").read_bytes(), b"int y;\n")
            return True
        with patch("fc011_private_build.build", inspect):
            self.assertEqual(self.invoke(), "PASS")
        self.assertFalse(self.candidate.exists())
        self.assertEqual((self.root / "sample.c").read_bytes(), b"int x;\n")

    def test_refusals(self):
        with patch("fc011_private_build.build") as runner:
            for obj, key, bad in [(self.m, "publication_authorized", True), (self.row, "service", "CERT"),
                                  (self.m, "path", "../sample.c"), (self.m, "expected_postimage", "0"*40),
                                  (self.m, "patch_sha256", "0"*64), (self.m, "request_id", "other")]:
                with self.subTest(key=key), patch.dict(obj, {key: bad}), self.assertRaises(ValueError):
                    self.invoke()
            self.live = "1"*40
            with self.assertRaises(ValueError):
                self.invoke()
            self.live, self.revoked = self.sha, True
            with self.assertRaises(ValueError):
                self.invoke()
            runner.assert_not_called()

    @unittest.skipUnless(__import__("os").getenv("FC011_CONTAINER_TEST") == "1", "requires Docker")
    def test_container(self):
        (self.root / "Makefile").write_text("all:\n\tgcc -c sample.c && nm sample.o | grep ' B y$$'\n")
        git(self.root, "add", "Makefile")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "make")
        self.live = self.sha = self.row["sha"] = self.scope["expected_head"] = self.m["expected_head"] = git(
            self.root, "rev-parse", "HEAD").strip().decode()
        self.assertEqual(self.invoke(), "PASS")
