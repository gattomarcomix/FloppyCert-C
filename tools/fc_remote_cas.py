"""Shared GitHub remote compare-and-swap publication."""
import base64
import re

SHA = re.compile(r"[0-9a-f]{40}")


def commit_file_cas(repository, branch, path, head, raw, message, execute):
    """Submit one conditional commit, without force or automatic retry.

    Caller authorizes repository, branch and path and verifies the preimage
    at head. Transport exceptions propagate: outcome may be uncertain.
    """
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository):
        raise ValueError("REMOTE_CAS_INVALID_REPOSITORY")
    if branch != "main":
        raise ValueError("REMOTE_CAS_INVALID_BRANCH")
    if not isinstance(head, str) or not SHA.fullmatch(head):
        raise ValueError("REMOTE_CAS_INVALID_HEAD")
    if not isinstance(path, str) or not path or any(p in ("", ".", "..") for p in path.split("/")) or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise ValueError("REMOTE_CAS_INVALID_PATH")
    if not isinstance(raw, bytes) or not isinstance(message, str) or not message.strip():
        raise ValueError("REMOTE_CAS_INVALID_CONTENT")
    query = """mutation($input: CreateCommitOnBranchInput!) {
      createCommitOnBranch(input: $input) { commit { oid } }
    }"""
    variables = {"input": {
        "branch": {"repositoryNameWithOwner": repository, "branchName": branch},
        "expectedHeadOid": head,
        "message": {"headline": message},
        "fileChanges": {"additions": [{"path": path, "contents": base64.b64encode(raw).decode("ascii")}]}
    }}
    result = execute(query, variables)
    if not isinstance(result, dict) or result.get("errors"):
        return None
    data = result.get("data")
    mutation = data.get("createCommitOnBranch") if isinstance(data, dict) else None
    commit = mutation.get("commit") if isinstance(mutation, dict) else None
    oid = commit.get("oid") if isinstance(commit, dict) else None
    return oid if isinstance(oid, str) and SHA.fullmatch(oid) else None


def graphql_execute(token, query, variables):
    """Authenticated single-attempt transport; never follow redirects."""
    import json
    import urllib.request
    import urllib.error
    if not isinstance(token, str) or not token or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError("REMOTE_CAS_INVALID_TOKEN")
    class RejectRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json",
                 "Accept": "application/json",
                 "User-Agent": "FloppyCert-FCE"},
        method="POST")
    try:
        with urllib.request.build_opener(RejectRedirect()).open(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError("REMOTE_CAS_OUTCOME_UNKNOWN")
            return json.load(response)
    except urllib.error.HTTPError as error:
        error.close()
        raise RuntimeError("REMOTE_CAS_OUTCOME_UNKNOWN") from None
    except (OSError, ValueError) as error:
        raise RuntimeError("REMOTE_CAS_OUTCOME_UNKNOWN") from None


def classify_commit_response(result):
    """Conservative classification: only an explicit stale-head error is a conflict."""
    if not isinstance(result, dict):
        return ("UNKNOWN", None)
    errors = result.get("errors")
    if errors:
        if (isinstance(errors, list) and len(errors) == 1
                and isinstance(errors[0], dict)
                and errors[0].get("type") == "STALE_DATA"
                and errors[0].get("path") == ["createCommitOnBranch"]
                and not result.get("data")):
            return ("CONFLICT", None)
        return ("UNKNOWN", None)
    data = result.get("data")
    mutation = data.get("createCommitOnBranch") if isinstance(data, dict) else None
    commit = mutation.get("commit") if isinstance(mutation, dict) else None
    oid = commit.get("oid") if isinstance(commit, dict) else None
    if isinstance(oid, str) and SHA.fullmatch(oid):
        return ("COMMITTED", oid)
    return ("UNKNOWN", None)


def reconcile_uncertain_write(expected_head, previous_blob, desired_blob, observed_head, observed_blob):
    """Classify a verified observation, not the identity of a past operation.

    Observations must come from the same pinned repository commit.
    No outcome grants permission to retry an uncertain operation.
    """
    for value in (expected_head, desired_blob, observed_head):
        if not isinstance(value, str) or not SHA.fullmatch(value):
            raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
    for value in (previous_blob, observed_blob):
        if value is not None and (not isinstance(value, str) or not SHA.fullmatch(value)):
            raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
    if observed_head == expected_head and observed_blob != previous_blob:
        return "HOLD_INCONSISTENT_OBSERVATION"
    if observed_blob == desired_blob:
        return "CONTENT_CONVERGED"
    if observed_head == expected_head:
        return "HOLD_UNCHANGED_HEAD"
    return "HOLD_HEAD_ADVANCED"


def observe_remote_file(repository, branch, path, read):
    """Acquire metadata at one pinned commit using authenticated GET transport.

    Missing paths require a complete tree observation; HTTP errors are not absence.
    read(repository, suffix) must raise on transport or authorization failure.
    """
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository) or branch != "main":
        raise ValueError("REMOTE_CAS_INVALID_TARGET")
    if not isinstance(path, str) or any(p in ("", ".", "..") for p in path.split("/")) or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise ValueError("REMOTE_CAS_INVALID_PATH")
    def checked_sha(value):
        if not isinstance(value, str) or not SHA.fullmatch(value):
            raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
        return value
    ref = read(repository, "/git/ref/heads/main")
    if ref["ref"] != "refs/heads/main" or ref["object"]["type"] != "commit":
        raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
    head = checked_sha(ref["object"]["sha"])
    commit = read(repository, "/git/commits/" + head)
    if commit["sha"] != head:
        raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
    tree = checked_sha(commit["tree"]["sha"])
    parts = path.split("/")
    for index, part in enumerate(parts):
        data = read(repository, "/git/trees/" + tree)
        if data["sha"] != tree or data.get("truncated") is not False or not isinstance(data.get("tree"), list):
            raise ValueError("REMOTE_CAS_INCOMPLETE_TREE")
        matches = [entry for entry in data["tree"] if entry["path"] == part]
        if not matches:
            return head, None
        if len(matches) != 1:
            raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
        entry = matches[0]
        oid = checked_sha(entry["sha"])
        if index == len(parts)-1:
            if entry["type"] != "blob" or entry.get("mode") not in ("100644", "100755"):
                raise ValueError("REMOTE_CAS_INVALID_FILE_TYPE")
            return head, oid
        if entry["type"] != "tree" or entry.get("mode") != "040000":
            raise ValueError("REMOTE_CAS_INVALID_FILE_TYPE")
        tree = oid


def remote_file_transaction(repository, branch, path, expected_head,
                            previous_blob, raw, message, read, execute):
    """Single-attempt content CAS; caller supplies authorization and transports.

    Returns (status, commit_oid_or_none). No retry, even after convergence.
    A confirmed commit is distinct from observed content convergence.
    """
    from fc_blob_identity import git_blob_sha
    if not isinstance(expected_head, str) or not SHA.fullmatch(expected_head):
        raise ValueError("REMOTE_CAS_INVALID_HEAD")
    if previous_blob is not None and (not isinstance(previous_blob, str) or not SHA.fullmatch(previous_blob)):
        raise ValueError("REMOTE_CAS_INVALID_OBSERVATION")
    if not isinstance(raw, bytes) or not isinstance(message, str) or not message.strip():
        raise ValueError("REMOTE_CAS_INVALID_CONTENT")
    desired = git_blob_sha(raw)
    head, blob = observe_remote_file(repository, branch, path, read)
    if head != expected_head or blob != previous_blob:
        return ("HOLD_PRECONDITION", None)
    if blob == desired:
        return ("ALREADY_ALIGNED", None)
    outcome = ("UNKNOWN", None)
    def classified_execute(query, variables):
        nonlocal outcome
        outcome = classify_commit_response(execute(query, variables))
        return {"data": {"createCommitOnBranch": {"commit": {"oid": outcome[1]}}}} if outcome[0] == "COMMITTED" else {}
    try:
        commit_file_cas(repository, branch, path, expected_head, raw, message, classified_execute)
    except (OSError, RuntimeError):
        outcome = ("UNKNOWN", None)
    if outcome[0] == "CONFLICT":
        return outcome
    try:
        observed_head, observed_blob = observe_remote_file(repository, branch, path, read)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError):
        return ("HOLD_POSTFLIGHT_UNVERIFIED", outcome[1])
    if outcome[0] == "COMMITTED":
        if observed_blob == desired:
            return ("COMMITTED", outcome[1])
        return ("HOLD_POSTFLIGHT_DRIFT", outcome[1])
    return (reconcile_uncertain_write(expected_head, previous_blob, desired,
                                      observed_head, observed_blob), None)
