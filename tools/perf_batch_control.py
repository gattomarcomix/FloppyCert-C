"""Diagnostic paired-batch and A/A primitives for PERF measurement.

This module is not wired into the production gate until owner review and validation.
"""
import math
import statistics


def _sample(run_once, expected):
    result = run_once()
    if not isinstance(result, tuple) or len(result) != 3:
        raise ValueError("runner must return (return_code, output, elapsed_seconds)")
    rc, output, elapsed = result
    if rc != 0 or output != expected:
        raise RuntimeError("benchmark execution or output mismatch")
    if not isinstance(elapsed, (int, float)) or not math.isfinite(elapsed) or elapsed <= 0:
        raise ValueError("invalid measured duration")
    return float(elapsed)


def calibrate_iterations(run_a, run_b, expected, target_s=1.0,
                         pilot_count=3, max_iterations=100000):
    """Choose one shared iteration count using the slower side's pilot median."""
    if target_s < 1.0:
        raise ValueError("target duration must be at least one second")
    if not isinstance(pilot_count, int) or pilot_count < 1:
        raise ValueError("invalid pilot count")
    if not isinstance(max_iterations, int) or max_iterations < 1:
        raise ValueError("invalid iteration cap")
    pilots_a = [_sample(run_a, expected) for _ in range(pilot_count)]
    pilots_b = [_sample(run_b, expected) for _ in range(pilot_count)]
    median_a = statistics.median(pilots_a)
    median_b = statistics.median(pilots_b)
    count = max(1, math.ceil(target_s / min(median_a, median_b)))
    if count > max_iterations:
        raise RuntimeError("calibrated iteration count exceeds safety cap")
    return {
        "iterations": count,
        "target_s": float(target_s),
        "pilot_a_s": pilots_a,
        "pilot_b_s": pilots_b,
        "estimated_a_s": count * median_a,
        "estimated_b_s": count * median_b,
    }


def _batch(run_once, count, expected, target_s):
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError("invalid iteration count")
    samples = [_sample(run_once, expected) for _ in range(count)]
    total = math.fsum(samples)
    if total < target_s:
        raise RuntimeError("measured batch below target duration")
    return {
        "iterations": count,
        "samples_s": samples,
        "total_s": total,
        "per_iteration_s": total / count,
    }


def run_paired_batches(run_a, run_b, count, expected, pairs=5, target_s=1.0):
    """Run equal-count batches in alternating A/B order and retain raw samples."""
    if not isinstance(pairs, int) or isinstance(pairs, bool) or pairs != 5:
        raise ValueError("exactly five paired batches are required")
    if target_s < 1.0:
        raise ValueError("target duration must be at least one second")
    left, right, order = [], [], []
    for index in range(pairs):
        if index % 2 == 0:
            a = _batch(run_a, count, expected, target_s)
            b = _batch(run_b, count, expected, target_s)
            order.append("A_THEN_B")
        else:
            b = _batch(run_b, count, expected, target_s)
            a = _batch(run_a, count, expected, target_s)
            order.append("B_THEN_A")
        left.append(a)
        right.append(b)
    return {"a": left, "b": right, "paired_order": order}


def classify_aa(left, right, paired_order):
    """PASS only when both sides' relative MAD and paired median delta are <=5%."""
    if len(left) != 5 or len(right) != 5 or len(paired_order) != 5:
        raise ValueError("five paired batches required")
    if paired_order != ["A_THEN_B", "B_THEN_A", "A_THEN_B",
                        "B_THEN_A", "A_THEN_B"]:
        raise ValueError("paired order is not balanced")
    counts = {row["iterations"] for row in left + right}
    if len(counts) != 1:
        raise ValueError("unequal iteration counts")

    def metrics(rows):
        values = []
        for row in rows:
            samples = row["samples_s"]
            if len(samples) != row["iterations"] or any(
                not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0
                for x in samples
            ):
                raise ValueError("invalid raw samples")
            total = math.fsum(samples)
            if total < 1.0:
                raise ValueError("short batch")
            values.append(total / row["iterations"])
        median = statistics.median(values)
        mad = statistics.median(abs(x - median) for x in values)
        return median, 100.0 * mad / median

    median_a, mad_a = metrics(left)
    median_b, mad_b = metrics(right)
    delta = 100.0 * abs(median_b - median_a) / median_a
    status = "PASS" if max(mad_a, mad_b, delta) <= 5.0 else "UNRELIABLE"
    return {
        "left_median_s": median_a,
        "right_median_s": median_b,
        "left_mad_pct": mad_a,
        "right_mad_pct": mad_b,
        "delta_pct": delta,
        "paired_order": list(paired_order),
        "status": status,
    }


def run_aa_control(run_once, count, expected, pairs=5, target_s=1.0):
    """Run both sides against the same executable/callback."""
    paired = run_paired_batches(
        run_once, run_once, count, expected, pairs=pairs, target_s=target_s
    )
    result = classify_aa(paired["a"], paired["b"], paired["paired_order"])
    result["a"] = paired["a"]
    result["b"] = paired["b"]
    return result
