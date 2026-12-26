import unittest
from fc011_attestation import validate_attestation

class AttestationTests(unittest.TestCase):
    def test_exact_scope(self):
        request = dict(id="r1", requester="LINE 2", repository="gattomarcomix/FloppyC",
                       branch="line/test", sha="a"*40, service="DEV_TEST",
                       test="smoke", source_policy="historical_commit")
        path, rev = "inbox/LINE-0/request.json", "b"*40
        scope = dict(request, manifest_path=path, manifest_revision=rev)
        scope["request_id"] = scope.pop("id")
        approval = dict(schema_version=1, authority="LINE 0", decision="APPROVED", scope=scope)
        self.assertTrue(validate_attestation(request, path, rev, approval))
        for key in scope:
            with self.subTest(key=key):
                self.assertFalse(validate_attestation(request, path, rev, dict(approval, scope=dict(scope, **{key:"wrong"}))))
        for bad in (None, {}, dict(approval, authority="LINE 2"), dict(approval, decision="DENIED"), dict(approval, schema_version=True)):
            self.assertFalse(validate_attestation(request, path, rev, bad))
        self.assertFalse(validate_attestation(dict(request, service="CERT"), path, rev, approval))
        self.assertFalse(validate_attestation(request, path, "main", approval))
