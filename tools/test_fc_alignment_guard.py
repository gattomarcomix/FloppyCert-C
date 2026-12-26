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


class ReconciliationTests(unittest.TestCase):
    def test_authorized_minority_and_missing_target(self):
        approved = "a"*40
        path = "config/shared.json"
        files = {r: {path: "b"*40} for r in guard.REPOS}
        files[guard.REPOS[2]][path] = approved
        del files[guard.REPOS[3]][path]
        self.assertEqual(guard.reconciliation_plan(files, {path: approved}), [
            {"path": path, "expected": approved, "sources": [guard.REPOS[2]],
             "targets": [guard.REPOS[0], guard.REPOS[1], guard.REPOS[3]], "status": "READY"}])
        self.assertEqual(guard.reconciliation_plan(files, {path: "c"*40})[0]["status"],
                         "HOLD_NO_APPROVED_SOURCE")

    def test_idempotent_and_invalid(self):
        path, approved = "config/shared.json", "a"*40
        files = {r: {path: approved} for r in guard.REPOS}
        self.assertEqual(guard.reconciliation_plan(files, {path: approved}), [])
        with self.assertRaises(ValueError):
            guard.reconciliation_plan(files, {path: "main"})
        del files[guard.REPOS[0]]
        with self.assertRaises(ValueError):
            guard.reconciliation_plan(files, {path: approved})


if __name__ == "__main__":
    unittest.main()
