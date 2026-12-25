"""FCP 1.19 selector catalog admission tests; no network."""
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import fc011_remote_exec as worker

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).resolve().parent.parent /
                                worker.SELECTOR_CONFIG).read_text(encoding="utf-8"))

    def load(self, data):
        with patch.object(Path, "read_text", return_value=json.dumps(data)):
            return worker.load_selectors()

    def test_valid_catalog(self):
        selectors, policy = self.load(self.data)
        self.assertEqual(selectors, set(self.data["dev_test_selectors"]))
        self.assertEqual(policy, self.data["dev_source_policy"])

    def test_missing_catalog(self):
        del self.data["selector_catalog"]
        with self.assertRaises(RuntimeError):
            self.load(self.data)

    def test_missing_entry(self):
        del self.data["selector_catalog"]["smoke"]
        with self.assertRaises(RuntimeError):
            self.load(self.data)

    def test_invalid_metadata(self):
        for key, value in (("owner", ""), ("purpose", ""), ("lifecycle", "experimental"),
                           ("status", "retired"), ("contract", {})):
            with self.subTest(key=key):
                data = copy.deepcopy(self.data)
                data["selector_catalog"]["smoke"][key] = value
                with self.assertRaises(RuntimeError):
                    self.load(data)

    def test_unlisted_selector(self):
        self.data["dev_test_selectors"].append("unknown")
        with self.assertRaises(RuntimeError):
            self.load(self.data)

if __name__ == "__main__":
    unittest.main()
