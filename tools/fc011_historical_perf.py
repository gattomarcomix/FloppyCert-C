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


def verify_publication_identity(commit, repository, candidate_sha, run_id):
    """Check publication metadata; not proof of runner authorship or certification."""
    if not isinstance(candidate_sha, str) or not SHA.fullmatch(candidate_sha):
        raise ValueError("invalid candidate")
    if type(run_id) is not int or run_id <= 0:
        raise ValueError("invalid run")
    revision = commit.get("sha")
    if not isinstance(revision, str) or not SHA.fullmatch(revision):
        raise ValueError("invalid publication revision")
    if commit.get("url") != f"https://api.github.com/repos/{repository}/commits/{revision}":
        raise ValueError("publication repository mismatch")
    prefix = f"verification/perf/{candidate_sha}/run-{run_id}/"
    required = {prefix + name for name in ("GATE.json", "CHANGED_FILES_SHA256.txt")}
    files = commit.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("missing publication files")
    paths = [item.get("filename") for item in files]
    if len(paths) != len(set(paths)):
        raise ValueError("duplicate publication files")
    if not required.issubset(paths):
        raise ValueError("missing publication evidence")
    if any(item.get("status") != "added" for item in files if item.get("filename") in required):
        raise ValueError("evidence was not originally added")
    return {"publication_sha": revision, "manifest_path": prefix + "CHANGED_FILES_SHA256.txt",
            "gate_path": prefix + "GATE.json", "evidence_state": "PUBLICATION_IDENTITY_ONLY"}


def acquire_publication_files(commit, repository, candidate_sha, run_id, fetch_bytes):
    """Read evidence at the pinned revision using an injected repository reader."""
    identity = verify_publication_identity(commit, repository, candidate_sha, run_id)
    revision = identity["publication_sha"]
    manifest = fetch_bytes(repository, revision, identity["manifest_path"])
    files = {}
    prefix = identity["gate_path"].rsplit("/", 1)[0] + "/"
    for name in ("GATE.json", "metadata.json", "parent.json", "candidate.json",
                 "aa.json", "perf-report.json", "perf-deltas.csv"):
        digest = manifest_digest(manifest, candidate_sha, run_id, name)
        raw = fetch_bytes(repository, revision, prefix + name)
        if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("publication digest mismatch: " + name)
        files[name] = raw
    return identity, files


def github_evidence_reader(api):
    """Adapt the FC011 authenticated API client to exact-revision byte reads."""
    import base64
    from urllib.parse import quote
    allowed = {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}

    def read(repository, revision, path):
        if repository not in allowed or not isinstance(revision, str) or not SHA.fullmatch(revision):
            raise ValueError("invalid evidence repository or revision")
        if not re.fullmatch(r"verification/perf/[0-9a-f]{40}/run-[1-9][0-9]*/[A-Za-z0-9_.-]+", path):
            raise ValueError("invalid evidence path")
        response = api("GET", f"/repos/{repository}/contents/{quote(path, safe='/')}?ref={revision}")
        if (not isinstance(response, dict) or response.get("_error") or
                response.get("type") != "file" or response.get("path") != path):
            raise ValueError("unavailable exact-revision evidence")
        size = response.get("size")
        if type(size) is not int or not 0 <= size <= 16*1024*1024:
            raise ValueError("unsupported evidence size")
        expected_blob = response.get("sha")
        if not isinstance(expected_blob, str) or not SHA.fullmatch(expected_blob):
            raise ValueError("invalid Git blob identity")
        if size > 1024*1024:
            # Contents API omits inline data for large files. Use the immutable blob.
            response = api("GET", f"/repos/{repository}/git/blobs/{expected_blob}")
            if (not isinstance(response, dict) or response.get("_error") or
                    response.get("sha") != expected_blob or response.get("size") != size):
                raise ValueError("large evidence blob identity mismatch")
        if response.get("encoding") != "base64":
            raise ValueError("unsupported evidence encoding")
        content = response.get("content")
        if not isinstance(content, str) or len(content) > 24*1024*1024:
            raise ValueError("missing or oversized evidence content")
        raw = base64.b64decode(content.replace("\n", ""), validate=True)
        if len(raw) != size:
            raise ValueError("incomplete evidence content")
        blob = hashlib.sha1(b"blob " + str(size).encode() + b"\x00" + raw).hexdigest()
        if expected_blob != blob:
            raise ValueError("Git blob identity mismatch")
        return raw
    return read


def stream_verified_blob(open_raw, repository, revision, path, expected_blob,
                         expected_size, expected_digest, sink, chunk_size=256*1024):
    """Stream an immutable raw response to a caller-owned temporary sink.
    The sink must not be published or consumed until this function succeeds.
    No application-level file size ceiling; transport limits still apply.
    """
    allowed = {"gattomarcomix/FloppyCert" + suffix for suffix in ("", "-A", "-B", "-C")}
    if repository not in allowed or not isinstance(revision, str) or not SHA.fullmatch(revision):
        raise ValueError("invalid evidence repository or revision")
    if not re.fullmatch(r"verification/perf/[0-9a-f]{40}/run-[1-9][0-9]*/[A-Za-z0-9_.-]+", path):
        raise ValueError("invalid evidence path")
    if not isinstance(expected_blob, str) or not SHA.fullmatch(expected_blob):
        raise ValueError("invalid blob identity")
    if not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        raise ValueError("invalid evidence digest")
    if type(expected_size) is not int or expected_size < 0:
        raise ValueError("invalid evidence size")
    if type(chunk_size) is not int or not 1 <= chunk_size <= 1024*1024:
        raise ValueError("invalid chunk size")
    git_hash = hashlib.sha1(b"blob " + str(expected_size).encode() + b"\x00")
    digest = hashlib.sha256()
    total = 0
    try:
        sink.seek(0)
        sink.truncate(0)
        with open_raw(repository, revision, path) as source:
            while True:
                block = source.read(chunk_size)
                if not isinstance(block, bytes):
                    raise ValueError("invalid raw evidence block")
                if not block:
                    break
                total += len(block)
                if total > expected_size:
                    raise ValueError("oversized raw evidence")
                git_hash.update(block)
                digest.update(block)
                if sink.write(block) != len(block):
                    raise IOError("incomplete evidence write")
        if total != expected_size or git_hash.hexdigest() != expected_blob or digest.hexdigest() != expected_digest:
            raise ValueError("raw evidence integrity mismatch")
        sink.seek(0)
        return total
    except Exception:
        sink.seek(0)
        sink.truncate(0)
        raise
