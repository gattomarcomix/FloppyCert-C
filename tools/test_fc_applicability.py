"""Offline regression tests for gate applicability."""
import unittest
from unittest.mock import patch
import fc_applicability as app

class ApplicabilityTests(unittest.TestCase):
    def test_own(self):
        with patch.object(app, "api", side_effect=AssertionError("unexpected API")):
            self.assertEqual(app.applicability("token", "a", "a"), "OWN")

    def test_genealogy(self):
        for status, expected in (("ahead", "RECEIVED"), ("identical", "RECEIVED"),
                                 ("behind", "NOT_RECEIVED"), ("diverged", "NOT_RECEIVED"),
                                 ("invalid", "UNKNOWN"), (None, "UNKNOWN")):
            with self.subTest(status=status), patch.object(app, "api", return_value={"status": status}):
                self.assertEqual(app.applicability("token", "b", "a"), expected)

    def test_api_failure(self):
        with patch.object(app, "api", side_effect=OSError("unavailable")):
            self.assertEqual(app.applicability("token", "b", "a"), "UNKNOWN")

    def test_positive_ihr_during_outage(self):
        ready = [{"event": "RECONCILIATION_READY", "source_commit": "a", "id": "event"}]
        ack = [{"event": "RECONCILIATION_ACK", "id": "event", "recipient": "LINE-1"}]
        with patch.object(app, "api", side_effect=OSError("unavailable")):
            self.assertEqual(app.applicability("token", "b", "a", ack, ready, "LINE-1"), "RECEIVED")
            self.assertEqual(app.applicability("token", "b", "a", ack, ready, "LINE-2"), "UNKNOWN")

    def test_hold_policy(self):
        for result in ("OWN", "RECEIVED", "NOT_RECEIVED", "UNKNOWN"):
            self.assertEqual(app.should_block(result), result in ("OWN", "RECEIVED"))

if __name__ == "__main__":
    unittest.main()
