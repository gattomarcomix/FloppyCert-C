#!/usr/bin/env python3
"""FC003: classify a verified R3 build log without exposing private source.

This module only extracts a bounded diagnostic category. It never certifies,
automatically assigns ownership or publishes log lines.
"""
import re

MAX_BYTES = 2_000_000
CATEGORIES = (
    ("COMPILER_ERROR", re.compile(r"(?m)^.{0,400}:(?:[0-9]+:)?[0-9]+: (?:fatal )?error: ")),
    ("LINKER_ERROR", re.compile(r"(?m)^(?:/usr/bin/ld:|collect2: error:|ld: error:)")),
    ("MAKE_ERROR", re.compile(r"(?m)^make(?:\[[0-9]+\])?: \*\*\*")),
)


def classify(log, *, expected_sha, actual_sha):
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise ValueError("BLOCKED_INVALID_EXPECTED_SHA")
    if actual_sha != expected_sha:
        return {"status": "HOLD_SHA_MISMATCH", "category": None}
    if not isinstance(log, str) or len(log.encode("utf-8")) > MAX_BYTES:
        return {"status": "HOLD_INVALID_LOG", "category": None}
    if not log.strip():
        return {"status": "HOLD_MISSING_LOG", "category": None}
    for category, pattern in CATEGORIES:
        if pattern.search(log):
            return {"status": "DIAGNOSTIC_FOUND", "category": category}
    return {"status": "HOLD_NO_VERIFIED_DIAGNOSTIC", "category": None}
