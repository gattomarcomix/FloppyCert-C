"""FC002 offline registry regression tests; no API, network or credentials."""
import unittest
from fc002_registry import registry, render

A = "a" * 40
B = "b" * 40


def branch(name, sha):
    return {"name": name, "commit": {"sha": sha}}


def run(sha, rid, status="completed", conclusion="success"):
    return {"display_title": "R3 SHA " + sha, "id": rid,
            "status": status, "conclusion": conclusion}


class RegistryTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(registry([], [])["candidates"], [])

    def test_deterministic_and_deduplicated(self):
        branches = [branch("line/2", A), branch("line/1", A), branch("plan/1", B)]
        runs = [run(A, 8), run(B, 9, conclusion="failure")]
        a = registry(branches, runs)["candidates"]
        self.assertEqual(len(a), 2)
        self.assertEqual(a[0]["branch"], "line/1")
        self.assertEqual(a[0]["r3_state"], "R3_SUCCESS_RECORDED")
        self.assertEqual(a[1]["r3_state"], "R3_NON_SUCCESS")
        self.assertEqual(a[0]["functional_certification"], "NOT_ESTABLISHED")
        self.assertEqual(render(branches, runs), render(list(reversed(branches)), list(reversed(runs))))

    def test_states(self):
        for runs, expected in [
            ([], "NOT_RUN"),
            ([run(A, 1, status="queued")], "IN_PROGRESS_OR_UNKNOWN"),
            ([run(A, 1, conclusion=None)], "HOLD_UNKNOWN_CONCLUSION"),
            ([run(A, 1), run(A, 1)], "HOLD_INVALID_HISTORY"),
            ([run(A, 1, conclusion="failure")], "R3_NON_SUCCESS"),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(registry([branch("line/1", A)], runs)["candidates"][0]["r3_state"], expected)

    def test_invalid_sha(self):
        with self.assertRaises(ValueError):
            registry([branch("line/1", "invalid")], [])


if __name__ == "__main__":
    unittest.main()
