"""Extract canonical attestation from an independently authenticated job log."""
import json
import re
from fc_dispatch_attestation import verify_preflight_attestation
from fc_dispatch_job_evidence import verify_preflight_job

MAX_LOG = 16 * 1024 * 1024
MARKER = "FCE_ATTESTATION_V1 "
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z ")


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("ATTESTATION_LOG_DUPLICATE_KEY")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("ATTESTATION_LOG_CONSTANT")


def extract_attestation(raw):
    if type(raw) is not bytes or len(raw) > MAX_LOG:
        raise ValueError("ATTESTATION_LOG_SIZE")
    matches = []
    for line in raw.decode("utf-8", errors="strict").splitlines():
        line = TIMESTAMP.sub("", line, count=1)
        if line.startswith(MARKER):
            matches.append(line[len(MARKER):])
            if len(matches) > 1:
                raise ValueError("ATTESTATION_LOG_AMBIGUOUS")
    if len(matches) != 1:
        raise ValueError("ATTESTATION_LOG_ABSENT")
    evidence = json.loads(matches[0], object_pairs_hook=unique_pairs,
                          parse_constant=reject_constant)
    if type(evidence) is not dict:
        raise ValueError("ATTESTATION_LOG_SCHEMA")
    if json.dumps(evidence, sort_keys=True, separators=(",", ":")) != matches[0]:
        raise ValueError("ATTESTATION_LOG_NONCANONICAL")
    return evidence


def read_preflight_evidence(work, lease, *, run_id, authorized_workflow_sha,
                            read_jobs, read_log, authority_verified=False):
    """Readers must authenticate the exact run, attempt and job provenance.

    Whole-job logs do not establish step-level provenance by themselves.
    The trusted reader must supply only the verified preflight step output.
    No dispatch or lease mutation is performed here.
    """
    if authority_verified is not True:
        raise ValueError("ATTESTATION_LOG_AUTHORITY")
    job = verify_preflight_job(work, lease, run_id, read_jobs=read_jobs,
                               authority_verified=True)
    raw = read_log(lease["worker"], run_id, job["job_id"], 1)
    evidence = extract_attestation(raw)
    return verify_preflight_attestation(work, lease, evidence, run_id=run_id,
        authorized_workflow_sha=authorized_workflow_sha,
        evidence_authenticated=True)
