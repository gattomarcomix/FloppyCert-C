"""FC011 profile loader regression; run with python tools/test_fc011_profiles.py."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from fc011_profiles import load_profile, PROFILE_CONFIG, NODES

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / PROFILE_CONFIG).read_text(encoding="utf-8"))

class ProfileTests(unittest.TestCase):
    def check_data(self, data, node="gattomarcomix/FloppyCert"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / PROFILE_CONFIG
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(data), encoding="utf-8")
            return load_profile(node, tmp)

    def test_all_nodes(self):
        for node in sorted(NODES):
            with self.subTest(node=node):
                profile = DATA["profiles"][node]
                self.assertEqual(load_profile(node, ROOT),
                                 (set(profile["dev_test_selectors"]), profile["dev_source_policy"]))

    def test_local_parity(self):
        local = json.loads((ROOT / "config/fc011_selectors.json").read_text(encoding="utf-8"))
        import os
        node = os.environ.get("GITHUB_REPOSITORY", "gattomarcomix/FloppyCert")
        self.assertEqual(load_profile(node, ROOT),
                         (set(local["dev_test_selectors"]), local["dev_source_policy"]))
        for selector, entry in local["selector_catalog"].items():
            self.assertEqual(entry, DATA["selector_catalog"][selector])

    def test_unknown_node(self):
        with self.assertRaises(ValueError):
            load_profile("unknown", ROOT)

    def test_invalid_profiles(self):
        node = "gattomarcomix/FloppyCert"
        for key, value in (("dev_test_selectors", ["unknown"]),
                           ("dev_test_selectors", ["smoke", "smoke"]),
                           ("dev_source_policy", "any")):
            data = copy.deepcopy(DATA)
            data["profiles"][node][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.check_data(data)

    def test_invalid_contract(self):
        data = copy.deepcopy(DATA)
        data["selector_catalog"]["smoke"]["contract"]["scope"] = "any"
        with self.assertRaises(ValueError):
            self.check_data(data)

    def test_invalid_schema(self):
        data = copy.deepcopy(DATA)
        data["schema_version"] = True
        with self.assertRaises(ValueError):
            self.check_data(data)

    def test_missing_node(self):
        data = copy.deepcopy(DATA)
        del data["profiles"]["gattomarcomix/FloppyCert-C"]
        with self.assertRaises(ValueError):
            self.check_data(data)

    def test_duplicate_json_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / PROFILE_CONFIG
            path.parent.mkdir(parents=True)
            path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_profile("gattomarcomix/FloppyCert", tmp)


class EngineTests(unittest.TestCase):

    def test_workflow_admission_matches_profile(self):
        import ast
        import os
        import re
        import shlex
        node = os.environ["GITHUB_REPOSITORY"]
        source = (ROOT / ".github/workflows/fc011-devtest.yml").read_text(encoding="utf-8")
        if "bash tools/fc011_devtest_admission.sh" in source:
            admission = (ROOT / "tools/fc011_devtest_admission.sh").read_text()
            section = admission.split("\n" + node + ")\n", 1)[1]
            section = re.split(r"\n(?:gattomarcomix/FloppyCert(?:-[ABC])?\)|\*\))", section)[0]
        else:
            section = source
        shell = re.findall(r'case "\$TEST" in (.*?)\) ;; \*\) exit 2 ;; esac', section)
        python = re.findall(r'allowed = (\{[^}]*\})', section)
        self.assertEqual(len(shell) + len(python), 1)
        if shell:
            admitted = {shlex.split(part)[0] if part != '""' else ""
                        for part in shell[0].split("|")}
        else:
            admitted = ast.literal_eval(python[0])
        self.assertEqual(admitted, load_profile(node, ROOT)[0])
        self.assertIn("github.ref == 'refs/heads/main'", source)
        self.assertIn("github.repository == '" + node + "'", source)

    def test_effective_profile(self):
        import os
        import fc011_remote_exec as engine
        node = os.environ["GITHUB_REPOSITORY"]
        self.assertEqual(engine.load_effective_selectors(), load_profile(node, ROOT))
        self.assertEqual((engine.DEV_TEST_SELECTORS, engine.DEV_SOURCE_POLICY),
                         load_profile(node, ROOT))

    def test_divergence(self):
        import fc011_remote_exec as engine
        from unittest.mock import patch
        for profile in (({"unauthorized"}, engine.DEV_SOURCE_POLICY),
                        (engine.DEV_TEST_SELECTORS, "invalid-policy")):
            with patch.object(engine, "load_profile", return_value=profile):
                with self.assertRaisesRegex(RuntimeError, "profile mismatch"):
                    engine.load_effective_selectors()

    def test_unknown_identity(self):
        import fc011_remote_exec as engine
        from unittest.mock import patch
        with patch.dict("os.environ", {"GITHUB_REPOSITORY": "unknown/repo"}):
            with self.assertRaises(ValueError):
                engine.load_effective_selectors()

    def test_stale_worker(self):
        import base64
        import fc011_remote_exec as engine
        from unittest.mock import patch
        for changed in ("tools/fc011_profiles.py", PROFILE_CONFIG,
                        "tools/fc011_devtest_admission.sh", "tools/fc011_devtest_contract.py", "tools/fc011_devtest_queue.py",
                        "tools/fc011_devtest_a.sh", "tools/fc011_devtest_winapi.sh",
                        "tools/fc011_devtest_2192.sh", "tools/fc011_devtest_c_basic.sh",
                        "tools/fc011_devtest_d024.sh"):
            calls = []
            def fake_api(method, path, token, payload=None):
                calls.append(method)
                if path.endswith("/branches/main"):
                    return {"name": "main", "commit": {"sha": "b" * 40}}
                file = path.split("/contents/", 1)[1].split("?ref=", 1)[0]
                raw = (ROOT / file).read_bytes()
                if file == changed:
                    raw += b"changed"
                return {"content": base64.b64encode(raw).decode("ascii")}
            with self.subTest(changed=changed), patch.object(engine, "api", side_effect=fake_api), patch.object(engine, "root", "/repos/test", create=True), patch.object(engine, "token", "offline", create=True), patch.dict("os.environ", {"GITHUB_SHA": "a" * 40}):
                with self.assertRaisesRegex(RuntimeError, "stale worker"):
                    engine.write("registry/test.json", {}, None)
                self.assertNotIn("PUT", calls)

if __name__ == "__main__":
    unittest.main()
