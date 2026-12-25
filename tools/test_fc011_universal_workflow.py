"""Static selector coverage for the staged universal workflow."""
import json
import re
import unittest
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

class UniversalWorkflowTests(unittest.TestCase):
    def test_selector_partition(self):
        source = (ROOT / "tools/fc011_devtest_universal.draft.yml").read_text()
        catalog = json.loads((ROOT / "config/fc011_node_profiles.json").read_text())["selector_catalog"]
        builds, runs = [], []
        for step in re.split(r"(?m)^      - ", source)[1:]:
            name = step.splitlines()[0]
            condition = re.search(r"(?m)^        if: (.+)$", step)
            if not condition:
                continue
            selectors = re.findall(r"inputs.test == '([^']*)'", condition[1])
            if name.startswith("name: Verify"):
                builds.extend(selectors)
            elif name.startswith("name: Execute") or name == "id: winapi_configure":
                runs.extend(selectors)
        self.assertCountEqual(builds, list(catalog))
        self.assertCountEqual(runs, [s for s in catalog if s != "build"])
        self.assertIn("github.ref == 'refs/heads/main' && (", source)
        self.assertIn("ref: ${{ inputs.source_sha }}", source)
        self.assertIn("bash tools/fc011_devtest_admission.sh", source)
        for stage in ("configure", "build", "link", "runtime"):
            self.assertIn("id: winapi_" + stage, source)
        for evidence in ("winapi-result.json", "d024.log", "2192-scope/", "census.json", "suite-status.txt"):
            self.assertIn(evidence, source)

    def test_failed_build_evidence(self):
        source = (ROOT / "tools/fc011_devtest_universal.draft.yml").read_text()
        step = source.split("      - name: Stage build and sanitized evidence\n", 1)[1].split("\n      - ", 1)[0]
        self.assertIn("if: always()", step)
        script = step.split("        run: |\n", 1)[1]
        script = "\n".join(line[10:] for line in script.splitlines())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build.log").write_text("compiler failed\n")
            subprocess.run(["bash", "-e", "-c", script], env=dict(os.environ, RUNNER_TEMP=tmp), check=True)
            for name in ("build.log", "interpreter-build.log"):
                self.assertEqual((root / "fc011-evidence" / name).read_text(), "compiler failed\n")
