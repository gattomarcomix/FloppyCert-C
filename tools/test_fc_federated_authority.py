import unittest
from fc_federated_identity import FLEET
from fc_federated_authority import authorized_worker


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.contract = dict(schema_version=1, object_id="test.object",
                             authority="logical.owner", strategy="EXCLUSIVE",
                             visibility="PRIVATE", freshness_seconds=60)
        self.binding = dict(object_id="test.object", authority="logical.owner",
                            publish=[FLEET[1]], transfer=[FLEET[0]])

    def check(self, worker, operation="publish", **kw):
        args = dict(contract=self.contract, binding=self.binding,
                    authenticated_worker=worker, operation=operation,
                    policy_verified=True)
        args.update(kw)
        return authorized_worker(**args)

    def test_explicit_grants(self):
        for worker in FLEET:
            self.assertEqual(self.check(worker), worker == FLEET[1])
            self.assertEqual(self.check(worker, "transfer"), worker == FLEET[0])

    def test_unverified_policy(self):
        for value in (False, None, 1, "true", [], {}):
            self.assertFalse(self.check(FLEET[1], policy_verified=value))

    def test_binding_mismatch(self):
        for changes in (dict(object_id="other"), dict(authority="other"),
                        dict(extra=True), dict(publish=[FLEET[1]]*2),
                        dict(transfer=[FLEET[0]]*2), dict(transfer=["foreign"]),
                        dict(publish=[None]), dict(publish=FLEET[1]),
                        dict(publish=(FLEET[1],)), dict(transfer=None)):
            self.assertFalse(self.check(FLEET[1], binding=self.binding | changes))
        for key in self.binding:
            self.assertFalse(self.check(FLEET[1], binding={
                k: v for k, v in self.binding.items() if k != key}))

    def test_invalid_inputs(self):
        for value in (None, False, [], {}, "foreign"):
            self.assertFalse(self.check(value))
            self.assertFalse(self.check(FLEET[1], binding=value))
            self.assertFalse(self.check(FLEET[1], contract=value))
        for operation in (None, "", "read", "TRANSFER", [], {}):
            self.assertFalse(self.check(FLEET[1], operation))

    def test_nonexclusive_transfer(self):
        for strategy in ("AUTHORITATIVE", "MERGEABLE", "APPEND_ONLY"):
            contract = self.contract | dict(strategy=strategy)
            self.assertFalse(self.check(FLEET[0], "transfer", contract=contract))
            self.assertTrue(self.check(FLEET[1], contract=contract))


if __name__ == "__main__":
    unittest.main()
