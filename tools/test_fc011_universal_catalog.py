"""Staged universal catalog regression, without changing production admission."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from fc011_profiles import load_catalog, PROFILE_CONFIG

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / PROFILE_CONFIG).read_text())

class UniversalCatalogTests(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / PROFILE_CONFIG
            p.parent.mkdir(parents=True)
            p.write_text(json.dumps(data))
            return load_catalog(tmp)

    def test_complete_catalog(self):
        expected = set().union(*(p["dev_test_selectors"] for p in DATA["profiles"].values()))
        self.assertEqual(len(expected), 16)
        self.assertEqual(load_catalog(ROOT), expected)

    def test_no_node_dependency(self):
        data = copy.deepcopy(DATA)
        del data["profiles"]
        self.assertEqual(self.read(data), load_catalog(ROOT))

    def test_invalid_catalog(self):
        for catalog in ({}, [], {"smoke": {} }):
            data = copy.deepcopy(DATA)
            data["selector_catalog"] = catalog
            with self.subTest(catalog=catalog), self.assertRaises(ValueError):
                self.read(data)

    def test_invalid_contract(self):
        data = copy.deepcopy(DATA)
        data["selector_catalog"]["smoke"]["contract"]["scope"] = "any"
        with self.assertRaises(ValueError):
            self.read(data)
