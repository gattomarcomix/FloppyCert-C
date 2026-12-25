"""Offline FC005 trigger-policy regressions."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fc005_workflow_policy as policy


class TriggerPolicyTests(unittest.TestCase):
    def check_fixture(self, source):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = "fixture.yml"
            (root / name).write_text(source, encoding="utf-8")
            with patch.object(policy, "ROOT", root), patch.object(policy, "EXPECTED", {name}):
                return policy.check()

    def test_manual_only(self):
        self.assertEqual(self.check_fixture("on:\n  workflow_dispatch:\njobs: {}\n"), 1)

    def test_unknown_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNEXPECTED_TRIGGER"):
            self.check_fixture("on:\n  workflow_dispatch:\n  release:\njobs: {}\n")

    def test_duplicate_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNSUPPORTED_TRIGGER_SYNTAX"):
            self.check_fixture("on:\n  workflow_dispatch:\n  workflow_dispatch:\njobs: {}\n")

    def test_inline_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNSUPPORTED_TRIGGER_SYNTAX"):
            self.check_fixture("on:\n  workflow_dispatch: {}\njobs: {}\n")

    def test_nested_key_is_not_event(self):
        self.assertEqual(self.check_fixture("on:\n  workflow_dispatch:\n    inputs:\n      release:\n        required: true\njobs: {}\n"), 1)


if __name__ == "__main__":
    unittest.main()
