"""Diagnostic PERF primitives; not a replacement for the canonical gate."""
import math
import statistics

def batch(run_once, count, expected):
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError("invalid iteration count")
    samples = []
    for _ in range(count):
        rc, output, elapsed = run_once()
        if rc != 0 or output != expected:
            raise RuntimeError("benchmark execution or output mismatch")
        if not math.isfinite(elapsed) or elapsed <= 0:
            raise ValueError("invalid duration")
        samples.append(elapsed)
    total = math.fsum(samples)
    if total < 1.0:
        raise RuntimeError("batch below one second; recalibrate both sides")
    return {"iterations": count, "samples_s": samples, "total_s": total,
            "per_iteration_s": total / count}

def classify_aa(left, right):
    if len(left) != 5 or len(right) != 5:
        raise ValueError("five paired batches required")
    counts = {row["iterations"] for row in left + right}
    if len(counts) != 1:
        raise ValueError("unequal iteration counts")
    def metrics(rows):
        values = []
        for row in rows:
            samples = row["samples_s"]
            if len(samples) != row["iterations"] or any(
                not math.isfinite(x) or x <= 0 for x in samples
            ):
                raise ValueError("invalid raw samples")
            total = math.fsum(samples)
            if total < 1:
                raise ValueError("short batch")
            values.append(total / row["iterations"])
        median = statistics.median(values)
        mad = statistics.median(abs(x-median) for x in values)
        return median, 100 * mad / median
    a, am = metrics(left)
    b, bm = metrics(right)
    delta = 100 * abs(b-a) / a
    return {"left_mad_pct": am, "right_mad_pct": bm, "delta_pct": delta,
            "status": "PASS" if max(am, bm, delta) <= 5 else "UNRELIABLE"}
