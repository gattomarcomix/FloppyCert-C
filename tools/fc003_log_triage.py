#!/usr/bin/env python3
"""FC003: classify a verified R3 build log without exposing private source.

This module only extracts a bounded diagnostic category. It never certifies,
automatically assigns ownership or publishes log lines.
"""
import re

CATEGORIES = (
    ("COMPILER_ERROR", re.compile(r"(?m)^.{0,400}:(?:[0-9]+:)?[0-9]+: (?:fatal )?error: ")),
    ("LINKER_ERROR", re.compile(r"(?m)^(?:/usr/bin/ld:|collect2: error:|ld: error:)")),
    ("MAKE_ERROR", re.compile(r"(?m)^make(?:\[[0-9]+\])?: \*\*\*")),
)


def classify(log, *, expected_sha, actual_sha):
    import io
    if not isinstance(log, str):
        return {"status": "HOLD_INVALID_LOG", "category": None}
    return classify_lines(io.StringIO(log), expected_sha=expected_sha, actual_sha=actual_sha)


def classify_lines(lines, *, expected_sha, actual_sha):
    """Classify a streamed log while preserving global category priority."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        raise ValueError("BLOCKED_INVALID_EXPECTED_SHA")
    if actual_sha != expected_sha:
        return {"status": "HOLD_SHA_MISMATCH", "category": None}
    found = set()
    nonempty = False
    for line in lines:
        if not isinstance(line, str):
            return {"status": "HOLD_INVALID_LOG", "category": None}
        nonempty = nonempty or bool(line.strip())
        for category, pattern in CATEGORIES:
            if category not in found and pattern.search(line):
                found.add(category)
    if not nonempty:
        return {"status": "HOLD_MISSING_LOG", "category": None}
    for category, _ in CATEGORIES:
        if category in found:
            return {"status": "DIAGNOSTIC_FOUND", "category": category}
    return {"status": "HOLD_NO_VERIFIED_DIAGNOSTIC", "category": None}
