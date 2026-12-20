#!/usr/bin/env python3
"""Verify public GitHub Actions run metadata against FloppyCert evidence.

This is a live API cross-check, not a cryptographic attestation.
"""
import json
import os
import re
import urllib.request

from floppycert_evidence import validate

REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def check_run(report, repository, run, expected_workflow_path):
    validate(report)
    if not REPOSITORY.fullmatch(repository):
        raise ValueError("invalid repository")
    if (not isinstance(expected_workflow_path, str)
            or not expected_workflow_path.startswith(".github/workflows/")
            or not expected_workflow_path.endswith((".yml", ".yaml"))
            or ".." in expected_workflow_path.split("/")):
        raise ValueError("invalid workflow path")
    if run.get("path") != expected_workflow_path:
        raise ValueError("workflow path mismatch")
    if not isinstance(run.get("workflow_id"), int) or run["workflow_id"] <= 0:
        raise ValueError("invalid repository")
    if not isinstance(run, dict):
        raise ValueError("invalid run metadata")
    if str(run.get("id")) != report["run_id"]:
        raise ValueError("run ID mismatch")
    if run.get("head_sha") != report["workflow_sha"]:
        raise ValueError("commit mismatch")
    if run.get("status") != "completed":
        raise ValueError("run not completed")
    if run.get("conclusion") not in ("success", "failure"):
        raise ValueError("unsupported run conclusion")
    expected = "PASS" if run["conclusion"] == "success" else "FAIL"
    if report["result"] != expected:
        raise ValueError("reported outcome disagrees with GitHub")
    repo = run.get("repository")
    if not isinstance(repo, dict) or repo.get("full_name") != repository:
        raise ValueError("repository mismatch")
    if run.get("event") not in ("push", "workflow_dispatch"):
        raise ValueError("unexpected event")
    return True


def fetch_run(repository, run_id):
    if not REPOSITORY.fullmatch(repository) or not re.fullmatch(r"[1-9][0-9]*", str(run_id)):
        raise ValueError("invalid API request")
    url = f"https://api.github.com/repos/{repository}/actions/runs/{run_id}"
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "FloppyCert-public-verifier/1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def verify_live(report, repository, expected_workflow_path):
    return check_run(report, repository, fetch_run(repository, report["run_id"]), expected_workflow_path)
