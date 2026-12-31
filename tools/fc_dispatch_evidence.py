"""Fail-closed correlation of authenticated workflow run pages."""
from fc_work_lease import validate_lease, work_id

WORKFLOWS = {
    "R3": "floppyc-private-pilot.yml",
    "SAN": "floppyc-san-gate-experimental.yml",
    "PERF": "floppyc-perf-gate-experimental.yml",
}


def correlation_title(work, lease):
    current = validate_lease(lease, work)
    return "FCE1:" + work_id(work) + ":" + str(current["epoch"]) + ":" + str(current["attempt"])


def correlate_runs(work, lease, *, read_page, authority_verified=False):
    """Read authenticated, workflow-scoped pages via a trusted transport.

    read_page(worker, workflow, cursor) returns (list, next_cursor).
    None cursor terminates only a complete scan. Transport must reject
    truncation, inconsistent pagination and unverified repository identity.
    A matching title must be produced from actual dispatch inputs by workflow.
    No absence result grants dispatch authority.
    """
    if authority_verified is not True:
        raise ValueError("DISPATCH_SCAN_AUTHORITY")
    current = validate_lease(lease, work)
    if current["state"] not in ("DISPATCH_UNKNOWN", "RUN_BOUND"):
        raise ValueError("DISPATCH_SCAN_STATE")
    title = correlation_title(work, current)
    cursor = None
    seen = set()
    ids = set()
    matches = []
    while True:
        workflow = "fc011-devtest.yml" if work["gate"] == "PATCH_EXEC" else WORKFLOWS[work["gate"]]
        rows, following = read_page(current["worker"], workflow, cursor)
        if type(rows) is not list:
            raise ValueError("DISPATCH_SCAN_PAGE")
        for row in rows:
            if type(row) is not dict:
                raise ValueError("DISPATCH_SCAN_ROW")
            run = row.get("id")
            if type(run) is not int or run < 1 or run in ids:
                raise ValueError("DISPATCH_SCAN_RUN_ID")
            ids.add(run)
            repository = row.get("repository")
            if type(repository) is not dict or repository.get("full_name") != current["worker"]:
                raise ValueError("DISPATCH_SCAN_REPOSITORY")
            if type(row.get("display_title")) is not str:
                raise ValueError("DISPATCH_SCAN_TITLE")
            if row["display_title"] != title:
                continue
            if (row.get("event") != "workflow_dispatch"
                    or row.get("head_branch") != "main"
                    or type(row.get("run_attempt")) is not int
                    or row["run_attempt"] != 1):
                raise ValueError("DISPATCH_SCAN_IDENTITY")
            matches.append(row)
            if len(matches) > 1:
                raise ValueError("DISPATCH_SCAN_AMBIGUOUS")
        if following is None:
            break
        if type(following) is not str or not following or following in seen:
            raise ValueError("DISPATCH_SCAN_CURSOR")
        seen.add(following)
        cursor = following
    if not matches:
        return None
    row = matches[0]
    if current["state"] == "RUN_BOUND" and row["id"] != current["run_id"]:
        raise ValueError("DISPATCH_SCAN_BOUND_RUN")
    status = row.get("status")
    if type(status) is not str or status not in (
            "queued", "in_progress", "completed", "requested", "waiting", "pending"):
        raise ValueError("DISPATCH_SCAN_STATUS")
    return dict(schema_version=1, work_id=current["work_id"],
                worker=current["worker"], epoch=current["epoch"],
                attempt=current["attempt"], run_id=row["id"], status=status)


def correlate_stable_runs(work, lease, *, read_page, authority_verified=False):
    """Require two complete scans with identical ordered identity observations.

    This detects observable pagination drift, not an atomic GitHub snapshot.
    Status may advance between scans; the second observation is returned.
    No missing result authorizes dispatch.
    """
    if authority_verified is not True:
        raise ValueError("DISPATCH_SCAN_AUTHORITY")

    def scan():
        observations = []
        def observe(worker, workflow, cursor):
            rows, following = read_page(worker, workflow, cursor)
            if type(rows) is not list:
                raise ValueError("DISPATCH_SCAN_PAGE")
            for row in rows:
                if type(row) is not dict:
                    raise ValueError("DISPATCH_SCAN_ROW")
                repository = row.get("repository")
                observations.append((row.get("id"), row.get("display_title"),
                    repository.get("full_name") if type(repository) is dict else None,
                    row.get("event"), row.get("head_branch"), row.get("run_attempt")))
            return rows, following
        result = correlate_runs(work, lease, read_page=observe,
                                authority_verified=True)
        return observations, result

    first, earlier = scan()
    second, latest = scan()
    if first != second or (earlier is None) != (latest is None):
        raise ValueError("DISPATCH_SCAN_UNSTABLE")
    if earlier is not None:
        if earlier["run_id"] != latest["run_id"]:
            raise ValueError("DISPATCH_SCAN_UNSTABLE")
        if earlier["status"] == "completed" and latest["status"] != "completed":
            raise ValueError("DISPATCH_SCAN_STATUS_REGRESSION")
    return latest
