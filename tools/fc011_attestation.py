"""Staged validation of independently authenticated approval records."""
import re

def validate_attestation(request, manifest_path, manifest_revision, approval):
    """Validate binding only; approval must originate from trusted admission."""
    if not all(isinstance(x, dict) for x in (request, approval)):
        return False
    if type(approval.get("schema_version")) is not int or approval["schema_version"] != 1:
        return False
    if approval.get("authority") != "LINE 0" or approval.get("decision") != "APPROVED":
        return False
    if request.get("service") != "DEV_TEST" or request.get("source_policy") != "historical_commit":
        return False
    if not isinstance(manifest_revision, str) or not re.fullmatch(r"[0-9a-f]{40}", manifest_revision):
        return False
    if not isinstance(manifest_path, str) or not re.fullmatch(r"inbox/LINE-0/[A-Za-z0-9_.-]+\.json", manifest_path):
        return False
    expected = dict(request_id=request.get("id"), requester=request.get("requester"),
                    repository=request.get("repository"), branch=request.get("branch"),
                    sha=request.get("sha"), service=request.get("service"),
                    test=request.get("test"), source_policy=request.get("source_policy"),
                    manifest_path=manifest_path, manifest_revision=manifest_revision)
    if any(not isinstance(v, str) for v in expected.values()):
        return False
    if any(not v for k,v in expected.items() if k != "test"):
        return False
    if expected["repository"] != "gattomarcomix/FloppyC" or not re.fullmatch(r"[0-9a-f]{40}", expected["sha"]):
        return False
    if request.get("request_id", expected["request_id"]) != expected["request_id"]:
        return False
    return approval.get("scope") == expected
