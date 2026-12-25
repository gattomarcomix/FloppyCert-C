"""Verify the deployed workflow matches the staged candidate on migrated nodes."""
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class DeploymentTests(unittest.TestCase):
    def test_pilot_workflow_identity(self):
        node = os.environ.get("GITHUB_REPOSITORY")
        if node != "gattomarcomix/FloppyCert":
            self.skipTest("Pilot identity gate applies to central node only")
        self.assertEqual(
            (ROOT / ".github/workflows/fc011-devtest.yml").read_bytes(),
            (ROOT / "tools/fc011_devtest_universal.draft.yml").read_bytes(),
        )
