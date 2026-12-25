#!/usr/bin/env python3
"""FC005: fail-closed, dependency-free workflow trigger policy check."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1] / ".github" / "workflows"
SCHEDULED = {"floppycert-federated-poller.yml"}
FC008_ONLY = {"fc014-full-regression.yml"}
EXPECTED_CRON = "4-59/5 * * * *"
PUSH_ALLOWED = {
    "fc001-deduplication.yml",
    "ci-c032-full-gates.yml",
    "ci-c033-full-gates.yml",
    "github-evidence-verifier.yml",
    "package-library-test.yml",
    "package-v2-test.yml",
    "public-admission-test.yml",
    "public-c-smoke.yml",
    "public-evidence-artifact.yml",
    "public-evidence-test.yml",
    "public-sanitizer-smoke.yml",
    "floppyc-perf-gate-experimental.yml",
}
MANUAL_ONLY = {
    "encrypted-multifile-prototype.yml",
    "encrypted-package-prototype.yml",
    "fc004-targeted-triage.yml",
    "floppyc-scale-synthetic.yml",
    "floppyc-san-gate-experimental.yml",
    "independent-evidence-consumer.yml",
    "runner-diagnostic.yml",
}
R3 = "floppyc-private-pilot.yml"
SCHEDULE_DISPATCH = {f"floppycert-poller-sched-{i:02d}.yml" for i in range(12)} | {"floppycert-poller-sched-b.yml", "floppycert-poller-sched-c.yml"}
MANUAL_ONLY |= {"fc013-coverage-validator.yml", "fc011-devtest.yml"}
EXPECTED = SCHEDULED | FC008_ONLY | PUSH_ALLOWED | MANUAL_ONLY | SCHEDULE_DISPATCH | {R3}


def check():
    files = {p.name: p for p in ROOT.glob("*.yml")}
    if set(files) != EXPECTED:
        raise ValueError("FC005_WORKFLOW_INVENTORY_DRIFT")
    for name, path in sorted(files.items()):
        source = path.read_text(encoding="utf-8")
        if not re.search(r"(?m)^on:\s*$", source):
            raise ValueError("FC005_MISSING_TRIGGER:" + name)
        # Inspect only the top-level on block; unknown events must not disappear.
        block = re.search(r"(?m)^on:[ \t]*\n((?:[ \t]+[^\n]*\n|[ \t]*\n|#[^\n]*\n)*)", source + "\n")
        if not block:
            raise ValueError("FC005_MISSING_TRIGGER:" + name)
        triggers = set()
        for line in block.group(1).splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.startswith("  ") and not line.startswith("   "):
                match = re.fullmatch(r"  ([a-z_]+):[ \t]*(?:#.*)?", line)
                if not match or match.group(1) in triggers:
                    raise ValueError("FC005_UNSUPPORTED_TRIGGER_SYNTAX:" + name)
                triggers.add(match.group(1))
            elif not line.startswith("    "):
                raise ValueError("FC005_UNSUPPORTED_TRIGGER_SYNTAX:" + name)
        required = ({"issue_comment", "schedule", "workflow_dispatch", "push"} if name in SCHEDULED else
                    {"issue_comment", "push"} if name in FC008_ONLY else
                    {"push", "workflow_dispatch"} if name in PUSH_ALLOWED else
                    {"workflow_dispatch", "repository_dispatch"} if name == R3 else
                    {"schedule", "workflow_dispatch"} if name in SCHEDULE_DISPATCH else
                    {"workflow_dispatch"})
        if triggers != required:
            raise ValueError("FC005_UNEXPECTED_TRIGGER:" + name)
        if name in PUSH_ALLOWED | SCHEDULED | FC008_ONLY and not re.search(
            r"(?m)^  push:\s*\n    branches: \[main\]\s*\n    paths:\s*$", source
        ):
            raise ValueError("FC005_UNSCOPED_PUSH:" + name)
        if name in SCHEDULED:
            if "  issue_comment:\n    types: [created]\n" not in source or "    if: >-\n      github.event_name != 'issue_comment' || (!github.event.issue.pull_request && github.event.issue.number == 1 && github.event.comment.user.id == 94183109 && github.actor == github.repository_owner && github.event.comment.body == '/fc008 poll')\n    concurrency:" not in source:
                raise ValueError("FC005_FC008_GUARD_DRIFT:" + name)
            crons = re.findall(r"(?m)^    - cron: '([^']+)'[ \\t]*$", source)
            if crons != [EXPECTED_CRON]:
                raise ValueError("FC005_SCHEDULE_DRIFT:" + name)
        if name in FC008_ONLY:
            required_guard = (
                "  issue_comment:\n    types: [created]\n" in source
                and "!github.event.issue.pull_request" in source
                and "github.repository == 'gattomarcomix/FloppyCert-C'" in source
                and "github.event.issue.number == 1" in source
                and "github.event.comment.body == '/fc008 poll'" in source
                and "github.event.comment.user.id == 94183109" in source
                and "github.actor == github.repository_owner" in source
            )
            if not required_guard:
                raise ValueError("FC005_FC008_GUARD_DRIFT:" + name)
    return len(files)


if __name__ == "__main__":
    try:
        count = check()
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    print(f"FC005_WORKFLOW_POLICY_PASS count={count}")
