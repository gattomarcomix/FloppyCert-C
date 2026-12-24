#!/usr/bin/env python3
"""FC013 — FULL coverage validator.

The expected test set comes only from the canonical manifest.
It is never hardcoded here and never derived from the submitted logs.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

CONFIGS = ("linear-off", "linear-on", "bytecode-off", "bytecode-on")
INVALIDATING = ("FAIL", "TIMEOUT", "ASAN", "UBSAN")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(manifest_path: Path, evidence_path: Path, expected_sha: str) -> dict:
    errors = []
    manifest = load_json(manifest_path)
    evidence = load_json(evidence_path)
    manifest_hash = sha256_file(manifest_path)

    if evidence.get("candidate_sha") != expected_sha:
        errors.append("SHA_MISMATCH")
    if evidence.get("manifest_sha256") != manifest_hash:
        errors.append("MANIFEST_INTEGRITY")

    expected = manifest.get("tests")
    if not isinstance(expected, list) or not expected or len(expected) != len(set(expected)):
        errors.append("CANONICAL_MANIFEST_INVALID")
        expected = []
    expected_set = set(expected)

    configs = evidence.get("configurations") or {}
    seen_payloads = []
    for name in CONFIGS:
        block = configs.get(name)
        if not isinstance(block, dict):
            errors.append(f"MISSING_CONFIG:{name}")
            continue
        results = block.get("results") or []
        ids = [r.get("id") for r in results]
        if len(ids) != len(set(ids)):
            errors.append(f"DUPLICATE:{name}")
        got = set(ids)
        missing = expected_set - got
        extra = got - expected_set
        if missing:
            errors.append(f"MISSING_TESTS:{name}:{len(missing)}")
        if extra:
            errors.append(f"EXTRANEOUS_TESTS:{name}:{len(extra)}")
        for r in results:
            status = str(r.get("status", "")).upper()
            diag = str(r.get("diagnostic", "")).upper()
            if status in ("FAIL", "TIMEOUT") or any(k in diag for k in ("ASAN", "UBSAN")):
                errors.append(f"INVALIDATING:{name}:{r.get('id')}:{status}")
        summary = block.get("summary") or {}
        counted = {
            "pass": sum(1 for r in results if str(r.get("status", "")).upper() == "PASS"),
            "fail": sum(1 for r in results if str(r.get("status", "")).upper() == "FAIL"),
            "timeout": sum(1 for r in results if str(r.get("status", "")).upper() == "TIMEOUT"),
        }
        if summary.get("pass") != counted["pass"] or summary.get("fail") != counted["fail"] or summary.get("timeout") != counted["timeout"]:
            errors.append(f"SUMMARY_MISMATCH:{name}")
        if block.get("configuration") != name:
            errors.append(f"CONFIG_IDENTITY:{name}")

    status = "PASS" if not errors else "FAIL"
    return {
        "schema": "fc013-coverage/v1",
        "candidate_sha": expected_sha,
        "manifest_sha256": manifest_hash,
        "expected_tests": len(expected),
        "overall_status": status,
        "errors": errors,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: fc013_coverage_validator.py MANIFEST EVIDENCE SHA", file=sys.stderr)
        return 2
    report = validate(Path(argv[1]), Path(argv[2]), argv[3])
    print(json.dumps(report, indent=2))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
