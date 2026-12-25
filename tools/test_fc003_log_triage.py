"""FC003 log triage: offline SHA identity and fail-closed regression."""
import unittest
from fc003_log_triage import classify

SHA = "a" * 40


class Tests(unittest.TestCase):
    def check(self, log, status, category=None, actual=SHA):
        self.assertEqual(classify(log, expected_sha=SHA, actual_sha=actual),
                         {"status": status, "category": category})

    def test_compiler(self):
        self.check("src/file.c:17:9: error: undeclared identifier", "DIAGNOSTIC_FOUND", "COMPILER_ERROR")

    def test_linker(self):
        self.check("/usr/bin/ld: undefined reference", "DIAGNOSTIC_FOUND", "LINKER_ERROR")

    def test_make(self):
        self.check("make[1]: *** [Makefile:2: all] Error 2", "DIAGNOSTIC_FOUND", "MAKE_ERROR")

    def test_holds(self):
        self.check("", "HOLD_MISSING_LOG")
        self.check("build passed", "HOLD_NO_VERIFIED_DIAGNOSTIC")
        self.check("error", "HOLD_SHA_MISMATCH", actual="b" * 40)
        self.check("x" * 2_000_001, "HOLD_NO_VERIFIED_DIAGNOSTIC")
        self.check("x" * 2_000_001 + "\nmake: *** failure", "DIAGNOSTIC_FOUND", "MAKE_ERROR")

    def test_invalid_sha(self):
        with self.assertRaises(ValueError):
            classify("error", expected_sha="bad", actual_sha="bad")


if __name__ == "__main__":
    unittest.main()
