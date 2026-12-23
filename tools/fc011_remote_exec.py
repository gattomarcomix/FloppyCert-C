#!/usr/bin/env python3
"""FC011 on FloppyCert-C. Fail-closed. Does not claim RUNNING without a run_id."""
import json
import sys

REGISTRY = "registry/fc011_requests.json"

def main():
    if len(sys.argv) < 2 or sys.argv[1] != "process":
        print("FC011_FAIL: only process is local; submit and receipt go to the hub", file=sys.stderr)
        return 2
    try:
        with open(REGISTRY, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        print(f"FC011_FAIL: cannot read registry: {exc}", file=sys.stderr)
        return 2
    pending = [r for r in data.get("requests") or [] if r.get("state") == "PENDING"]
    print(f"FC011_PENDING={len(pending)}")
    for r in pending:
        cls = "USE_FC008" if r.get("service") == "CERT" else "DISPATCH_REQUIRED"
        print(json.dumps({"event": "FC011_" + cls, "id": r.get("id"), "sha": r.get("sha"), "group": "C"}))
    print("FC011_PROCESS_DONE")
    print("state remains PENDING until a run_id exists")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FC011_FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
