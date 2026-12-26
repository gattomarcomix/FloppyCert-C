"""Offline regression for staged source policy."""
import unittest
from fc011_source_policy import resolve_source_policy

class SourcePolicyTests(unittest.TestCase):
    def test_default_and_explicit_head(self):
        for service in ("CERT", "DEV_TEST"):
            self.assertEqual(resolve_source_policy({"service": service}), "branch_head")
            self.assertEqual(resolve_source_policy({"service": service, "source_policy": "branch_head"}), "branch_head")

    def test_historical_requires_independent_authorization(self):
        row = {"service": "DEV_TEST", "source_policy": "historical_commit", "authorized_historical": True}
        for authorization in (False, None, 1, "true"):
            with self.subTest(authorization=authorization), self.assertRaises(ValueError):
                resolve_source_policy(row, authorization)
        self.assertEqual(resolve_source_policy(row, True), "historical_commit")

    def test_cert_cannot_use_historical(self):
        with self.assertRaises(ValueError):
            resolve_source_policy({"service": "CERT", "source_policy": "historical_commit"}, True)

    def test_unknown_policy_and_service(self):
        for row in ({"service": "DEV_TEST", "source_policy": None},
                    {"service": "DEV_TEST", "source_policy": "any"},
                    {"service": "OTHER"}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                resolve_source_policy(row, True)

    def test_node_identity_does_not_change_policy(self):
        for suffix in ("", "-A", "-B", "-C"):
            row = {"service": "DEV_TEST", "source_policy": "historical_commit",
                   "worker": "gattomarcomix/FloppyCert" + suffix}
            self.assertEqual(resolve_source_policy(row, True), "historical_commit")


class HistoricalManifestTests(unittest.TestCase):
    def test_exact_binding(self):
        from fc011_source_policy import verify_historical_manifest
        row = dict(id="r1", repository="gattomarcomix/FloppyC", branch="line/test",
                   sha="a"*40, service="DEV_TEST", test="smoke", source_policy="historical_commit")
        request = dict(row, requester="LINE 0")
        manifest = dict(requester="LINE 0", requests=[row])
        self.assertTrue(verify_historical_manifest(request, manifest))
        for key in ("id", "repository", "branch", "sha", "service", "test", "source_policy", "requester"):
            with self.subTest(key=key):
                self.assertFalse(verify_historical_manifest(dict(request, **{key: "wrong"}), manifest))
        self.assertFalse(verify_historical_manifest(request, dict(manifest, requests=[row, row])))
        self.assertFalse(verify_historical_manifest(request, dict(manifest, requests=[dict(row, request_id="other")])))
        self.assertFalse(verify_historical_manifest(request, None))
