#!/usr/bin/env python3
"""Acceptance matrix for FC013."""
import hashlib
import json
import tempfile
from pathlib import Path

from fc013_coverage_validator import validate

SHA = "a" * 40
TESTS = [f"t{i:03d}" for i in range(12)]


def manifest_bytes():
    return (json.dumps({"schema": "full-coverage-manifest/v1", "tests": TESTS}, indent=2) + "\n").encode()


def evidence(results_for):
    raw = manifest_bytes()
    return {
        "candidate_sha": SHA,
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "configurations": {
            name: {
                "configuration": name,
                "results": results_for(name),
                "summary": {
                    "pass": sum(1 for r in results_for(name) if r["status"] == "PASS"),
                    "fail": sum(1 for r in results_for(name) if r["status"] == "FAIL"),
                    "timeout": sum(1 for r in results_for(name) if r["status"] == "TIMEOUT"),
                },
            }
            for name in ("linear-off", "linear-on", "bytecode-off", "bytecode-on")
        },
    }


def run(name, ev):
    with tempfile.TemporaryDirectory() as d:
        m = Path(d) / "manifest.json"
        e = Path(d) / "evidence.json"
        m.write_bytes(manifest_bytes())
        e.write_text(json.dumps(ev), encoding="utf-8")
        report = validate(m, e, SHA)
        print(f"{name}: {report['overall_status']} {report['errors']}")
        return report["overall_status"]


def full(_name):
    return [{"id": t, "status": "PASS", "diagnostic": ""} for t in TESTS]


def reduced(_name):
    return [{"id": t, "status": "PASS", "diagnostic": ""} for t in TESTS[:6]]


def single(_name):
    return [{"id": TESTS[0], "status": "PASS", "diagnostic": ""}]


assert run("authentic FULL four configs", evidence(full)) == "PASS"
assert run("reduced suite no errors", evidence(reduced)) == "FAIL"
assert run("single test per config", evidence(single)) == "FAIL"
print("FC013_ACCEPTANCE_PASS")
