#!/usr/bin/env python3
"""Diagnostic batched PERF runner derived from canonical tools b98ba60e; not a gate."""
from __future__ import annotations
import argparse, json, math, random, statistics, sys
from pathlib import Path
from typing import Any
from perf_batch_control import calibrate_iterations, run_paired_batches, run_aa_control

MODES = ("linear_no_accel", "linear_accel", "bytecode_no_accel", "bytecode_accel")
CANONICAL_CASES = ("classic.collatz", "classic.crc", "classic.fib_rec", "classic.fib_rec_count",
                  "classic.isort", "classic.matmul", "classic.sieve", "classic.structs", "classic.tri")

def paired_orders(seed: int, runs: int) -> list[str]:
    if runs < 1:
        raise ValueError("runs must be >= 1")
    orders = ["parent_first", "candidate_first"] * (runs // 2)
    if runs % 2:
        orders.append("parent_first")
    random.Random(seed).shuffle(orders)
    return orders

def summarize(samples: list[float]) -> tuple[float, float]:
    if len(samples) != 5:
        raise ValueError("canonical PERF requires exactly five measured samples")
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x <= 0 for x in samples):
        raise ValueError("samples must be finite positive durations")
    median = statistics.median(samples)
    return median, statistics.median(abs(x - median) for x in samples)

def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

def run(parent_root: Path, candidate_root: Path, parent_bin: Path, candidate_bin: Path,
        output_dir: Path, timeout: float, seed: int) -> int:
    sys.path.insert(0, str(candidate_root / "bench" / "runners"))
    import lib_bench
    manifest = candidate_root / "bench" / "MANIFEST.yml"
    if manifest.read_bytes() != (parent_root / "bench" / "MANIFEST.yml").read_bytes():
        raise ValueError("parent/candidate manifests differ")
    runner = candidate_root / "bench" / "runners" / "run_bench.py"
    if runner.read_bytes() != (parent_root / "bench" / "runners" / "run_bench.py").read_bytes():
        raise ValueError("parent/candidate benchmark runners differ")
    cases = lib_bench.filter_cases(lib_bench.load_manifest(manifest).get("cases", []), gate="perf")
    if tuple(x["id"] for x in cases) != CANONICAL_CASES:
        raise ValueError("PERF manifest differs from canonical nine workloads")
    if not parent_bin.is_file() or not candidate_bin.is_file():
        raise ValueError("both executor binaries must exist")

    rng = random.Random(seed)
    parent_rows, candidate_rows = [], []
    schedule = {"seed": seed, "warmups": 1, "measured_runs": 5, "cases": {}}
    refs = candidate_root / "bench" / "refs"
    for case in cases:
        cid, rel = case["id"], case["path"]
        ps, cs = parent_root / "bench" / rel, candidate_root / "bench" / rel
        if not ps.is_file() or not cs.is_file() or ps.read_bytes() != cs.read_bytes():
            raise ValueError(f"parent/candidate benchmark input missing or differs: {cid}")
        ref = refs / (cid.replace(".", "_") + "_gcc")
        if not lib_bench.compile_gcc(cs, ref, timeout):
            raise RuntimeError(f"GCC reference build failed: {cid}")
        rc, expected, _ = lib_bench.run_once([str(ref)], lib_bench._base_env(), timeout)
        if rc != 0 or expected == "TIMEOUT":
            raise RuntimeError(f"GCC reference execution failed: {cid}")
        prow = {"id": cid, "path": rel, "times": {}, "samples_s": {}, "mad_s": {},
                "paired_order": {}, "warmup_order": {}, "status": "OK", "output": expected}
        crow = {"id": cid, "path": rel, "times": {}, "samples_s": {}, "mad_s": {},
                "paired_order": {}, "warmup_order": {}, "status": "OK", "output": expected}
        schedule["cases"][cid] = {}
        for mode in MODES:
            env = lib_bench.mode_env(mode)
            cmds = {"parent": [str(parent_bin), str(ps)], "candidate": [str(candidate_bin), str(cs)]}
            warm = ["parent", "candidate"]
            rng.shuffle(warm)
            for side in warm:
                rc, out, _ = lib_bench.run_once(cmds[side], env, timeout)
                if rc != 0 or out == "TIMEOUT" or out != expected:
                    raise RuntimeError(f"{cid}/{mode}: {side} warm-up failed or output differs")
            def invoke(side):
                return lambda: lib_bench.run_once(cmds[side], env, timeout)
            a, b = invoke("parent"), invoke("candidate")
            plan = calibrate_iterations(a, b, expected, target_s=1.25)
            count = plan["iterations"]
            estimated_calls = 6 + 20 * count
            estimated_seconds = (
                15 * count * statistics.median(plan["pilot_a_s"])
                + 5 * count * statistics.median(plan["pilot_b_s"])
            )
            print(
                f"DIAGNOSTIC_PLAN case={cid} mode={mode} iterations_per_batch={count} "
                f"estimated_subprocess_calls={estimated_calls} "
                f"estimated_seconds={estimated_seconds:.3f}",
                flush=True,
            )
            aa = run_aa_control(a, count, expected)
            paired = run_paired_batches(a, b, count, expected)
            for row, side in ((prow, "a"), (crow, "b")):
                samples = [batch["per_iteration_s"] for batch in paired[side]]
                median, mad = summarize(samples)
                row["times"][mode] = median
                row["samples_s"][mode] = samples
                row["mad_s"][mode] = mad
                row["paired_order"][mode] = paired["paired_order"]
                row["warmup_order"][mode] = warm
            schedule["cases"][cid][mode] = {
                "calibration": plan, "aa": aa, "paired_batches": paired,
                "estimated_subprocess_calls": estimated_calls,
                "estimated_seconds": estimated_seconds,
                "warmup_order": warm, "diagnostic_only": True}
        parent_rows.append(prow)
        candidate_rows.append(crow)
    write_json(output_dir / "diagnostic-parent.json", {"columns": list(MODES), "cases": parent_rows})
    write_json(output_dir / "diagnostic-candidate.json", {"columns": list(MODES), "cases": candidate_rows})
    write_json(output_dir / "diagnostic-paired-schedule.json", schedule)
    print(f"DIAGNOSTIC_EXECUTION_OK cases={len(cases)} modes=4 runs=5")
    return 0

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parent-root", type=Path, required=True)
    ap.add_argument("--candidate-root", type=Path, required=True)
    ap.add_argument("--parent-babyc", type=Path, required=True)
    ap.add_argument("--candidate-babyc", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--seed", type=int, required=True)
    args = ap.parse_args()
    try:
        return run(args.parent_root.resolve(), args.candidate_root.resolve(),
                   args.parent_babyc.resolve(), args.candidate_babyc.resolve(),
                   args.output_dir.resolve(), args.timeout, args.seed)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"PAIRED_EXECUTION_BLOCKED: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
