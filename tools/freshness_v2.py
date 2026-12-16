#!/usr/bin/env python3
"""Freshness v2 analysis (spec Sec.54, Refs #4). Host-only calibre fix:
motion-window hist p95, robust (300ms-lag) jerk, cruise duty stats,
pre-registered sampling-phase attribution, A bounds lock, bin ceiling.
Frozen jerk gate 950 unchanged; attribution never rewrites the primary
leg verdict, it only decides whether a B jerk exceedance counts as a
new V-smooth FAIL type."""
import statistics, sys
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
import panel_score as ps

HIST_BOUNDS_MS = [40, 60, 80, 100, 150, 250, 500, 1000]
BIN_CEILING = 130048          # settings page offset (Sec.53.6)
JERK_GATE = 950
ATTRIBUTION_CAP = 2           # Sec.54.1.2, whole session

def bin_ok(size):
    return size < BIN_CEILING

def hist_p95_bucket(hist):
    total = sum(hist)
    if not total:
        return None
    cum = 0
    for h, bd in zip(hist, HIST_BOUNDS_MS):
        cum += h
        if cum >= 0.95 * total:
            return bd
    return HIST_BOUNDS_MS[-1]

def leg_metrics(rows, i0, i1, eff_v):
    """Cruise-window robust jerk + V duty stats, same cruise definition
    as panel_score.v_seg_smoothness (progress 0.2-0.8, >TOL from eff)."""
    seg = rows[i0:i1 + 1]
    times = [r["tick"] for r in seg]
    pos = ps.anchor_clean(ps.despiked(rows, i0, i1, 0), 0, None)
    start = ps.seg_start(rows, i0, i1, 0)
    dist = abs(eff_v - start)
    sign = 1.0 if eff_v >= start else -1.0
    vel, j = [], 0
    for i in range(len(seg)):
        if j <= i:
            j = i + 1
        while j < len(seg) and times[j] - times[i] < 300:
            j += 1
        if j >= len(seg):
            break
        dt = (times[j] - times[i]) / 1000.0
        if dt > 0:
            vel.append((times[i], (pos[j] - pos[i]) / dt * sign, i))
    cruise = [k for k, (t, v, i) in enumerate(vel)
              if dist > 0 and 0.2 <= (pos[i] - start) * sign / dist <= 0.8
              and abs(pos[i] - eff_v) > ps.TOL[0]]
    cset = set(cruise)
    jerks = []
    for k in cruise:                      # 300ms lag = 3 samples @100ms
        if k - 3 in cset:
            dt = (vel[k][0] - vel[k - 3][0]) / 1000.0
            if dt > 0:
                jerks.append((vel[k][1] - vel[k - 3][1]) / dt)
    duty = [rows[i0 + vel[k][2]]["out"][0] for k in cruise]
    steps = sorted(abs(b - a) for a, b in zip(duty, duty[1:]))
    return {
        "jerk_robust": round((sum(x * x for x in jerks) / len(jerks)) ** 0.5, 1)
                       if jerks else None,
        "cruise_n": len(cruise),
        "duty_mean": round(statistics.mean(duty), 2) if duty else None,
        "duty_sd": round(statistics.pstdev(duty), 2) if len(duty) > 1 else None,
        "duty_step_p95": steps[min(len(steps) - 1, int(0.95 * len(steps)))]
                         if steps else None,
    }

def _median(xs):
    return statistics.median(xs)

def attribute_jerk(leg, baseline, attributed_so_far):
    """Sec.54.1.2: all conditions must hold. Returns (bool, reasons)."""
    why = []
    if leg["jerk"] is None or leg["jerk"] <= JERK_GATE:
        return False, ["no exceedance"]
    if attributed_so_far >= ATTRIBUTION_CAP:
        why.append("attribution cap reached")
    if any(b["jerk"] is None or b["jerk"] > JERK_GATE for b in baseline):
        why.append("baseline not clean")
    if leg["cruise_n"] is None or leg["cruise_n"] > 25:
        why.append("cruise>25")
    if leg["jerk_robust"] is None or leg["jerk_robust"] > JERK_GATE:
        why.append("robust jerk>950")
    if abs(leg["duty_mean"] - _median([b["duty_mean"] for b in baseline])) > 1.0:
        why.append("duty mean not equivalent")
    if leg["duty_sd"] > _median([b["duty_sd"] for b in baseline]) + 1.0:
        why.append("duty sd not equivalent")
    if leg["duty_step_p95"] > _median([b["duty_step_p95"] for b in baseline]) + 0.5:
        why.append("duty step not equivalent")
    if leg["delay_rev"] is None or leg["delay_rev"] > 500:
        why.append("delay fail")
    if leg["pause_rev"] != 0:
        why.append("pause fail")
    if leg["cv"] is None or leg["cv"] > 0.15:
        why.append("cv fail")
    if leg["reverse"]:
        why.append("reverse")
    return (not why), why

def lock_bounds(a_rounds):
    """Sec.53.4 non-inferiority bounds from A repeatability (per traj)."""
    def bound(key, floor):
        xs = [r[key] for r in a_rounds]
        return max(xs) + max(floor, max(xs) - min(xs))
    out = {"tick_p95_bound": bound("tick_p95", 5),
           "tick_max_bound": bound("tick_max", 20),
           "bm_gap_bound": max(r["bm_gap_max"] for r in a_rounds) + 50,
           "frame_p95_bound": [], "age_p95_bound": []}
    for ax in range(3):
        for key, floor in (("frame_p95", 10), ("age_p95", 10)):
            xs = [r[key][ax] for r in a_rounds]
            out[key + "_bound"].append(max(xs) + max(floor, max(xs) - min(xs)))
    return out
