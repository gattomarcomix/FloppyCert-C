#!/usr/bin/env python3
"""FC003: fail-closed R3 failure triage ledger (public-safe metadata only).

This does not infer a root cause or assign an owner from a failed run.
Owners and first errors require independently verified evidence.
"""
import json
from fc002_registry import registry


def ledger(branches, runs):
    snapshot = registry(branches, runs)
    entries = []
    for item in snapshot["candidates"]:
        state = item["r3_state"]
        if state == "R3_SUCCESS_RECORDED":
            next_step = "FUNCTIONAL_GATES_PENDING"
        elif state == "NOT_RUN":
            next_step = "REQUEST_SHA_PINNED_R3"
        elif state == "IN_PROGRESS_OR_UNKNOWN":
            next_step = "WAIT_FOR_RUN"
        elif state.startswith("HOLD_"):
            next_step = "MANUAL_HISTORY_RECONCILIATION"
        else:
            next_step = "INSPECT_FIRST_BLOCKING_ERROR"
        entries.append({
            "branch": item["branch"],
            "sha": item["sha"],
            "r3_state": state,
            "run_ids": item["run_ids"],
            "next_step": next_step,
            "owner": None,
            "first_verified_error": None,
            "fix_sha": None,
            "functional_certification": "NOT_ESTABLISHED",
        })
    return {"schema": "floppycert.fc003.triage.v1", "entries": entries}


def render(branches, runs):
    return json.dumps(ledger(branches, runs), indent=2, sort_keys=True) + "\n"
