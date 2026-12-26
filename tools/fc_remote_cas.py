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
