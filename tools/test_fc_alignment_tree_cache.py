import unittest
from fc_alignment_tree_cache import TreeCache


class TreeCacheTest(unittest.TestCase):
    def test_reuse_and_isolation(self):
        calls = []
        sha = "a" * 40
        def fetch(repo, path, token):
            calls.append((repo, path))
            return {"sha": sha, "truncated": False, "tree": []}
        cache = TreeCache(fetch)
        cache.get("A", sha, "token")["tree"].append("mutation")
        self.assertEqual(cache.get("A", sha, "token")["tree"], [])
        cache.get("B", sha, "token")
        self.assertEqual(len(calls), 2)
        self.assertEqual((cache.hits, cache.misses), (1, 2))

    def test_incomplete_not_cached(self):
        sha = "b" * 40
        cache = TreeCache(lambda *args: {"sha": sha, "truncated": True, "tree": []})
        for _ in range(2):
            with self.assertRaises(ValueError):
                cache.get("A", sha, "token")
        self.assertEqual(cache.misses, 2)
        self.assertEqual(cache.entries, {})


class PersistentTreeCacheTest(unittest.TestCase):
    def test_restart_and_corruption(self):
        import tempfile
        from pathlib import Path
        from fc_alignment_tree_cache import PersistentTreeCache
        sha = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        calls = []
        def fetch(*args):
            calls.append(args)
            return {"sha": sha, "truncated": False, "tree": []}
        with tempfile.TemporaryDirectory() as root:
            PersistentTreeCache(fetch, root).get("A", sha, "token")
            PersistentTreeCache(fetch, root).get("A", sha, "token")
            self.assertEqual(len(calls), 1)
            (Path(root) / "A" / (sha + ".json")).write_text("corrupt")
            PersistentTreeCache(fetch, root).get("A", sha, "token")
            self.assertEqual(len(calls), 2)

    def test_hash_mismatch(self):
        from fc_alignment_tree_cache import verify_tree
        sha = "a" * 40
        with self.assertRaises(ValueError):
            verify_tree({"sha": sha, "truncated": False, "tree": []}, sha)


class InventoryParityTest(unittest.TestCase):
    def test_unchanged_inventory(self):
        import tempfile
        from unittest.mock import patch
        from fc_alignment_guard import inventory
        from fc_alignment_tree_cache import PersistentTreeCache
        head = "1" * 40
        root = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        calls = []
        def api(repo, suffix, token):
            calls.append(suffix)
            if suffix == "/git/ref/heads/main":
                return {"object": {"sha": head}}
            if suffix.startswith("/git/commits/"):
                return {"sha": head, "tree": {"sha": root}}
            return {"sha": root, "truncated": False, "tree": []}
        with tempfile.TemporaryDirectory() as directory:
            with patch("fc_alignment_guard.api", side_effect=api):
                baseline = inventory("FloppyCert", "token")
                self.assertEqual(len(calls), 3)
                calls.clear()
                first = inventory("FloppyCert", "token",
                                          PersistentTreeCache(api, directory))
                self.assertEqual(len(calls), 3)
                calls.clear()
                second = inventory("FloppyCert", "token",
                                           PersistentTreeCache(api, directory))
                self.assertEqual(len(calls), 2)
                self.assertEqual(baseline, first)
                self.assertEqual(first, second)


    def test_unverifiable_fresh_tree_bypasses_cache(self):
        import tempfile
        from pathlib import Path
        from fc_alignment_tree_cache import PersistentTreeCache
        sha = "a" * 40
        result = {"sha": sha, "truncated": False, "tree": []}
        calls = []
        def fetch(*args):
            calls.append(args)
            return result
        with tempfile.TemporaryDirectory() as root:
            cache = PersistentTreeCache(fetch, root)
            self.assertEqual(cache.get("A", sha, "token"), result)
            self.assertEqual(cache.get("A", sha, "token"), result)
            self.assertEqual(len(calls), 2)
            self.assertEqual(cache.hits, 0)
            self.assertEqual(list(Path(root).rglob("*.json")), [])
