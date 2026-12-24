"""Validate downloaded FC014 evidence against independently verified run metadata."""
import json
from pathlib import Path
from fc013_coverage_validator import sha256_file, validate


def verify(root: Path, sha: str, request_id: str, run: dict):
    if not request_id or run["status"] != "completed" or run["conclusion"] != "success":
        raise ValueError("Nonterminal or unsuccessful FC014 request")
    receipt = json.loads((root / "run-evidence.json").read_text())
    expected = dict(schema="fc014-run-evidence/v1", candidate_sha=sha,
                    request_id=request_id, event="workflow_dispatch",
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
