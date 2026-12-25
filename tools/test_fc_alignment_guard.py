"""Offline alignment guard regressions."""
import unittest
import fc_alignment_guard as guard


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        self.policy = {"schema_version": 1, "branch": "main",
                       "repositories": list(guard.REPOS),
                       "common": ["tools/shared.py"],
                       "observed_variants": {"tools/variant.py":
                           {r: r for r in guard.REPOS}}}
        self.files = {r: {"tools/shared.py": "same",
                          "tools/variant.py": r,
                          "config/alignment_guard.json": "policy",
                          "tools/fc_alignment_guard.py": "guard"}
                      for r in guard.REPOS}

    def test_match(self):
        self.assertEqual(guard.audit(self.policy, self.files), [])

    def test_missing_common(self):
        del self.files[guard.REPOS[1]]["tools/shared.py"]
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "COMMON_DRIFT")

    def test_variant_drift(self):
        self.files[guard.REPOS[2]]["tools/variant.py"] = "changed"
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "VARIANT_DRIFT")

    def test_unclassified(self):
        for files in self.files.values():
            files["tools/new.py"] = "new"
        self.assertEqual(guard.audit(self.policy, self.files)[0]["kind"], "UNCLASSIFIED_SHARED")


if __name__ == "__main__":
    unittest.main()
