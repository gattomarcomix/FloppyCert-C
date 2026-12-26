"""Staged source authorization pipeline; trusted approval lookup is injected."""
from fc011_attestation import validate_attestation
from fc011_manifest_acquisition import acquire_manifest
from fc011_source_policy import resolve_source_policy, verify_historical_manifest

def authorize_source(request, api, token, lookup_approval):
    if request.get("source_policy", "branch_head") != "historical_commit":
        return resolve_source_policy(request)
    if request.get("service") != "DEV_TEST":
        raise ValueError("historical_source_not_authorized")
    path = request.get("authorized_manifest")
    revision = request.get("manifest_revision")
    # Lookup must independently authenticate the authority and return its record.
    approval = lookup_approval(request.get("id"))
    if not validate_attestation(request, path, revision, approval):
        raise ValueError("historical_source_not_authorized")
    manifest = acquire_manifest(api, token, path, revision, approval["scope"]["manifest_revision"])
    if not verify_historical_manifest(request, manifest):
        raise ValueError("historical_manifest_mismatch")
    return resolve_source_policy(request, authorized_historical=True)
