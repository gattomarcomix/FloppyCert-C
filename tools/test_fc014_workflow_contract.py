#!/usr/bin/env python3
"""Guard the FC014 build configuration and canonical FC008 dispatch scope."""
from pathlib import Path
import unittest

WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "fc014-full-regression.yml"
SOURCE = WORKFLOW.read_text(encoding="utf-8")


class FC014WorkflowContractTests(unittest.TestCase):
    def test_ini_guest_api_is_enabled_for_clean_and_build_in_every_matrix_cell(self):
        self.assertIn("make clean WITH_INIH=1", SOURCE)
        self.assertIn('make -j"$(nproc)" GCC_OPT="$gcc_opt" WITH_INIH=1', SOURCE)

    def test_issue_comment_dispatch_is_scoped_to_canonical_cert_repository(self):
        self.assertIn("github.repository == 'gattomarcomix/FloppyCert-C'", SOURCE)
        self.assertIn("github.event.issue.number == 1", SOURCE)
        self.assertIn("github.event.comment.body == '/fc008 poll'", SOURCE)
        self.assertIn("github.event.comment.user.id == 94183109", SOURCE)
        self.assertIn("github.actor == github.repository_owner", SOURCE)

    def test_fc008_workflow_keeps_issue_and_push_triggers(self):
        self.assertIn("  issue_comment:", SOURCE)
        self.assertIn("  push:", SOURCE)


if __name__ == "__main__":
    unittest.main()
