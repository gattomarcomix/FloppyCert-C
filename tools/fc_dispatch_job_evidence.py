"""Validate authenticated job evidence for the exact federated run.

The reader must fetch complete jobs for the specified repository, run and
attempt from GitHub. A title or a successful job alone is insufficient.
"""
from fc_dispatch_evidence import WORKFLOWS
from fc_work_lease import validate_lease

JOBS = {"R3": "private-pilot", "SAN": "san-reduced", "PERF": "paired-perf"}
STEP = "Validate federated dispatch identity"


def verify_preflight_job(work, lease, run_id, *, read_jobs,
                         authority_verified=False):
    if authority_verified is not True:
        raise ValueError("DISPATCH_JOB_AUTHORITY")
    current = validate_lease(lease, work)
    if current["state"] not in ("DISPATCH_UNKNOWN", "RUN_BOUND"):
        raise ValueError("DISPATCH_JOB_STATE")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("DISPATCH_JOB_RUN")
    if current["run_id"] is not None and current["run_id"] != run_id:
        raise ValueError("DISPATCH_JOB_BOUND_RUN")
    workflow = "fc011-devtest.yml" if work["gate"] == "PATCH_EXEC" else WORKFLOWS[work["gate"]]
    rows = read_jobs(current["worker"], workflow, run_id, 1)
    if type(rows) is not list:
        raise ValueError("DISPATCH_JOB_ROWS")
    seen, matches = set(), []
    for row in rows:
        if type(row) is not dict:
            raise ValueError("DISPATCH_JOB_ROW")
        oid = row.get("id")
        if type(oid) is not int or oid < 1 or oid in seen:
            raise ValueError("DISPATCH_JOB_ID")
        seen.add(oid)
        if type(row.get("run_id")) is not int or row["run_id"] != run_id:
            raise ValueError("DISPATCH_JOB_RUN_MISMATCH")
        if type(row.get("run_attempt")) is not int or row["run_attempt"] != 1:
            raise ValueError("DISPATCH_JOB_ATTEMPT")
        expected_job = "dev-test" if work["gate"] == "PATCH_EXEC" else JOBS[work["gate"]]
        if row.get("name") == expected_job:
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("DISPATCH_JOB_AMBIGUOUS")
    steps = matches[0].get("steps")
    if type(steps) is not list or any(type(step) is not dict for step in steps):
        raise ValueError("DISPATCH_JOB_STEPS")
    expected_step = "Validate PATCH_EXEC dispatch identity" if work["gate"] == "PATCH_EXEC" else STEP
    selected = [step for step in steps if step.get("name") == expected_step]
    if len(selected) != 1:
        raise ValueError("DISPATCH_JOB_STEP_AMBIGUOUS")
    step = selected[0]
    if step.get("status") != "completed" or step.get("conclusion") != "success":
        raise ValueError("DISPATCH_JOB_PREFLIGHT_UNVERIFIED")
    return dict(run_id=run_id, job_id=matches[0]["id"], run_attempt=1)
