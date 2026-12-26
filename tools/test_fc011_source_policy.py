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
