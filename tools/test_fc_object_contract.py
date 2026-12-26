import unittest
from fc_object_contract import validate_object_contract, STRATEGIES

class ObjectContractTests(unittest.TestCase):
    def contract(self):
        return dict(schema_version=1, object_id="fc011.index",
                    strategy="AUTHORITATIVE", authority="LINE-0",
                    visibility="PRIVATE", freshness_seconds=300)

    def test_strategies_and_visibility(self):
        self.assertEqual(STRATEGIES, {"AUTHORITATIVE","MERGEABLE","APPEND_ONLY","EXCLUSIVE"})
        for strategy in STRATEGIES:
            for visibility in ("PRIVATE","PUBLIC"):
                row = dict(self.contract(), strategy=strategy, visibility=visibility)
                result = validate_object_contract(row)
                self.assertEqual(result,row)
                self.assertIsNot(result,row)

    def test_required_and_unknown_fields(self):
        for key in self.contract():
            row = self.contract()
            del row[key]
            with self.assertRaises(ValueError):
                validate_object_contract(row)
        for row in (None, [], dict(self.contract(), extra=True)):
            with self.assertRaises(ValueError):
                validate_object_contract(row)

    def test_invalid_values(self):
        for field, values in {
            "schema_version": (True, 1.0, 0, 2, "1"),
            "object_id": ("", "../index", "a"*129, None),
            "authority": ("", "LINE 0", [], "a"*129),
            "strategy": ("UNKNOWN", [], None),
            "visibility": ("public", [], None),
            "freshness_seconds": (0,-1,True,1.0,"300",None),
        }.items():
            for value in values:
                with self.subTest(field=field,value=value):
                    with self.assertRaises(ValueError):
                        validate_object_contract(dict(self.contract(), **{field:value}))

if __name__ == "__main__":
    unittest.main()
