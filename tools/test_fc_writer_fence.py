import unittest
from fc_writer_fence import validate_fence, next_fence, fence_matches


class FenceTests(unittest.TestCase):
    def setUp(self):
        self.initial = dict(object_id="test.object", epoch=41, writer="node-A")

    def test_transfer(self):
        current = next_fence(self.initial, "node-B")
        self.assertEqual(current, dict(object_id="test.object", epoch=42, writer="node-B"))
        self.assertFalse(fence_matches(current, self.initial, "test.object", "node-A"))
        self.assertTrue(fence_matches(current, current, "test.object", "node-B"))
        self.assertEqual(self.initial["epoch"], 41)

    def test_reacquisition(self):
        current = next_fence(self.initial, "node-A")
        self.assertEqual(current["epoch"], 42)
        self.assertFalse(fence_matches(current, self.initial, "test.object", "node-A"))
        returned = next_fence(next_fence(current, "node-B"), "node-A")
        self.assertEqual(returned["epoch"], 44)
        self.assertFalse(fence_matches(returned, current, "test.object", "node-A"))

    def test_binding(self):
        for object_id, writer in (("other", "node-A"), ("test.object", "node-B"),
                                  (None, "node-A"), ("test.object", None)):
            self.assertFalse(fence_matches(self.initial, self.initial, object_id, writer))
        for field, value in (("object_id", "other"), ("writer", "node-B"),
                             ("epoch", 40), ("epoch", 42)):
            claimed = dict(self.initial, **{field: value})
            self.assertFalse(fence_matches(self.initial, claimed, "test.object", "node-A"))

    def test_invalid_states(self):
        invalid = [None, [], {}, dict(self.initial, extra=True)]
        for field, values in (("epoch", (-1, True, 1.0, "41", None)),
                              ("writer", ("", "a/b", None, "a"*129)),
                              ("object_id", ("", "a/b", None, "a"*129))):
            invalid.extend(dict(self.initial, **{field: value}) for value in values)
        for state in invalid:
            with self.subTest(state=state):
                with self.assertRaises(ValueError):
                    validate_fence(state)
                self.assertFalse(fence_matches(state, self.initial, "test.object", "node-A"))
                self.assertFalse(fence_matches(self.initial, state, "test.object", "node-A"))
                with self.assertRaises(ValueError):
                    next_fence(state, "node-B")

    def test_invalid_new_writer(self):
        for writer in ("", None, True, "a/b", "a"*129):
            with self.assertRaises(ValueError):
                next_fence(self.initial, writer)

    def test_large_epoch_and_copy(self):
        state = dict(self.initial, epoch=2**64-1)
        self.assertEqual(next_fence(state, "node-B")["epoch"], 2**64)
        copy = validate_fence(state)
        copy["epoch"] = 0
        self.assertEqual(state["epoch"], 2**64-1)


    def test_federated_identities(self):
        from fc_federated_identity import FLEET, HUB
        for writer in FLEET:
            current = next_fence(self.initial, writer)
            self.assertEqual(current["epoch"], 42)
            self.assertEqual(validate_fence(current), current)
            for claimant in FLEET:
                self.assertEqual(fence_matches(current, current, "test.object",
                                               claimant), claimant == writer)
            for recipient in FLEET:
                successor = next_fence(current, recipient)
                self.assertEqual(successor["epoch"], 43)
                self.assertEqual(successor["writer"], recipient)
                self.assertFalse(fence_matches(successor, current,
                                               "test.object", writer))
        for invalid in (HUB+"-D", HUB.lower(), HUB+"/A", "other/FloppyCert",
                        HUB+" ", "/"+HUB):
            with self.assertRaises(ValueError):
                next_fence(self.initial, invalid)
        for object_id in FLEET:
            with self.assertRaises(ValueError):
                validate_fence(dict(self.initial, object_id=object_id))


if __name__ == "__main__":
    unittest.main()
