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


if __name__ == "__main__":
    unittest.main()
