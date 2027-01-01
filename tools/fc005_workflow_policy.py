#!/usr/bin/env python3
"""FC005: fail-closed, dependency-free workflow trigger policy check."""
from pathlib import Path
import re
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1] / ".github" / "workflows"
PROFILE_PATH = ROOT.parents[1] / "config" / "fc005_node_profiles.json"

def load_profile(repository):
    prefix = "gattomarcomix/"
    if repository not in {prefix + "FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}:
        raise ValueError("FC005_UNKNOWN_NODE")
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    if data["schema_version"] != 1:
        raise ValueError("FC005_UNKNOWN_PROFILE_SCHEMA")
    return data["profiles"][repository[len(prefix):]]

def check_scheduler_dispatch(source, repository):
    """Require one explicit local dispatch in each wake workflow."""
    commands = re.findall(r"(?m)^\s*run:[ \t]*(gh workflow run[^\n]*)$", source)
    targets = ['"$GITHUB_REPOSITORY"']
    if repository:
        targets.append(repository)
    allowed = {"gh workflow run floppycert-federated-poller.yml --repo " + target + " --ref main"
               for target in targets}
    if len(commands) != 1 or commands[0].strip() not in allowed:
        raise ValueError("FC005_SCHEDULER_DISPATCH_DRIFT")


def check(repository=None, root=None, profile=None):
    repository = repository or os.environ.get("GITHUB_REPOSITORY")
    profile = load_profile(repository) if profile is None else profile
    root = ROOT if root is None else root
    SCHEDULED = set(profile["scheduled"])
    FC008_ONLY = set(profile["fc008_only"])
    PUSH_ALLOWED = set(profile["push_allowed"])
    MANUAL_ONLY = set(profile["manual_only"])
    SCHEDULE_DISPATCH = set(profile["schedule_dispatch"])
    SURVEILLANCE = set(profile["surveillance"])
    PUSH_ONLY = set(profile["push_only"])
    RECEIPT_ONLY = set(profile.get("receipt_only", []))
    R3 = profile["r3"]
    EXPECTED_CRON = profile["cron"]
    EXPECTED = SCHEDULED | FC008_ONLY | PUSH_ALLOWED | MANUAL_ONLY | SCHEDULE_DISPATCH | SURVEILLANCE | PUSH_ONLY | RECEIPT_ONLY | {R3}
    scoped_push = PUSH_ALLOWED | (SCHEDULED if profile["scheduled_push"] else set()) | (FC008_ONLY if profile["scoped_fc008_push"] else set())
    files = {p.name: p for p in root.glob("*.yml")}
    if set(files) != EXPECTED:
        raise ValueError("FC005_WORKFLOW_INVENTORY_DRIFT:" + json.dumps(
            {"extra": sorted(set(files) - EXPECTED), "missing": sorted(EXPECTED - set(files))},
            sort_keys=True))
    for name, path in sorted(files.items()):
        source = path.read_text(encoding="utf-8")
        if name.startswith("floppycert-poller-sched-"):
            check_scheduler_dispatch(source, repository)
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
        required = (({"issue_comment", "schedule", "workflow_dispatch"} | ({"push"} if profile["scheduled_push"] else set())) if name in SCHEDULED else
                    {"issue_comment", "push"} if name in FC008_ONLY else
                    {"push", "workflow_dispatch"} if name in PUSH_ALLOWED else
                    {"workflow_dispatch", "repository_dispatch"} if name == R3 else
                    {"schedule", "workflow_dispatch", "workflow_run"} if name in SURVEILLANCE else
                    {"schedule", "workflow_dispatch"} if name in SCHEDULE_DISPATCH else
                    {"workflow_run"} if name in RECEIPT_ONLY else
                    {"push"} if name in PUSH_ONLY else
                    {"workflow_dispatch"})
        if triggers != required:
            raise ValueError("FC005_UNEXPECTED_TRIGGER:" + name)
        if name in scoped_push and not re.search(
            r"(?m)^  push:\s*\n    branches: \[main\]\s*\n    paths:(?:\s*$|[ \t]+\[[^\n]+\][ \t]*$)", source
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
                and f"github.repository == '{profile['fc008_repository']}'" in source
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
