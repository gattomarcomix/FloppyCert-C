#!/usr/bin/env python3
"""Adapt the pinned FloppyC configured runner to FC014's strict cell evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

INVALIDATING = re.compile(r"AddressSanitizer|LeakSanitizer|UndefinedBehaviorSanitizer|runtime error:")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("cell", type=Path)
    parser.add_argument("sha")
    parser.add_argument("config", choices=("linear-off", "linear-on", "bytecode-off", "bytecode-on"))
    parser.add_argument("suite", choices=("functional", "san"))
    args = parser.parse_args()
    source = args.source.resolve()
    cell = args.cell.resolve()
    mode, accel_name = args.config.split("-")
    mode = mode.upper()
    accel = "1" if accel_name == "on" else "0"
    san = args.suite == "san"

    actual_sha = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_sha != args.sha:
        raise ValueError(f"source SHA mismatch: expected {args.sha}, got {actual_sha}")

    tests_dir = source / "tests"
    tests = sorted(
        (p for p in tests_dir.glob("*.c") if p.with_suffix(".expect").is_file()),
        key=lambda p: p.stem,
    )
    if not tests:
        raise ValueError("empty configured-runner test set")
    expected = [
        {
            "test": path.stem,
            "source_sha256": digest(path),
            "expect_sha256": digest(path.with_suffix(".expect")),
        }
        for path in tests
    ]
    cell.mkdir(parents=True, exist_ok=False)
    manifest = {
        "sha": args.sha,
        "san": san,
        "mode": mode,
        "accel": accel,
        "tests": expected,
    }
    (cell / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    capture = cell / "cases.jsonl"
    capture_ids = ",".join(sorted({path.stem.split("_", 1)[0] for path in tests}))
    runner = source / "tools" / "run_suite_configured.py"
    binary = source / "babyc"
    command = [
        sys.executable, str(runner),
        "--babyc", str(binary),
        "--tests", str(tests_dir),
        "--mode", mode,
        "--accel", accel,
        "--timeout", "60",
        "--batch-size", "100",
        "--capture", str(capture),
        "--capture-ids", capture_ids,
    ]
    env = os.environ.copy()
    env.pop("BABYC_TEST_FROM", None)
    env.pop("BABYC_TEST_TO", None)
    result = subprocess.run(command, cwd=source, env=env)

    rows = []
    if capture.is_file():
        rows = [json.loads(line) for line in capture.read_text(encoding="utf-8").splitlines() if line.strip()]
    expected_names = sorted(path.stem for path in tests)
    observed_names = [row.get("test") for row in rows]
    complete = (
        len(rows) == len(expected_names)
        and len(observed_names) == len(set(observed_names))
        and sorted(observed_names) == expected_names
    )
    valid_rows = True
    for row in rows:
        stderr = row.get("stderr") or ""
        timed_out = row.get("timed_out")
        returncode = row.get("returncode")
        valid_returncode = (
            isinstance(returncode, int)
            and ((timed_out is True and returncode < 0)
                 or (timed_out is False and 0 <= returncode < 0xC0000000))
        )
        if (
            row.get("mode") != mode
            or row.get("accel") != accel
            or not isinstance(row.get("matched"), bool)
            or not isinstance(timed_out, bool)
            or not isinstance(stderr, str)
            or not valid_returncode
        ):
            valid_rows = False

    passed = result.returncode == 0 and complete and valid_rows
    (cell / "result.json").write_text(
        json.dumps(
            {
                "sha": args.sha,
                "mode": mode,
                "accel": accel,
                "san": san,
                "pass": passed,
                "complete": complete,
                "runner_rc": result.returncode,
                "expected": len(expected_names),
                "observed": len(rows),
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    if not passed:
        print(
            f"FC014 cell failed: runner_rc={result.returncode} "
            f"complete={complete} valid_rows={valid_rows} "
            f"expected={len(expected_names)} observed={len(rows)}",
            file=sys.stderr,
        )
        return 1
    print(
        f"FC014 {args.config} {args.suite}: PASS "
        f"{len(rows)}/{len(expected_names)}",
        flush=True,
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
