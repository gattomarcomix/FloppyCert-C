#!/usr/bin/env python3
"""FC002: deterministic, fail-closed R3 candidate registry.

The registry is evidence about R3 execution, never a functional certification.
No credentials, source files or private payloads are persisted.
"""
import json
import re

SHA = re.compile(r"^[0-9a-f]{40}$")
TITLE = re.compile(r"^R3 SHA ([0-9a-f]{40})$")
FINAL = {"success", "failure", "cancelled", "timed_out", "action_required",
         "neutral", "skipped", "stale"}


def registry(branches, runs):
    """Return a stable public-safe summary; ambiguous histories are held."""
    histories = {}
    for run in runs:
        match = TITLE.fullmatch(str(run.get("display_title", "")))
        if not match:
            continue
        sha = match.group(1)
        histories.setdefault(sha, []).append(run)

    result = []
    seen = set()
    for branch in sorted(branches, key=lambda b: b["name"]):
        name = branch["name"]
        sha = branch["commit"]["sha"]
        if not SHA.fullmatch(sha):
            raise ValueError("invalid candidate SHA")
        if sha in seen:
            continue
        seen.add(sha)
        matching = histories.get(sha, [])
        ids = [r.get("id") for r in matching]
        if any(type(i) is not int or i <= 0 for i in ids) or len(ids) != len(set(ids)):
            state = "HOLD_INVALID_HISTORY"
        elif not matching:
            state = "NOT_RUN"
        elif any(r.get("status") != "completed" for r in matching):
            state = "IN_PROGRESS_OR_UNKNOWN"
        elif any(r.get("conclusion") not in FINAL for r in matching):
            state = "HOLD_UNKNOWN_CONCLUSION"
        elif any(r.get("conclusion") == "success" for r in matching):
            state = "R3_SUCCESS_RECORDED"
        else:
            state = "R3_NON_SUCCESS"
        result.append({"branch": name, "sha": sha, "r3_state": state,
                       "run_ids": sorted(ids), "functional_certification": "NOT_ESTABLISHED"})
    return {"schema": "floppycert.fc002.registry.v1", "candidates": result}


def render(branches, runs):
    return json.dumps(registry(branches, runs), indent=2, sort_keys=True) + "\n"
