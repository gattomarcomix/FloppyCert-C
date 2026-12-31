"""Pure work identity and lease validation; no dispatch or clock access."""
import hashlib
import json
from fc_remote_cas import SHA
from fc_federated_identity import is_federated_worker

SOURCE = "gattomarcomix/FloppyC"
GATES = ("R3", "SAN", "PERF")
STATES = ("CLAIMED", "DISPATCH_UNKNOWN", "RUN_BOUND", "TERMINAL")


def validate_work(work):
    if type(work) is not dict or set(work) != {
            "schema_version", "source", "source_sha", "gate", "config_digest"}:
        raise ValueError("INVALID_WORK_SCHEMA")
    if type(work["schema_version"]) is not int or work["schema_version"] != 1:
        raise ValueError("INVALID_WORK_VERSION")
    expected_source = "gattomarcomix/FloppyCert" if work["gate"] == "PATCH_EXEC" else SOURCE
    if type(work["source"]) is not str or work["source"] != expected_source:
        raise ValueError("INVALID_WORK_SOURCE")
    if type(work["source_sha"]) is not str or not SHA.fullmatch(work["source_sha"]):
        raise ValueError("INVALID_WORK_SHA")
    if type(work["gate"]) is not str or work["gate"] not in (*GATES, "PATCH_EXEC"):
        raise ValueError("INVALID_WORK_GATE")
    digest = work["config_digest"]
    if (type(digest) is not str or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)):
        raise ValueError("INVALID_WORK_CONFIG")
    return dict(work)


def work_id(work):
    raw = json.dumps(validate_work(work), sort_keys=True,
                     separators=(",", ":")).encode("ascii")
    return hashlib.sha256(b"FCE-WORK-V1\x00" + raw).hexdigest()


def validate_lease(lease, work):
    if type(lease) is not dict or set(lease) != {
            "schema_version", "work_id", "worker", "epoch", "attempt",
            "expires_at", "state", "run_id"}:
        raise ValueError("INVALID_LEASE_SCHEMA")
    if type(lease["schema_version"]) is not int or lease["schema_version"] != 1:
        raise ValueError("INVALID_LEASE_VERSION")
    if type(lease["work_id"]) is not str or lease["work_id"] != work_id(work):
        raise ValueError("INVALID_LEASE_WORK")
    if work["gate"] == "PATCH_EXEC" and lease["worker"] != "gattomarcomix/FloppyCert":
        raise ValueError("INVALID_PATCH_EXEC_WORKER")
    if not is_federated_worker(lease["worker"]):
        raise ValueError("INVALID_LEASE_WORKER")
    for key in ("epoch", "attempt", "expires_at"):
        if type(lease[key]) is not int or lease[key] < 1:
            raise ValueError("INVALID_LEASE_COUNTER")
    state = lease["state"]
    if type(state) is not str or state not in STATES:
        raise ValueError("INVALID_LEASE_STATE")
    run = lease["run_id"]
    if state in ("RUN_BOUND", "TERMINAL"):
        if type(run) is not int or run < 1:
            raise ValueError("INVALID_LEASE_RUN")
    elif run is not None:
        raise ValueError("INVALID_LEASE_RUN")
    return dict(lease)


def transition_lease(lease, work, *, worker, epoch, attempt, now,
                     target, run_id=None, evidence_verified=False):
    """Pure transition proposal; caller must authenticate and persist by CAS.

    Persist DISPATCH_UNKNOWN before dispatch. Never redispatch on expiry.
    Evidence must be independently bound to work, worker and attempt.
    """
    current = validate_lease(lease, work)
    if (type(worker) is not str or worker != current["worker"]
            or type(epoch) is not int or epoch != current["epoch"]
            or type(attempt) is not int or attempt != current["attempt"]):
        raise ValueError("STALE_LEASE_OWNER")
    if type(now) is not int or now < 1:
        raise ValueError("INVALID_LEASE_TIME")
    if type(target) is not str:
        raise ValueError("INVALID_LEASE_TRANSITION")
    state = current["state"]
    if state == "CLAIMED" and target == "DISPATCH_UNKNOWN":
        if now >= current["expires_at"] or run_id is not None:
            raise ValueError("LEASE_DISPATCH_BLOCKED")
    elif state == "DISPATCH_UNKNOWN" and target == "RUN_BOUND":
        if evidence_verified is not True:
            raise ValueError("LEASE_EVIDENCE_REQUIRED")
    elif state == "RUN_BOUND" and target == "TERMINAL":
        if (evidence_verified is not True or type(run_id) is not int
                or run_id != current["run_id"]):
            raise ValueError("LEASE_TERMINAL_EVIDENCE_REQUIRED")
    else:
        raise ValueError("INVALID_LEASE_TRANSITION")
    return validate_lease(dict(current, state=target, run_id=run_id), work)


def initial_lease(work, worker, *, now, ttl):
    """Propose the first lease only; no renewal or takeover."""
    if type(now) is not int or now < 1 or type(ttl) is not int or ttl < 1:
        raise ValueError("INVALID_LEASE_TIME")
    return validate_lease(dict(schema_version=1, work_id=work_id(work),
                               worker=worker, epoch=1, attempt=1,
                               expires_at=now+ttl, state="CLAIMED",
                               run_id=None), work)


def acquire_initial_lease(work, *, worker, now, ttl, expected_head,
                          read, execute, authority_verified=False):
    """Create an absent lease on the hub by one CAS; never dispatch here.

    Caller must authenticate worker, authority, time and configuration.
    Existing leases, ambiguous writes and advanced heads never grant ownership.
    """
    from fc_federated_identity import HUB
    from fc_remote_cas import remote_file_transaction, observe_remote_file
    from fc_blob_identity import git_blob_sha
    if authority_verified is not True:
        return ("HOLD_AUTHORITY", None)
    try:
        lease = initial_lease(work, worker, now=now, ttl=ttl)
        path = "registry/work_leases/" + lease["work_id"] + ".json"
        raw = (json.dumps(lease, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        status, oid = remote_file_transaction(
            HUB, "main", path, expected_head, None, raw,
            "Acquire work lease " + lease["work_id"], read, execute)
        if status != "COMMITTED":
            return (status, None)
        if type(oid) is not str or not SHA.fullmatch(oid) or oid == expected_head:
            return ("HOLD_COMMIT_IDENTITY", None)
        head, blob = observe_remote_file(HUB, "main", path, read)
        if head != oid or blob != git_blob_sha(raw):
            return ("HOLD_ACQUISITION_POSTFLIGHT", None)
        return ("ACQUIRED", oid)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return ("HOLD_ACQUISITION_UNVERIFIED", None)


def persist_lease_transition(work, lease, *, worker, epoch, attempt, now,
                             target, expected_head, read, read_blob, execute,
                             run_id=None, evidence_verified=False,
                             authority_verified=False):
    """Persist one transition against the exact authenticated preimage.

    Only TRANSITIONED authorizes the caller to consider this write confirmed.
    No retry or dispatch is performed here.
    """
    if authority_verified is not True:
        return ("HOLD_AUTHORITY", None)
    try:
        current = validate_lease(lease, work)
        candidate = transition_lease(
            current, work, worker=worker, epoch=epoch, attempt=attempt,
            now=now, target=target, run_id=run_id,
            evidence_verified=evidence_verified)
        return _persist_claim_update(current, candidate, expected_head, read,
                                     read_blob, execute, "Transition", target,
                                     "TRANSITIONED")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return ("HOLD_TRANSITION_UNVERIFIED", None)


def renew_claim(lease, work, *, worker, epoch, attempt, now, ttl):
    """Propose renewal of a live, undispatched claim; requires external CAS."""
    current = validate_lease(lease, work)
    if (type(now) is not int or now < 1 or type(ttl) is not int or ttl < 1):
        raise ValueError("INVALID_LEASE_TIME")
    if (type(worker) is not str or worker != current["worker"]
            or type(epoch) is not int or epoch != current["epoch"]
            or type(attempt) is not int or attempt != current["attempt"]):
        raise ValueError("STALE_LEASE_OWNER")
    if (current["state"] != "CLAIMED" or now >= current["expires_at"]
            or now + ttl <= current["expires_at"]):
        raise ValueError("LEASE_RENEWAL_BLOCKED")
    return validate_lease(dict(current, expires_at=now+ttl), work)


def reclaim_expired_claim(lease, work, *, worker, now, ttl):
    """Propose takeover of an expired undispatched claim; requires external CAS.

    Epoch changes even when the same worker reclaims. Attempt stays unchanged
    because no dispatch was authorized. Never reclaim an uncertain dispatch.
    """
    current = validate_lease(lease, work)
    if type(now) is not int or now < 1 or type(ttl) is not int or ttl < 1:
        raise ValueError("INVALID_LEASE_TIME")
    if current["state"] != "CLAIMED" or now < current["expires_at"]:
        raise ValueError("LEASE_RECLAIM_BLOCKED")
    return validate_lease(dict(current, worker=worker, epoch=current["epoch"]+1,
                               expires_at=now+ttl), work)


def _persist_claim_update(current, candidate, expected_head, read, read_blob,
                          execute, operation, target, success):
    """Internal CAS only; callers must validate the proposed state change."""
    from fc_federated_identity import HUB
    from fc_remote_cas import remote_file_transaction, observe_remote_file
    from fc_blob_identity import git_blob_sha
    path = "registry/work_leases/" + current["work_id"] + ".json"
    head, blob = observe_remote_file(HUB, "main", path, read)
    if head != expected_head or blob is None:
        return ("HOLD_LEASE_PRECONDITION", None)
    raw = read_blob(HUB, blob)
    canonical = lambda value: (json.dumps(value, sort_keys=True,
                                separators=(",", ":")) + "\n").encode("ascii")
    if type(raw) is not bytes or git_blob_sha(raw) != blob or raw != canonical(current):
        return ("HOLD_LEASE_PREIMAGE", None)
    desired = canonical(candidate)
    status, oid = remote_file_transaction(
        HUB, "main", path, expected_head, blob, desired,
        operation + " work lease " + current["work_id"] + " to " + target,
        read, execute)
    if status != "COMMITTED":
        return (status, None)
    if type(oid) is not str or not SHA.fullmatch(oid) or oid == expected_head:
        return ("HOLD_COMMIT_IDENTITY", None)
    head, blob = observe_remote_file(HUB, "main", path, read)
    if head != oid or blob != git_blob_sha(desired):
        return ("HOLD_TRANSITION_POSTFLIGHT", None)
    return (success, oid)


def persist_claim_lifecycle(work, lease, *, operation, worker, now, ttl,
                            expected_head, read, read_blob, execute,
                            epoch=None, attempt=None, authority_verified=False):
    """Persist a renewal or expired claim takeover, never a dispatch."""
    if authority_verified is not True:
        return ("HOLD_AUTHORITY", None)
    try:
        current = validate_lease(lease, work)
        if operation == "RENEW":
            candidate = renew_claim(current, work, worker=worker, epoch=epoch,
                                    attempt=attempt, now=now, ttl=ttl)
            success = "RENEWED"
        elif operation == "RECLAIM":
            if epoch is not None or attempt is not None:
                return ("HOLD_LIFECYCLE_ARGUMENTS", None)
            candidate = reclaim_expired_claim(current, work, worker=worker,
                                              now=now, ttl=ttl)
            success = "RECLAIMED"
        else:
            return ("HOLD_LIFECYCLE_OPERATION", None)
        return _persist_claim_update(current, candidate, expected_head, read,
                                     read_blob, execute, operation, "CLAIMED",
                                     success)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return ("HOLD_LIFECYCLE_UNVERIFIED", None)


def reconcile_dispatch_evidence(work, lease, evidence, *, now,
                                evidence_authenticated=False):
    """Propose binding or completion from independently authenticated evidence.

    Evidence is a normalized adapter contract, not raw GitHub metadata.
    The adapter must prove dispatch correlation, uniqueness and run identity.
    Absence of evidence never permits redispatch.
    """
    current = validate_lease(lease, work)
    if evidence_authenticated is not True:
        raise ValueError("LEASE_EVIDENCE_REQUIRED")
    if type(evidence) is not dict or set(evidence) != {
            "schema_version", "work_id", "worker", "epoch", "attempt",
            "run_id", "status"}:
        raise ValueError("INVALID_DISPATCH_EVIDENCE")
    if type(evidence["schema_version"]) is not int or evidence["schema_version"] != 1:
        raise ValueError("INVALID_DISPATCH_EVIDENCE")
    for key in ("work_id", "worker", "epoch", "attempt"):
        if type(evidence[key]) is not type(current[key]) or evidence[key] != current[key]:
            raise ValueError("DISPATCH_EVIDENCE_MISMATCH")
    status = evidence["status"]
    if type(status) is not str or status not in (
            "queued", "in_progress", "completed", "requested", "waiting", "pending"):
        raise ValueError("INVALID_DISPATCH_STATUS")
    run = evidence["run_id"]
    if type(run) is not int or run < 1:
        raise ValueError("INVALID_DISPATCH_RUN")
    if current["state"] == "DISPATCH_UNKNOWN":
        target = "RUN_BOUND"
    elif current["state"] == "RUN_BOUND" and status == "completed":
        target = "TERMINAL"
    else:
        raise ValueError("DISPATCH_RECONCILIATION_BLOCKED")
    return transition_lease(current, work, worker=current["worker"],
                            epoch=current["epoch"], attempt=current["attempt"],
                            now=now, target=target, run_id=run,
                            evidence_verified=True)


def persist_dispatch_reconciliation(work, lease, *, now, expected_head,
                                    read, read_blob, execute, read_page,
                                    authority_verified=False):
    """Scan twice and persist only the exact validated lease transition.

    Caller must authenticate transport, clock, configuration and authority.
    No evidence, ambiguous writes or stale preimages never grant dispatch.
    """
    from fc_dispatch_evidence import correlate_stable_runs
    if authority_verified is not True:
        return ("HOLD_AUTHORITY", None)
    try:
        current = validate_lease(lease, work)
        evidence = correlate_stable_runs(work, current, read_page=read_page,
                                         authority_verified=True)
        if evidence is None:
            return ("HOLD_DISPATCH_EVIDENCE_ABSENT", None)
        if current["state"] == "RUN_BOUND" and evidence["status"] != "completed":
            return ("HOLD_RUN_PENDING", None)
        candidate = reconcile_dispatch_evidence(
            work, current, evidence, now=now, evidence_authenticated=True)
        return _persist_claim_update(current, candidate, expected_head, read,
                                     read_blob, execute, "Reconcile",
                                     candidate["state"], "RECONCILED")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        return ("HOLD_RECONCILIATION_UNVERIFIED", None)


def persist_attested_reconciliation(work, lease, *, now, expected_head,
                                    read, read_blob, execute, read_page,
                                    read_jobs, read_log, authorized_workflow_sha,
                                    authority_verified=False, validate_final=None, patch_request=None):
    """Opt-in reconciliation; never infer authority from a matching title.

    Caller must independently authorize workflow revision, dispatch authority,
    actual configuration, and exact step-log provenance.
    """
    from fc_dispatch_evidence import correlate_stable_runs
    from fc_dispatch_log_evidence import read_preflight_evidence
    if authority_verified is not True:
        return ("HOLD_AUTHORITY", None)
    try:
        current = validate_lease(lease, work)
        evidence = correlate_stable_runs(work, current, read_page=read_page,
                                         authority_verified=True)
        if evidence is None:
            return ("HOLD_DISPATCH_EVIDENCE_ABSENT", None)
        if evidence["status"] != "completed":
            return ("HOLD_RUN_PENDING", None)
        attestation = read_preflight_evidence(work, current, run_id=evidence["run_id"],
            authorized_workflow_sha=authorized_workflow_sha,
            read_jobs=read_jobs, read_log=read_log, authority_verified=True)
        if correlate_stable_runs(work, current, read_page=read_page,
                                 authority_verified=True) != evidence:
            return ("HOLD_DISPATCH_EVIDENCE_DRIFT", None)
        if work["gate"] == "PATCH_EXEC":
            if validate_final is None:
                return ("HOLD_PATCH_FINAL_REQUIRED", None)
            first = validate_final(work, current, evidence, attestation)
            if (type(first) is not tuple or len(first) != 4
                    or any(type(item) is not dict or not item for item in first)
                    or first[0].get("run_id") != evidence["run_id"]
                    or first[0].get("attempt") != 1):
                return ("HOLD_PATCH_FINAL_UNVERIFIED", None)
            again = read_preflight_evidence(work, current, run_id=evidence["run_id"],
                authorized_workflow_sha=authorized_workflow_sha,
                read_jobs=read_jobs, read_log=read_log, authority_verified=True)
            if again != attestation or validate_final(work, current, evidence, again) != first:
                return ("HOLD_PATCH_FINAL_DRIFT", None)
            if correlate_stable_runs(work, current, read_page=read_page,
                                     authority_verified=True) != evidence:
                return ("HOLD_DISPATCH_EVIDENCE_DRIFT", None)
        candidate = reconcile_dispatch_evidence(
            work, current, evidence, now=now, evidence_authenticated=True)
        if work['gate'] == 'PATCH_EXEC' and candidate['state'] == 'TERMINAL':
            if (not patch_request or first[0]['request_id'] != patch_request['id']
                    or first[0]['run_id'] != candidate['run_id']):
                return ('HOLD_PATCH_FINAL_IDENTITY', None)
            return _finish_patch(current, candidate, patch_request, expected_head,
                                 read, read_blob, execute)
        return _persist_claim_update(current, candidate, expected_head, read,
                                     read_blob, execute, "Reconcile attested",
                                     candidate["state"], "RECONCILED")
    except Exception:
        return ("HOLD_ATTESTED_RECONCILIATION_UNVERIFIED", None)

def _finish_patch(current, candidate, request, head, read, read_blob, execute):
    """Commit both terminal states together after verified WESTA reconciliation."""
    from fc_federated_identity import HUB
    from fc_remote_cas import observe_remote_file, remote_files_transaction
    from fc_blob_identity import git_blob_sha
    path = 'registry/work_leases/' + current['work_id'] + '.json'
    queue = 'registry/fc011_requests.json'
    def canonical(value):
        return (json.dumps(value, sort_keys=True, separators=(',', ':'))+'\n').encode()
    observed, blob = observe_remote_file(HUB, 'main', queue, read)
    if observed != head or not blob:
        return ('HOLD_FINAL_QUEUE', None)
    raw = read_blob(HUB, blob)
    if git_blob_sha(raw) != blob:
        return ('HOLD_FINAL_QUEUE', None)
    document = json.loads(raw)
    matches = [r for r in document['requests'] if r['id']==request['id']]
    if matches != [request] or request['state']!='PENDING' or not request['dispatched_at']:
        return ('HOLD_FINAL_QUEUE', None)
    matches[0].update(state='PASS', run_id=candidate['run_id'], classification='RECEIPT_VERIFIED')
    payload = (json.dumps(document, indent=2, allow_nan=False)+'\n').encode()
    result, oid = remote_files_transaction(HUB, 'main', head,
        {path:git_blob_sha(canonical(current)), queue:blob},
        {path:canonical(candidate), queue:payload},
        'FC011 reconcile verified alignment fixture', read, execute)
    return ('RECONCILED', oid) if result=='COMMITTED' else (result, None)
