"""Offline purge recovery and identity regressions."""
import unittest
from unittest.mock import patch
import fc_ihr_fanout as ihr

SHA = "a" * 40
PATH = "outbox/LINE-1/event.json"


class PurgeTests(unittest.TestCase):
    def test_changed_blob_not_deleted(self):
        with patch.object(ihr, "api", return_value={"sha": "b" * 40}) as api:
            with self.assertRaisesRegex(RuntimeError, "IHR_PURGE_FILE_CHANGED"):
                ihr.delete_file("fake", PATH, SHA)
            self.assertEqual(api.call_count, 1)

    def test_resume_after_interruption(self):
        journal = {"id": "event", "paths": [PATH], "expected_shas": {PATH: SHA}}
        consumed = set()
        with patch.object(ihr, "get_json", return_value=journal), \
             patch.object(ihr, "save_consumed") as save, \
             patch.object(ihr, "delete_file", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                ihr.resume_purge("fake", consumed)
            save.assert_called_once_with("fake", {"event"})
        with patch.object(ihr, "get_json", return_value=journal), \
             patch.object(ihr, "save_consumed"), \
             patch.object(ihr, "delete_file") as delete:
            ihr.resume_purge("fake", consumed)
            self.assertEqual(delete.call_args_list[0].args, ("fake", PATH, SHA))
            self.assertEqual(delete.call_args_list[1].args, ("fake", ihr.PURGE_PATH))

    def test_missing_sha_map_rejected(self):
        with patch.object(ihr, "get_json", return_value={"id": "event", "paths": [PATH]}), \
             patch.object(ihr, "delete_file") as delete:
            with self.assertRaisesRegex(RuntimeError, "IHR_INVALID_PURGE_SHA_MAP"):
                ihr.resume_purge("fake", set())
            delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
