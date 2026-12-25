"""Verify the deployed workflow matches the staged candidate on migrated nodes."""
import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class DeploymentTests(unittest.TestCase):
    def test_pilot_workflow_identity(self):
        node = os.environ.get("GITHUB_REPOSITORY")
        config = json.loads((ROOT / "config/fc011_deployment.json").read_text())
        self.assertEqual(config["schema_version"], 1)
        nodes = config["nodes"]
        self.assertEqual(set(nodes), {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")})
        self.assertTrue(all(mode in ("legacy", "universal") for mode in nodes.values()))
        if node is None:
            self.skipTest("Offline execution without node identity")
        self.assertIn(node, nodes)
        if nodes[node] == "legacy":
            self.skipTest("Node not yet migrated")
        self.assertEqual(
            (ROOT / ".github/workflows/fc011-devtest.yml").read_bytes(),
            (ROOT / "tools/fc011_devtest_universal.draft.yml").read_bytes(),
        )
