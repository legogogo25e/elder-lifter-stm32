#!/usr/bin/env python3
"""Freshness v3 analysis (spec Sec.55, Refs #4). Fixes the v2 frame-hist
bucket-granularity asymmetry: firmware hist is now 18 fine buckets
(25 ms wide in the 100-350 ms key zone) and the A-arm frame p95 is
bucketed with the identical edges/definition before the unchanged
bound formula (max + max(10 ms, range)) is applied. Quantization error
is <=25 ms on both sides; gates are not relaxed (jerk 950 and the
Sec.54.1.2 attribution cap of 2 legs are unchanged, in freshness_v2).
"""
import sys
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
from freshness_v2 import bin_ok, BIN_CEILING, JERK_GATE, ATTRIBUTION_CAP  # noqa: F401
from freshness_v2 import leg_metrics, attribute_jerk  # noqa: F401

HIST_EDGES_MS = [40, 60, 80, 100, 125, 150, 175, 200, 225, 250,
                 275, 300, 325, 350, 400, 500, 750]
HIST_BOUNDS_MS = HIST_EDGES_MS + [1000]   # bucket upper labels, 18 buckets

def hist_bucket_ms(ms):
    b = 0
    while b < len(HIST_EDGES_MS) and ms >= HIST_EDGES_MS[b]:
        b += 1
    return b

def bucketize(intervals_ms):
    hist = [0] * len(HIST_BOUNDS_MS)
    for ms in intervals_ms:
        hist[hist_bucket_ms(ms)] += 1
    return hist

def hist_p95_bucket(hist):
    """Bucket-upper p95: first bucket whose cumulative count reaches
    95% of total. Identical definition for A (bucketized POLL
    intervals) and B (firmware hist)."""
    total = sum(hist)
    if not total:
        return None
    cum = 0
    for h, bd in zip(hist, HIST_BOUNDS_MS):
        cum += h
        if cum >= 0.95 * total:
            return bd
    return HIST_BOUNDS_MS[-1]

def bucketed_p95(intervals_ms):
    return hist_p95_bucket(bucketize(intervals_ms))

def lock_bounds_v3(a_rounds):
    """Sec.53.4 non-inferiority bounds; frame uses symmetric bucketed
    p95 (Sec.55.1), all other formulas unchanged."""
    def bound(key, floor):
        xs = [r[key] for r in a_rounds]
        return max(xs) + max(floor, max(xs) - min(xs))
    out = {"tick_p95_bound": bound("tick_p95", 5),
           "tick_max_bound": bound("tick_max", 20),
           "bm_gap_bound": max(r["bm_gap_max"] for r in a_rounds) + 50,
           "frame_p95_bound": [], "age_p95_bound": []}
    for ax in range(3):
        xs = [r["frame_p95_bucket"][ax] for r in a_rounds]
        out["frame_p95_bound"].append(max(xs) + max(10, max(xs) - min(xs)))
        xs = [r["age_p95"][ax] for r in a_rounds]
        out["age_p95_bound"].append(max(xs) + max(10, max(xs) - min(xs)))
    return out
