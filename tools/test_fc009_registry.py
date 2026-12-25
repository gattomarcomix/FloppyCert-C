"""Offline FC009 canonical registry regressions."""
import unittest
from unittest.mock import patch
import fc009_hierarchical as fc

SHA = "a" * 40

def entry(branch="plan/001-a-linear", sha=SHA[:8]):
    return {"qualification": "QUALIFIED", "branch": branch, "qualified_sha": sha}

class RegistryTests(unittest.TestCase):
    def resolve(self, plans):
        with patch.object(fc, "api", return_value={"sha": SHA}):
            return fc.resolve_qualified_registry({"schema_version": 1, "plans": plans}, "token")

    def test_valid(self):
        self.assertEqual(self.resolve({"001.A": entry()}), {"plan/001-a-linear": SHA})

    def test_duplicate(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_DUPLICATE_CANONICAL_BRANCH"):
            self.resolve({"001.A": entry(), "001.B": entry()})

    def test_invalid_branch(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_CANONICAL_BRANCH"):
            self.resolve({"001.A": entry("main")})

    def test_sha_mismatch(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_CANONICAL_SHA"):
            self.resolve({"001.A": entry(sha="b" * 8)})

    def test_hold(self):
        self.assertEqual(self.resolve({"001.A": {"qualification": "HOLD"}}), {})

    def test_invalid_schema(self):
        with self.assertRaisesRegex(RuntimeError, "FC009_INVALID_CANONICAL_REGISTRY"):
            fc.resolve_qualified_registry({"schema_version": 2, "plans": {}}, "token")

if __name__ == "__main__":
    unittest.main()
