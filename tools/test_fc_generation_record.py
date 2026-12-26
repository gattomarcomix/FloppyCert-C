import unittest
from fc_generation_record import validate_generation_record, compare_generation_records


class GenerationRecordTests(unittest.TestCase):
    def setUp(self):
        self.record = dict(schema_version=1, object_id="test.object",
                           generation=42, blob="a"*40)

    def test_snapshot(self):
        result = validate_generation_record(self.record, "test.object")
        self.assertEqual(result, self.record)
        result["generation"] = 0
        self.assertEqual(self.record["generation"], 42)

    def test_schema(self):
        for key in self.record:
            record = dict(self.record)
            del record[key]
            with self.assertRaises(ValueError):
                validate_generation_record(record, "test.object")
        for record in (None, [], dict(self.record, extra=True)):
            with self.assertRaises(ValueError):
                validate_generation_record(record, "test.object")
        for version in (True, 0, 2, "1", 1.0):
            with self.assertRaises(ValueError):
                validate_generation_record(dict(self.record, schema_version=version), "test.object")

    def test_identity(self):
        for value in ("other", "", "../object", True, None):
            with self.assertRaises(ValueError):
                validate_generation_record(dict(self.record, object_id=value), "test.object")
            with self.assertRaises(ValueError):
                validate_generation_record(self.record, value)

    def test_generation_and_blob(self):
        for value in (-1, True, 1.0, "42", None):
            with self.assertRaises(ValueError):
                validate_generation_record(dict(self.record, generation=value), "test.object")
        for value in ("a"*39, "a"*41, "A"*40, "g"*40, None, 42):
            with self.assertRaises(ValueError):
                validate_generation_record(dict(self.record, blob=value), "test.object")
        for value in (0, 2**64, 2**256):
            self.assertEqual(validate_generation_record(
                dict(self.record, generation=value), "test.object")["generation"], value)

    def test_decisions(self):
        for generation, same, expected in (
                (41, True, "ROLLBACK"), (41, False, "ROLLBACK"),
                (42, True, "UNCHANGED"), (42, False, "CONFLICT"),
                (43, True, "ADVANCE"), (43, False, "ADVANCE"),
                (2**256, True, "ADVANCE"), (2**256, False, "ADVANCE")):
            candidate = dict(self.record, generation=generation,
                             blob="a"*40 if same else "b"*40)
            self.assertEqual(compare_generation_records(
                self.record, candidate, "test.object"), expected)
        for previous, candidate in (({}, self.record), (self.record, {})):
            with self.assertRaises(ValueError):
                compare_generation_records(previous, candidate, "test.object")


class PinnedGenerationTests(unittest.TestCase):
    def invoke(self, *, raw=None, record=None, race=False, **overrides):
        import json
        from unittest.mock import Mock
        from fc_blob_identity import git_blob_sha
        from fc_generation_record import read_pinned_generation
        from test_fc_fenced_publication import FakeRepository
        repo = FakeRepository()
        expected = dict(schema_version=1, object_id="test.object",
                        generation=42, blob=git_blob_sha(repo.raw))
        repo.fence_raw = raw if raw is not None else json.dumps(
            expected if record is None else record).encode()
        def read_blob(repository, oid):
            if race:
                repo.head = "2"*40
            return repo.fence_raw
        args = dict(expected_head="1"*40, generation_path="fence.json",
                    object_path="object.bin", object_id="test.object",
                    read=Mock(wraps=repo.read), read_blob=Mock(side_effect=read_blob))
        args.update(overrides)
        return read_pinned_generation(**args), args, repo, expected

    def test_exact_record(self):
        from fc_blob_identity import git_blob_sha
        from fc_federated_identity import HUB
        result, args, repo, expected = self.invoke()
        self.assertEqual(result, (expected, git_blob_sha(repo.fence_raw)))
        args["read_blob"].assert_called_once_with(HUB, git_blob_sha(repo.fence_raw))
        self.assertTrue(all(c.args[0] == HUB for c in args["read"].call_args_list))

    def test_stale_missing_and_overlap(self):
        for overrides in (dict(expected_head="9"*40), dict(expected_head="bad"),
                          dict(generation_path="missing.json"),
                          dict(generation_path="object.bin"),
                          dict(generation_path="object.bin/child"),
                          dict(object_path="fence.json/child")):
            result, args, _, _ = self.invoke(**overrides)
            self.assertIsNone(result)
            args["read_blob"].assert_not_called()
        for overrides in (dict(object_path="missing.json"), dict(race=True)):
            result, args, _, _ = self.invoke(**overrides)
            self.assertIsNone(result)
            args["read_blob"].assert_called_once()

    def test_invalid_records(self):
        from fc_blob_identity import git_blob_sha
        valid = dict(schema_version=1, object_id="test.object",
                     generation=42, blob=git_blob_sha(b"old"))
        for record in (dict(valid, object_id="other"), dict(valid, blob="a"*40),
                       dict(valid, generation=-1), {}):
            self.assertIsNone(self.invoke(record=record)[0])
        for raw in (b"bad json", b'{"generation":1,"generation":2}', b"[]"):
            self.assertIsNone(self.invoke(raw=raw)[0])

    def test_blob_and_transport_failures(self):
        from unittest.mock import Mock
        for raw in (b"altered", None, "text"):
            self.assertIsNone(self.invoke(read_blob=Mock(return_value=raw))[0])
        for key in ("read", "read_blob"):
            for error in (OSError("transport"), RuntimeError("unavailable")):
                self.assertIsNone(self.invoke(**{key: Mock(side_effect=error)})[0])


if __name__ == "__main__":
    unittest.main()
