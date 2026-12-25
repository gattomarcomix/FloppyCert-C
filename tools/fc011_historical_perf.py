"""FC011 historical PERF evidence identity checks. No promotion authority."""
import re
import hashlib

SHA = re.compile(r"[0-9a-f]{40}")

def verify_perf_identity(request, run, gate, repository, gate_bytes, expected_digest):
    """Validate identity and declared gate outcome, not the underlying measurements."""
    sha, parent = request.get("sha"), request.get("parent_sha")
    if not all(isinstance(x, str) and SHA.fullmatch(x) for x in (sha, parent)):
        raise ValueError("missing exact candidate or parent")
    rid = run.get("id")
    if (type(rid) is not int or rid <= 0 or run.get("status") != "completed"
            or run.get("head_branch") != "main"
            or run.get("path") != ".github/workflows/floppyc-perf-gate-experimental.yml"
            or run.get("display_title") not in ("PERF SHA " + sha, "Paired PERF request " + sha)
            or (run.get("repository") or {}).get("full_name") != repository):
        raise ValueError("run identity mismatch")
    if hashlib.sha256(gate_bytes).hexdigest() != expected_digest:
        raise ValueError("gate digest mismatch")
    import json
    if json.loads(gate_bytes) != gate:
        raise ValueError("gate bytes mismatch")
    if (gate.get("schema") != "paired-perf-gate/v1" or gate.get("candidate_sha") != sha
            or gate.get("parent_sha") != parent or str(gate.get("workflow_run_id")) != str(rid)
            or gate.get("workflow_run_url") != "https://github.com/" + repository + "/actions/runs/" + str(rid)):
        raise ValueError("gate identity mismatch")
    paired = gate["paired_perf"]
    for key, expected in (("workloads", 9), ("modes", 4), ("cells", 36), ("warmups", 1),
                          ("measured_runs", 5), ("threshold_pct", 5.0),
                          ("aa_control_required", True), ("minimum_batch_duration_s", 1.0)):
        if paired.get(key) != expected:
            raise ValueError("gate contract mismatch: " + key)
    if gate.get("overall_status") != "PASS" or run.get("conclusion") != "success":
        raise ValueError("not a successful gate")
    if gate["unit_tests"].get("rc") != 0 or gate["unit_tests"].get("status") != "PASS" or paired.get("status") != "PASS":
        raise ValueError("gate status mismatch")
    for key in ("rc", "parent_build_rc", "parent_perf_rc", "candidate_build_rc", "candidate_perf_rc"):
        if type(paired.get(key)) is not int or paired[key] != 0:
            raise ValueError("gate execution failed: " + key)
    return {"run_id": rid, "candidate_sha": sha, "parent_sha": parent,
            "gate_sha256": expected_digest, "evidence_state": "IDENTITY_VERIFIED",
            "certification": "NOT_ESTABLISHED"}


def manifest_digest(manifest_bytes, candidate_sha, run_id, filename="GATE.json"):
    """Extract one exact evidence digest; caller must pin manifest provenance."""
    if not isinstance(candidate_sha, str) or not SHA.fullmatch(candidate_sha):
        raise ValueError("invalid candidate")
    if type(run_id) is not int or run_id <= 0:
        raise ValueError("invalid run")
    if filename not in ("GATE.json", "metadata.json", "parent.json", "candidate.json",
                        "aa.json", "perf-report.json", "perf-deltas.csv"):
        raise ValueError("unsupported evidence file")
    target = f"verification/perf/{candidate_sha}/run-{run_id}/{filename}"
    if not isinstance(manifest_bytes, bytes) or len(manifest_bytes) > 1024*1024:
        raise ValueError("invalid manifest size")
    entries = {}
    for line in manifest_bytes.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise ValueError("malformed manifest")
        digest, path = match.groups()
        if path in entries or path.startswith("/") or any(x in ("", ".", "..") for x in path.split("/")):
            raise ValueError("ambiguous manifest path")
        entries[path] = digest
    if target not in entries:
        raise ValueError("missing evidence digest")
    return entries[target]
