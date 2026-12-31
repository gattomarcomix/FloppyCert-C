"""Canonical preflight evidence contract; not a signature or transport."""
import re
from fc_work_lease import validate_lease, work_id
from fc_dispatch_evidence import correlation_title

SHA = re.compile(r"[0-9a-f]{40}")


def preflight_attestation(work, lease, *, run_id, workflow_sha):
    current = validate_lease(lease, work)
    if current["state"] not in ("DISPATCH_UNKNOWN", "RUN_BOUND"):
        raise ValueError("ATTESTATION_STATE")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("ATTESTATION_RUN")
    if current["run_id"] is not None and current["run_id"] != run_id:
        raise ValueError("ATTESTATION_BOUND_RUN")
    if type(workflow_sha) is not str or not SHA.fullmatch(workflow_sha):
        raise ValueError("ATTESTATION_WORKFLOW_SHA")
    return dict(schema_version=1, result="IDENTITY_VERIFIED",
                work_id=work_id(work), worker=current["worker"],
                epoch=current["epoch"], attempt=current["attempt"],
                run_id=run_id, run_attempt=1, workflow_sha=workflow_sha,
                source_sha=work["source_sha"], gate=work["gate"],
                config_digest=work["config_digest"],
                correlation=correlation_title(work, current))


def verify_preflight_attestation(work, lease, evidence, *, run_id,
                                 authorized_workflow_sha,
                                 evidence_authenticated=False):
    """Require independently authenticated evidence and pinned authorization.

    Neither a caller-supplied JSON object nor a run title authenticates evidence.
    The caller must establish provenance from the exact trusted run and job,
    and obtain the authorized workflow revision independently.
    """
    if evidence_authenticated is not True:
        raise ValueError("ATTESTATION_AUTHORITY")
    expected = preflight_attestation(work, lease, run_id=run_id,
                                     workflow_sha=authorized_workflow_sha)
    if type(evidence) is not dict or set(evidence) != set(expected):
        raise ValueError("ATTESTATION_SCHEMA")
    for key, value in expected.items():
        if type(evidence[key]) is not type(value) or evidence[key] != value:
            raise ValueError("ATTESTATION_MISMATCH")
    return expected
