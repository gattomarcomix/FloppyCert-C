#!/usr/bin/env python3
"""FloppyCert public evidence v1: canonical, independently checkable metadata.

This is not a digital signature or proof that the runner is trustworthy.
"""
import hashlib
import json
import re

HEX64 = re.compile(r"^[0-9a-f]{64}$")
GIT_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
RUN_ID = re.compile(r"^[1-9][0-9]*$")
ALLOWED = {"schema", "package_sha256", "workflow_sha", "run_id",
           "profile", "compiler", "result"}


def create(package, workflow_sha, run_id, profile, compiler, result):
    if not isinstance(package, bytes):
        raise ValueError("package must be bytes")
    report = {
        "schema": "floppycert-public-evidence-v1",
        "package_sha256": hashlib.sha256(package).hexdigest(),
        "workflow_sha": workflow_sha,
        "run_id": str(run_id),
        "profile": profile,
        "compiler": compiler,
        "result": result,
    }
    validate(report)
    return report


def validate(report):
    if not isinstance(report, dict) or set(report) != ALLOWED:
        raise ValueError("unexpected evidence fields")
    if report["schema"] != "floppycert-public-evidence-v1":
        raise ValueError("unsupported schema")
    if not all(isinstance(report[k], str) for k in ALLOWED):
        raise ValueError("non-string evidence field")
    if not HEX64.fullmatch(report["package_sha256"]):
        raise ValueError("invalid package digest")
    if not GIT_SHA.fullmatch(report["workflow_sha"]):
        raise ValueError("invalid workflow SHA")
    if not RUN_ID.fullmatch(report["run_id"]):
        raise ValueError("invalid run ID")
    if report["profile"] != "public-demo-v1":
        raise ValueError("unsupported profile")
    if not report["compiler"] or len(report["compiler"]) > 256:
        raise ValueError("invalid compiler")
    if report["result"] not in ("PASS", "FAIL"):
        raise ValueError("invalid result")
    return True


def encode(report):
    validate(report)
    return (json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def verify(encoded, package, workflow_sha, run_id):
    if not isinstance(encoded, bytes) or len(encoded) > 4096:
        raise ValueError("invalid evidence bytes")
    report = json.loads(encoded)
    validate(report)
    if encode(report) != encoded:
        raise ValueError("noncanonical evidence")
    if (report["package_sha256"] != hashlib.sha256(package).hexdigest()
            or report["workflow_sha"] != workflow_sha
            or report["run_id"] != str(run_id)):
        raise ValueError("evidence binding mismatch")
    return report
