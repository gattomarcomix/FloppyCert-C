"""Unit tests for pure authoritative reconciliation."""
import unittest
from fc_sync_decision import decide_authoritative, decide_mergeable, decide_append_only, decide_exclusive, decide_sync


class AuthoritativeTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(schema_version=1, object_id="test.object",
                           strategy="AUTHORITATIVE", authority="test.authority",
                           visibility="PRIVATE", freshness_seconds=60)
        self.flags = dict(authority_verified=True, identity_verified=True,
                          freshness_verified=True)

    def decide(self, previous, candidate, same, **overrides):
        flags = dict(self.flags, **overrides)
        return decide_authoritative(self.policy, previous, candidate, same, **flags)

    def test_generation_matrix(self):
        for previous, candidate, same, expected in (
                (2, 1, True, "ROLLBACK"), (2, 1, False, "ROLLBACK"),
                (2, 2, True, "UNCHANGED"), (2, 2, False, "CONFLICT"),
                (2, 3, True, "ADVANCE"), (2, 3, False, "ADVANCE")):
            with self.subTest(previous=previous, candidate=candidate, same=same):
                self.assertEqual(self.decide(previous, candidate, same), expected)

    def test_missing_or_invalid_attestation(self):
        for field in self.flags:
            for value in (False, None, 1, "true"):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.decide(2, 3, False, **{field: value}), "HOLD")
        self.assertEqual(decide_authoritative(self.policy, 2, 3, False), "HOLD")

    def test_missing_evidence(self):
        for args in ((None, 3, False), (2, None, False), (2, 3, None)):
            self.assertEqual(self.decide(*args), "HOLD")

    def test_invalid_generation(self):
        for args in ((True, 3, False), (2, -1, False), (2, 3, 1)):
            with self.assertRaises(ValueError):
                self.decide(*args)

    def test_other_strategies(self):
        for strategy in ("MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"):
            self.policy["strategy"] = strategy
            self.assertEqual(self.decide(2, 3, False), "HOLD")

    def test_invalid_contract(self):
        self.policy["schema_version"] = True
        with self.assertRaises(ValueError):
            self.decide(2, 3, False)


class MergeableTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(schema_version=1, object_id="test.object",
                           strategy="MERGEABLE", authority="test.authority",
                           visibility="PRIVATE", freshness_seconds=60)
        self.flags = dict(authority_verified=True, identity_verified=True,
                          freshness_verified=True)

    def decide(self, previous, candidate, same, **overrides):
        return decide_mergeable(self.policy, previous, candidate, same,
                                **dict(self.flags, **overrides))

    def test_generation_matrix(self):
        for previous, candidate, same, expected in (
                (2, 1, True, "ROLLBACK"), (2, 1, False, "ROLLBACK"),
                (2, 2, True, "UNCHANGED"), (2, 2, False, "CONFLICT"),
                (2, 3, True, "ADVANCE"), (2, 3, False, "MERGE_REQUIRED")):
            with self.subTest(previous=previous, candidate=candidate, same=same):
                self.assertEqual(self.decide(previous, candidate, same), expected)

    def test_attestations(self):
        for field in self.flags:
            for value in (False, None, 1, "true"):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.decide(2, 3, False, **{field: value}), "HOLD")
        self.assertEqual(decide_mergeable(self.policy, 2, 3, False), "HOLD")

    def test_missing_evidence(self):
        for args in ((None, 3, False), (2, None, False), (2, 3, None)):
            self.assertEqual(self.decide(*args), "HOLD")

    def test_invalid_generation(self):
        for args in ((True, 3, False), (2, -1, False), (2, 3, 1)):
            with self.assertRaises(ValueError):
                self.decide(*args)

    def test_other_strategies(self):
        for strategy in ("AUTHORITATIVE", "APPEND_ONLY", "EXCLUSIVE"):
            self.policy["strategy"] = strategy
            self.assertEqual(self.decide(2, 3, False), "HOLD")

    def test_invalid_contract(self):
        self.policy["schema_version"] = True
        with self.assertRaises(ValueError):
            self.decide(2, 3, False)


class AppendOnlyTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(schema_version=1, object_id="test.object",
                           strategy="APPEND_ONLY", authority="test.authority",
                           visibility="PRIVATE", freshness_seconds=60)
        self.flags = dict(authority_verified=True, identity_verified=True,
                          freshness_verified=True)

    def decide(self, previous, candidate, same, **overrides):
        return decide_append_only(self.policy, previous, candidate, same,
                                  **dict(self.flags, **overrides))

    def test_generation_matrix(self):
        for prefix in (None, True, False):
            for previous, candidate, same, expected in (
                    (2, 1, True, "ROLLBACK"), (2, 1, False, "ROLLBACK"),
                    (2, 2, True, "UNCHANGED"), (2, 2, False, "CONFLICT"),
                    (2, 3, True, "ADVANCE")):
                with self.subTest(prefix=prefix, previous=previous,
                                  candidate=candidate, same=same):
                    self.assertEqual(self.decide(previous, candidate, same,
                                                 prefix_preserved=prefix), expected)

    def test_prefix_evidence(self):
        for prefix, expected in ((True, "ADVANCE"), (False, "CONFLICT"),
                                 (None, "HOLD"), (1, "HOLD"), (0, "HOLD"),
                                 ("true", "HOLD")):
            with self.subTest(prefix=prefix):
                self.assertEqual(self.decide(2, 3, False, prefix_preserved=prefix),
                                 expected)

    def test_attestations(self):
        for field in self.flags:
            for value in (False, None, 1, "true"):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.decide(2, 3, False, prefix_preserved=True,
                                                 **{field: value}), "HOLD")
        self.assertEqual(decide_append_only(self.policy, 2, 3, False,
                                            prefix_preserved=True), "HOLD")

    def test_missing_evidence(self):
        for args in ((None, 3, False), (2, None, False), (2, 3, None)):
            self.assertEqual(self.decide(*args, prefix_preserved=True), "HOLD")

    def test_invalid_generation(self):
        for args in ((True, 3, False), (2, -1, False), (2, 3, 1)):
            with self.assertRaises(ValueError):
                self.decide(*args, prefix_preserved=True)

    def test_other_strategies(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "EXCLUSIVE"):
            self.policy["strategy"] = strategy
            self.assertEqual(self.decide(2, 3, False, prefix_preserved=True), "HOLD")

    def test_invalid_contract(self):
        self.policy["schema_version"] = True
        with self.assertRaises(ValueError):
            self.decide(2, 3, False, prefix_preserved=True)


class ExclusiveTests(unittest.TestCase):
    def setUp(self):
        self.policy = dict(schema_version=1, object_id="test.object",
                           strategy="EXCLUSIVE", authority="test.authority",
                           visibility="PRIVATE", freshness_seconds=60)
        self.flags = dict(authority_verified=True, identity_verified=True,
                          freshness_verified=True)

    def decide(self, previous, candidate, same, **overrides):
        return decide_exclusive(self.policy, previous, candidate, same,
                                **dict(self.flags, **overrides))

    def test_generation_matrix(self):
        for owner in (None, True, False):
            for previous, candidate, same, expected in (
                    (2, 1, True, "ROLLBACK"), (2, 1, False, "ROLLBACK"),
                    (2, 2, True, "UNCHANGED"), (2, 2, False, "CONFLICT")):
                with self.subTest(owner=owner, previous=previous,
                                  candidate=candidate, same=same):
                    self.assertEqual(self.decide(previous, candidate, same,
                                                 exclusive_writer_verified=owner),
                                     expected)

    def test_writer_evidence(self):
        for same in (True, False):
            for owner in (True, False, None, 1, 0, "true"):
                with self.subTest(same=same, owner=owner):
                    self.assertEqual(self.decide(2, 3, same,
                                                 exclusive_writer_verified=owner),
                                     "ADVANCE" if owner is True else "HOLD")
        self.assertEqual(self.decide(2, 3, False), "HOLD")

    def test_attestations(self):
        for field in self.flags:
            for value in (False, None, 1, "true"):
                with self.subTest(field=field, value=value):
                    self.assertEqual(self.decide(2, 3, False,
                                                 exclusive_writer_verified=True,
                                                 **{field: value}), "HOLD")
        self.assertEqual(decide_exclusive(self.policy, 2, 3, False,
                                          exclusive_writer_verified=True), "HOLD")

    def test_missing_evidence(self):
        for args in ((None, 3, False), (2, None, False), (2, 3, None)):
            self.assertEqual(self.decide(*args, exclusive_writer_verified=True),
                             "HOLD")

    def test_invalid_generation(self):
        for args in ((True, 3, False), (2, -1, False), (2, 3, 1)):
            with self.assertRaises(ValueError):
                self.decide(*args, exclusive_writer_verified=True)

    def test_other_strategies(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY"):
            self.policy["strategy"] = strategy
            self.assertEqual(self.decide(2, 3, False, exclusive_writer_verified=True),
                             "HOLD")

    def test_invalid_contract(self):
        self.policy["schema_version"] = True
        with self.assertRaises(ValueError):
            self.decide(2, 3, False, exclusive_writer_verified=True)


class DispatchTests(unittest.TestCase):
    def test_equivalence_and_evidence_isolation(self):
        common = dict(authority_verified=True, identity_verified=True,
                      freshness_verified=True)
        for strategy, direct in (
                ("AUTHORITATIVE", decide_authoritative),
                ("MERGEABLE", decide_mergeable),
                ("APPEND_ONLY", decide_append_only),
                ("EXCLUSIVE", decide_exclusive)):
            policy = dict(schema_version=1, object_id="test.object",
                          strategy=strategy, authority="test.authority",
                          visibility="PRIVATE", freshness_seconds=60)
            for candidate in (1, 2, 3):
                for same in (True, False):
                    for prefix in (None, True, False):
                        for owner in (False, True):
                            specific = {}
                            if strategy == "APPEND_ONLY":
                                specific["prefix_preserved"] = prefix
                            if strategy == "EXCLUSIVE":
                                specific["exclusive_writer_verified"] = owner
                            with self.subTest(strategy=strategy, candidate=candidate,
                                              same=same, prefix=prefix, owner=owner):
                                self.assertEqual(
                                    decide_sync(policy, 2, candidate, same,
                                                prefix_preserved=prefix,
                                                exclusive_writer_verified=owner,
                                                **common),
                                    direct(policy, 2, candidate, same,
                                           **dict(common, **specific)))

    def test_common_evidence_cannot_be_substituted(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY", "EXCLUSIVE"):
            policy = dict(schema_version=1, object_id="test.object",
                          strategy=strategy, authority="test.authority",
                          visibility="PRIVATE", freshness_seconds=60)
            for field in ("authority_verified", "identity_verified", "freshness_verified"):
                flags = dict(authority_verified=True, identity_verified=True,
                             freshness_verified=True)
                flags[field] = False
                self.assertEqual(decide_sync(policy, 2, 3, False,
                                             prefix_preserved=True,
                                             exclusive_writer_verified=True,
                                             **flags), "HOLD")

    def test_invalid_strategy(self):
        policy = dict(schema_version=1, object_id="test.object",
                      strategy="UNKNOWN", authority="test.authority",
                      visibility="PRIVATE", freshness_seconds=60)
        with self.assertRaises(ValueError):
            decide_sync(policy, 2, 3, False)


if __name__ == "__main__":
    unittest.main()
