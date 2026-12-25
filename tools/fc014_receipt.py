"""Validate downloaded FC014 evidence against independently verified run metadata."""
import json
from pathlib import Path
from fc013_coverage_validator import sha256_file, validate


def verify(root: Path, sha: str, request_id: str, run: dict):
    if not request_id or run["status"] != "completed" or run["conclusion"] != "success":
        raise ValueError("Nonterminal or unsuccessful FC014 request")
    receipt = json.loads((root / "run-evidence.json").read_text())
    if run.get("event") not in ("issue_comment", "workflow_dispatch"):
        raise ValueError("FC014 must be triggered by FC008 issue_comment or explicit workflow_dispatch")
    expected = dict(schema="fc014-run-evidence/v1", candidate_sha=sha,
                    request_id=request_id, event=run["event"],
                    repository=run["repository"], infrastructure_sha=run["head_sha"],
                    run_id=str(run["id"]), run_attempt=str(run["run_attempt"]))
    if any(receipt.get(k) != v for k, v in expected.items()):
        raise ValueError("FC014 run identity mismatch")
    if set(receipt["report_sha256"]) != {"functional", "san"}:
        raise ValueError("FC014 report matrix mismatch")
    for suite in ("functional", "san"):
        path = root / f"{suite}-report.json"
        if sha256_file(path) != receipt["report_sha256"][suite]:
            raise ValueError("FC014 report hash mismatch")
        report = validate(root / "manifest.json", root / f"{suite}.json", sha)
        report["suite"] = suite
        if report["overall_status"] != "PASS" or report != json.loads(path.read_text()):
            raise ValueError("FC013 revalidation failed")
    return receipt


def reconcile(root: Path, request: dict, run: dict):
    """Build a FULL gate receipt; never promote an existing CERT verdict."""
    sha = request["sha"]
    request_id = request["request_id"]
    evidence = verify(root, sha, request_id, run)
    return dict(schema="fc014-gate-receipt/v1", request_id=request_id,
                sha=sha, requester=request["requester"], branch=request["branch"],
                gate="FULL", state="PASS", evidence=evidence)


def persist(root: Path, registry: Path, request: dict, run: dict):
    """Create an immutable gate receipt; identical replay is idempotent."""
    import re
    import os
    import tempfile
    receipt = reconcile(root, request, run)
    request_id = receipt["request_id"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", request_id):
        raise ValueError("Invalid request ID")
    registry.mkdir(parents=True, exist_ok=True)
    target = registry / (request_id + ".json")
    payload = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    fd, temporary = tempfile.mkstemp(dir=registry)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, target)
        except FileExistsError:
            if target.read_bytes() != payload:
                raise ValueError("Conflicting immutable FULL receipt")
    finally:
        os.unlink(temporary)
    return target


def main(argv):
    """Reconcile a downloaded artifact using trusted request and run JSON."""
    if len(argv) != 5:
        raise SystemExit("usage: fc014_receipt.py REPORTS REGISTRY REQUEST_JSON RUN_JSON")
    root, registry, request_path, run_path = map(Path, argv[1:])
    target = persist(root, registry, json.loads(request_path.read_text()),
                     json.loads(run_path.read_text()))
    print(target)


if __name__ == "__main__":
    import sys
    main(sys.argv)


def classify_terminal_run(run: dict):
    """Fail closed: only a successful terminal run may enter PASS reconciliation."""
    if run.get("status") != "completed":
        return "PENDING"
    conclusion = run.get("conclusion")
    return {"success": "VERIFY_REQUIRED", "failure": "FAIL",
            "cancelled": "CERT_CANCELLED", "timed_out": "CERT_TIMEOUT"}.get(
                conclusion, "CERT_UNKNOWN_FAIL")
