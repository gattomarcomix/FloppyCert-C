"""Offline FC005 trigger-policy regressions."""
import tempfile
import unittest
from pathlib import Path

import fc005_workflow_policy as policy


class TriggerPolicyTests(unittest.TestCase):
    def check_fixture(self, source):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = "fixture.yml"
            (root / name).write_text(source, encoding="utf-8")
            profile = policy.load_profile("gattomarcomix/FloppyCert")
            for key in ("scheduled", "fc008_only", "push_allowed", "schedule_dispatch", "surveillance", "push_only"):
                profile[key] = []
            profile["manual_only"] = [name]
            # R3 is mandatory in production profiles; use a separate fixture.
            profile["r3"] = "r3.yml"
            (root / "r3.yml").write_text("on:\n  workflow_dispatch:\n  repository_dispatch:\njobs: {}\n", encoding="utf-8")
            return policy.check(root=root, profile=profile) - 1

    def test_all_node_profiles(self):
        for index, suffix in enumerate(("", "-A", "-B", "-C"), 1):
            with self.subTest(suffix=suffix):
                profile = policy.load_profile("gattomarcomix/FloppyCert" + suffix)
                self.assertEqual(profile["cron"], f"{index}-59/5 * * * *")
                self.assertEqual(profile["scheduled_push"], bool(suffix))

    def test_unknown_node(self):
        for identity in (None, "", "other/repo"):
            with self.assertRaisesRegex(ValueError, "FC005_UNKNOWN_NODE"):
                policy.load_profile(identity)

    def test_manual_only(self):
        self.assertEqual(self.check_fixture("on:\n  workflow_dispatch:\njobs: {}\n"), 1)

    def test_unknown_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNEXPECTED_TRIGGER"):
            self.check_fixture("on:\n  workflow_dispatch:\n  release:\njobs: {}\n")

    def test_duplicate_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNSUPPORTED_TRIGGER_SYNTAX"):
            self.check_fixture("on:\n  workflow_dispatch:\n  workflow_dispatch:\njobs: {}\n")

    def test_inline_event(self):
        with self.assertRaisesRegex(ValueError, "FC005_UNSUPPORTED_TRIGGER_SYNTAX"):
            self.check_fixture("on:\n  workflow_dispatch: {}\njobs: {}\n")

    def test_nested_key_is_not_event(self):
        self.assertEqual(self.check_fixture("on:\n  workflow_dispatch:\n    inputs:\n      release:\n        required: true\njobs: {}\n"), 1)


class SchedulerDispatchTests(unittest.TestCase):
    def test_local_dispatch(self):
        for suffix in ("", "-A", "-B", "-C"):
            repo = "gattomarcomix/FloppyCert" + suffix
            for target in (repo, '"$GITHUB_REPOSITORY"'):
                policy.check_scheduler_dispatch(
                    "        run: gh workflow run floppycert-federated-poller.yml --repo "
                    + target + " --ref main", repo)

    def test_invalid_dispatch(self):
        repo = "gattomarcomix/FloppyCert-A"
        prefix = "        run: gh workflow run floppycert-federated-poller.yml "
        valid = prefix + '--repo "$GITHUB_REPOSITORY" --ref main'
        for source in (prefix + "--ref main",
                       prefix + "--repo gattomarcomix/FloppyCert-B --ref main",
                       prefix + '--repo "$GITHUB_REPOSITORY" --ref other',
                       valid + "\n" + valid, ""):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "FC005_SCHEDULER_DISPATCH_DRIFT"):
                    policy.check_scheduler_dispatch(source, repo)


if __name__ == "__main__":
    unittest.main()
