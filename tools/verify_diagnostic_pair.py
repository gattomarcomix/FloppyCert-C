"""Fail-closed verifier for paired PERF diagnostic artifacts.

Identical parent/candidate binaries are explicitly diagnostic-only, never a
product PERF PASS. Historical gate results are not changed by this verifier.
"""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

CASES = {
    "classic.collatz", "classic.crc", "classic.fib_rec",
    "classic.fib_rec_count", "classic.isort", "classic.matmul",
    "classic.sieve", "classic.structs", "classic.tri",
}
MODES = {
    "linear_no_accel", "linear_accel",
    "bytecode_no_accel", "bytecode_accel",
}
ORDER = ["A_THEN_B", "B_THEN_A", "A_THEN_B", "B_THEN_A", "A_THEN_B"]


def _load(path):
    with open(path, encoding="utf-8") as stream:
        return json.load(stream)


def _sha_lines(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        digest, filename = line.split(maxsplit=1)
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid binary SHA256")
        rows[filename.strip()] = digest
    if len(rows) != 2:
        raise ValueError("expected exactly two binary SHA256 entries")
    return rows


def verify_payloads(parent, candidate, schedule, binary_hashes,
                    parent_sha, candidate_sha):
    if not parent_sha or not candidate_sha or parent_sha == candidate_sha:
        raise ValueError("distinct full source SHAs are required")
    if parent.get("columns") != list(MODES) and set(parent.get("columns", [])) != MODES:
        raise ValueError("parent mode set mismatch")
    if set(candidate.get("columns", [])) != MODES:
        raise ValueError("candidate mode set mismatch")
    if set(parent.get("columns", [])) != set(candidate.get("columns", [])):
        raise ValueError("parent/candidate modes differ")
    p_cases = {row["id"]: row for row in parent.get("cases", [])}
    c_cases = {row["id"]: row for row in candidate.get("cases", [])}
    if set(p_cases) != CASES or set(c_cases) != CASES:
        raise ValueError("expected exact nine-workload matrix")
    if set(schedule.get("cases", {})) != CASES:
        raise ValueError("schedule workload set mismatch")

    cells = []
    aa_cells = []
    for case in sorted(CASES):
        p, c = p_cases[case], c_cases[case]
        if p.get("status") != "OK" or c.get("status") != "OK":
            raise ValueError("benchmark execution status not OK: " + case)
        if p.get("output") != c.get("output"):
            raise ValueError("parent/candidate output mismatch: " + case)
        for mode in sorted(MODES):
            if mode not in p.get("samples_s", {}) or mode not in c.get("samples_s", {}):
                raise ValueError("missing samples: " + case + "/" + mode)
            ps, cs = p["samples_s"][mode], c["samples_s"][mode]
            if len(ps) != 5 or len(cs) != 5:
                raise ValueError("expected five samples per side")
            if any(not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0
                   for x in ps + cs):
                raise ValueError("invalid sample value")
            pmed, cmed = statistics.median(ps), statistics.median(cs)
            delta = 100.0 * (cmed / pmed - 1.0)
            if delta > 5.0:
                raise RuntimeError("PERF HARD FAIL >5%: " + case + "/" + mode)
            cells.append({"case": case, "mode": mode, "delta_pct": delta})

            detail = schedule["cases"][case].get(mode)
            if not detail:
                raise ValueError("missing paired schedule: " + case + "/" + mode)
            aa = detail.get("aa", {})
            if aa.get("status") != "PASS" or aa.get("paired_order") != ORDER:
                raise RuntimeError("A/A unreliable: " + case + "/" + mode)
            if max(aa.get("left_mad_pct", math.inf),
                   aa.get("right_mad_pct", math.inf),
                   aa.get("delta_pct", math.inf)) > 5.0:
                raise RuntimeError("A/A dispersion exceeds 5%: " + case + "/" + mode)
            batches = detail.get("paired_batches", {})
            if batches.get("paired_order") != ORDER:
                raise ValueError("unbalanced paired order")
            if set(batches.get("a", [])) == set() or len(batches.get("a", [])) != 5:
                raise ValueError("missing five A paired batches")
            if len(batches.get("b", [])) != 5:
                raise ValueError("missing five B paired batches")
            counts = set()
            for side in ("a", "b"):
                for batch in batches[side]:
                    count = batch.get("iterations")
                    samples = batch.get("samples_s", [])
                    total = batch.get("total_s", 0)
                    if not isinstance(count, int) or count < 1 or len(samples) != count:
                        raise ValueError("raw batch sample count mismatch")
                    if not math.isfinite(total) or total < 1.0:
                        raise ValueError("batch below one second")
                    counts.add(count)
            if len(counts) != 1:
                raise ValueError("unequal paired iteration counts")
            aa_cells.append({"case": case, "mode": mode,
                             "max_aa_metric_pct": max(
                                 aa["left_mad_pct"], aa["right_mad_pct"], aa["delta_pct"])})

    hashes = list(binary_hashes.values())
    if len(hashes) != 2:
        raise ValueError("expected two executable hashes")
    identical = hashes[0] == hashes[1]
    return {
        "source_parent_sha": parent_sha,
        "source_candidate_sha": candidate_sha,
        "matrix_cells": len(cells),
        "aa_pass_cells": len(aa_cells),
        "max_aa_metric_pct": max(x["max_aa_metric_pct"] for x in aa_cells),
        "max_positive_delta_pct": max(x["delta_pct"] for x in cells),
        "regressions_over_5pct": sum(x["delta_pct"] > 5.0 for x in cells),
        "binary_sha256": binary_hashes,
        "binary_identical": identical,
        "classification": "DIAGNOSTIC_ONLY_IDENTICAL_BINARIES" if identical
                          else "DIAGNOSTIC_VALIDATED_NOT_OFFICIAL_GATE",
        "product_perf_gate": "NOT_APPLICABLE_IDENTICAL_BINARIES" if identical
                             else "NOT_REQUESTED",
        "cells": cells,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parent", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--schedule", required=True)
    parser.add_argument("--binaries", required=True)
    parser.add_argument("--parent-sha", required=True)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = verify_payloads(
        _load(args.parent), _load(args.candidate), _load(args.schedule),
        _sha_lines(args.binaries), args.parent_sha, args.candidate_sha,
    )
    Path(args.output).write_text(json.dumps(result, indent=2) + "\\n",
                                 encoding="utf-8")
    print(result["classification"])


if __name__ == "__main__":
    main()
