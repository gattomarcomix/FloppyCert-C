"""Regression tests for shared monotonic generation policy."""
import unittest
from fc_generation import compare_generation, require_minimum_generation


class GenerationTests(unittest.TestCase):
    def test_matrix(self):
        for same in (True, False):
            self.assertEqual(compare_generation(42, 41, same), "ROLLBACK")
            self.assertEqual(compare_generation(42, 43, same), "ADVANCE")
        self.assertEqual(compare_generation(42, 42, True), "UNCHANGED")
        self.assertEqual(compare_generation(42, 42, False), "CONFLICT")
        self.assertEqual(compare_generation(0, 0, True), "UNCHANGED")
        self.assertEqual(compare_generation(2**64, 2**64+1, False), "ADVANCE")

    def test_invalid_generation(self):
        for invalid in (-1, True, False, 1.0, "1", None):
            with self.subTest(invalid=invalid):
                for args in ((invalid, 1, True), (1, invalid, True)):
                    with self.assertRaisesRegex(ValueError, "FCE_INVALID_GENERATION"):
                        compare_generation(*args)
                for args in ((invalid, 1), (1, invalid)):
                    with self.assertRaisesRegex(ValueError, "FCE_INVALID_GENERATION"):
                        require_minimum_generation(*args)

    def test_explicit_equality(self):
        for invalid in (0, 1, None, "true", []):
            with self.assertRaisesRegex(ValueError, "FCE_INVALID_GENERATION"):
                compare_generation(1, 1, invalid)

    def test_floor(self):
        self.assertEqual(require_minimum_generation(0, 0), 0)
        self.assertEqual(require_minimum_generation(42, 42), 42)
        self.assertEqual(require_minimum_generation(43, 42), 43)
        with self.assertRaisesRegex(ValueError, "FCE_STALE_GENERATION"):
            require_minimum_generation(41, 42)



class PersistentFloorTests(unittest.TestCase):
    def test_persistent_floor(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from fc_generation import persist_generation_floor as persist
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "floor.json"
            self.assertEqual(persist(path, 42, 45, None), "ADVANCE")
            old = path.read_bytes()
            digest = hashlib.sha256(old).hexdigest()
            self.assertEqual(persist(path, 42, 45, digest), "UNCHANGED")
            with self.assertRaisesRegex(ValueError, "FCE_STALE_GENERATION"):
                persist(path, 42, 44, digest)
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(persist(path, 46, 48, digest), "ADVANCE")
            latest = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "FCE_FLOOR_CAS_CONFLICT"):
                persist(path, 48, 49, digest)
            self.assertEqual(path.read_bytes(), latest)
            path.write_bytes(old)
            with self.assertRaisesRegex(ValueError, "FCE_STALE_GENERATION"):
                persist(path, 48, 45, digest)
            self.assertEqual(path.read_bytes(), old)
            self.assertEqual(persist(path, 48, 48, digest), "ADVANCE")
            path.unlink()
            with self.assertRaisesRegex(ValueError, "FCE_STALE_GENERATION"):
                persist(path, 48, 47, None)
            self.assertFalse(path.exists())
            self.assertEqual(persist(path, 48, 48, None), "ADVANCE")

    def test_corruption_and_lock(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from fc_generation import persist_generation_floor as persist
        from fc_atomic_persistence import exclusive_writer
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "floor.json"
            for raw in (b"{", b'{"schema_version":true,"generation":42}', b'{"schema_version":1,"generation":-1}', b'{"schema_version":1}'):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    persist(path, 42, 43, hashlib.sha256(raw).hexdigest())
                self.assertEqual(path.read_bytes(), raw)
            path.unlink()
            with exclusive_writer(path):
                with self.assertRaises(OSError):
                    persist(path, 42, 43, None)
            self.assertFalse(path.exists())
            self.assertEqual(persist(path, 42, 43, None), "ADVANCE")

    def test_independent_floor(self):
        from fc_generation import reconcile_generation_floor as reconcile
        self.assertEqual(reconcile(None, 48, 48), 48)
        self.assertEqual(reconcile(49, 48, 50), 50)
        for args in ((None,48,47),(49,48,48),(42,48,45)):
            with self.assertRaisesRegex(ValueError, "FCE_STALE_GENERATION"):
                reconcile(*args)
        with self.assertRaisesRegex(ValueError, "FCE_INVALID_GENERATION"):
            reconcile(42,None,48)


if __name__ == "__main__":
    unittest.main()
