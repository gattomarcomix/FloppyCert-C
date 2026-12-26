import unittest
from unittest.mock import Mock
from fc_federated_identity import HUB
from fc_federated_policy import read_pinned_policy
from test_fc_fenced_publication import FakeRepository


class PolicyTests(unittest.TestCase):
    def invoke(self, raw=b'{"contract":{},"binding":{}}', **overrides):
        repo = FakeRepository()
        repo.fence_raw = raw
        args = dict(expected_head=repo.head, policy_path="fence.json",
                    read=Mock(wraps=repo.read), read_blob=Mock(wraps=repo.read_blob))
        args.update(overrides)
        return read_pinned_policy(**args), args

    def test_exact_head_and_blob(self):
        result, args = self.invoke()
        self.assertEqual(result, dict(contract={}, binding={}))
        self.assertTrue(all(call.args[0] == HUB for call in args["read"].call_args_list))
        args["read_blob"].assert_called_once()
        self.assertEqual(args["read_blob"].call_args.args[0], HUB)

    def test_missing_or_stale(self):
        for overrides in (dict(expected_head="9"*40), dict(policy_path="absent.json")):
            result, args = self.invoke(**overrides)
            self.assertIsNone(result)
            args["read_blob"].assert_not_called()

    def test_invalid_json(self):
        for raw in (b"not json", b"[]", b"null", b"42", b'"text"',
                    b'{"a":1,"a":2}', b'{"a":{"b":1,"b":2}}',
                    b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}',
                    b'{"a":', b'\xff'):
            result, args = self.invoke(raw)
            self.assertIsNone(result)
            args["read_blob"].assert_called_once()

    def test_invalid_blob(self):
        for raw in (b"tampered", None, "text", bytearray(b"{}")):
            result, _ = self.invoke(read_blob=Mock(return_value=raw))
            self.assertIsNone(result)

    def test_transport_failure(self):
        for key in ("read", "read_blob"):
            for error in (OSError("transport"), RuntimeError("unavailable")):
                result, _ = self.invoke(**{key: Mock(side_effect=error)})
                self.assertIsNone(result)


class PolicySchemaTests(unittest.TestCase):
    def setUp(self):
        from fc_federated_identity import FLEET
        self.policy = dict(contract=dict(schema_version=1, object_id="test.object",
                           authority="logical.owner", strategy="EXCLUSIVE",
                           visibility="PRIVATE", freshness_seconds=60),
                           binding=dict(object_id="test.object", authority="logical.owner",
                           publish=[FLEET[1]], transfer=[HUB]),
                           fence_path="state/fence.json", object_path="data/object.bin")
        self.path = "policy/object.json"

    def validate(self, policy=None, path=None):
        from fc_federated_policy import validate_pinned_policy
        return validate_pinned_policy(self.policy if policy is None else policy,
                                      self.path if path is None else path)

    def test_detached_snapshot(self):
        result = self.validate()
        self.assertEqual(result, self.policy)
        result["contract"]["object_id"] = "changed"
        result["binding"]["publish"].clear()
        result["binding"]["transfer"].clear()
        self.assertEqual(self.policy["contract"]["object_id"], "test.object")
        self.assertEqual(len(self.policy["binding"]["publish"]), 1)
        self.assertEqual(self.policy["binding"]["transfer"], [HUB])

    def test_exact_schema(self):
        for key in self.policy:
            candidate = dict(self.policy)
            del candidate[key]
            with self.assertRaises(ValueError):
                self.validate(candidate)
        for candidate in ([], {}, dict(self.policy, extra=True)):
            with self.assertRaises(ValueError):
                self.validate(candidate)
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY"):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, contract=dict(
                    self.policy["contract"], strategy=strategy)))

    def test_binding_and_grants(self):
        from fc_federated_identity import FLEET
        binding = self.policy["binding"]
        for key in binding:
            candidate = dict(binding)
            del candidate[key]
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, binding=candidate))
        for candidate in (None, [], dict(binding, extra=True),
                          dict(binding, object_id="other"),
                          dict(binding, authority="other")):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, binding=candidate))
        for key in ("publish", "transfer"):
            for value in (None, HUB, (HUB,), [HUB, HUB], [HUB+"-D"], [True], [{}]):
                with self.assertRaises(ValueError):
                    self.validate(dict(self.policy, binding=dict(binding, **{key: value})))
            for value in ([], list(FLEET)):
                result = self.validate(dict(self.policy, binding=dict(binding, **{key: value})))
                self.assertEqual(result["binding"][key], value)

    def test_invalid_paths(self):
        for path in ("", "/absolute", "a//b", "a/../b", "a/./b", "a/",
                     "a\\b", "a\x00b", "a\x7fb", 1, []):
            for key in ("fence_path", "object_path"):
                with self.assertRaises(ValueError):
                    self.validate(dict(self.policy, **{key: path}))
            with self.assertRaises(ValueError):
                self.validate(path=path)

    def test_overlapping_paths(self):
        for key, other in (("fence_path", self.path),
                           ("object_path", self.path),
                           ("object_path", self.policy["fence_path"])):
            for path in (other, other+"/child", other.split("/")[0]):
                with self.assertRaises(ValueError):
                    self.validate(dict(self.policy, **{key: path}))
        result = self.validate(dict(self.policy, object_path="state/fence.json.backup"))
        self.assertEqual(result["object_path"], "state/fence.json.backup")


class GenerationPolicyTests(unittest.TestCase):
    def setUp(self):
        fixture = PolicySchemaTests()
        fixture.setUp()
        self.legacy = fixture.policy
        self.path = fixture.path
        self.policy = dict(self.legacy, schema_version=2,
                           generation_path="state/generation.json")

    def validate(self, policy):
        from fc_federated_policy import validate_generation_policy
        return validate_generation_policy(policy, self.path)

    def test_snapshot_and_legacy_boundary(self):
        from fc_federated_policy import validate_pinned_policy
        result = self.validate(self.policy)
        self.assertEqual(result, self.policy)
        result["binding"]["publish"].clear()
        result["contract"]["object_id"] = "changed"
        result["generation_path"] = "changed"
        self.assertEqual(len(self.policy["binding"]["publish"]), 1)
        self.assertEqual(self.policy["contract"]["object_id"], "test.object")
        self.assertEqual(self.policy["generation_path"], "state/generation.json")
        self.assertEqual(validate_pinned_policy(self.legacy, self.path), self.legacy)
        with self.assertRaises(ValueError):
            self.validate(self.legacy)
        with self.assertRaises(ValueError):
            validate_pinned_policy(self.policy, self.path)

    def test_schema_and_version(self):
        for key in self.policy:
            candidate = dict(self.policy)
            del candidate[key]
            with self.assertRaises(ValueError):
                self.validate(candidate)
        for candidate in (None, [], dict(self.policy, extra=True)):
            with self.assertRaises(ValueError):
                self.validate(candidate)
        for version in (True, False, 0, 1, 3, 2.0, "2", None):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, schema_version=version))

    def test_paths(self):
        for path in ("", "/absolute", "a//b", "a/../b", "a/./b", "a/",
                     "a\\b", "a\x00b", "a\x7fb", 1, [], None):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, generation_path=path))
        for other in (self.path, self.policy["fence_path"], self.policy["object_path"]):
            for path in (other, other+"/child", other.split("/")[0]):
                with self.assertRaises(ValueError):
                    self.validate(dict(self.policy, generation_path=path))
        candidate = dict(self.policy, generation_path="state/fence.json.backup")
        self.assertEqual(self.validate(candidate), candidate)

    def test_inherited_authority_checks(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY"):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, contract=dict(self.policy["contract"], strategy=strategy)))
        for binding in (dict(self.policy["binding"], object_id="other"),
                        dict(self.policy["binding"], authority="other"),
                        dict(self.policy["binding"], publish=[HUB, HUB]),
                        dict(self.policy["binding"], transfer=[HUB+"-D"])):
            with self.assertRaises(ValueError):
                self.validate(dict(self.policy, binding=binding))


if __name__ == "__main__":
    unittest.main()
