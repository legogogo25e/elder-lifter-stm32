#!/usr/bin/env python3
"""Analyze Elder Lifter BM logs (TF JSON lines or raw UART text).

Usage: analyze_bm.py <logfile> [--json]
Outputs per-segment anchor errors (STOP lines + FinishMotion), SPREAD,
continuity pauses (>=300 ms encoder-unchanged with |err|>tolerance),
encoder-stale signatures, and per-axis statistics. Tolerances V100/H30/T20.
"""
import json, re, sys, math

TOL = {1: 100, 2: 30, 3: 20}
VMAX = {1: 2900, 2: 1750, 3: 100}
BM_RE = re.compile(r"BM,(\d+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+)")
STOP_RE = re.compile(r"STOP (\d) t=(\d+) err=([\d.\-]+) (OK|FAIL)")
SPREAD_RE = re.compile(r"SPREAD (\d+) ms")
FIN_RE = re.compile(r"FinishMotion Encoder Data: ver:([\d.\-]+), hor:([\d.\-]+), tilt:([\d.\-]+)")
SEG_RE = re.compile(r"seg:([\d,\-]+)")

def _median(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

def _percentile(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * q
    f = int(math.floor(k))
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)

def _rms(xs):
    if not xs:
        return None
    return math.sqrt(sum(x * x for x in xs) / len(xs))

def _clean_glitches(pos, ax):
    """Replace short encoder glitch runs (e.g. V=1671 for 1-4 samples).

    A run of equal values is a glitch when it deviates from the flank
    midpoint by >1*tolerance while the flanks stay mutually consistent.
    Persistent jumps (stale-read steps) fail the flank-consistency test
    and are kept.
    """
    cleaned = list(pos)
    removed = 0
    runs = []
    for i, p in enumerate(pos):
        if runs and runs[-1][0] == p:
            runs[-1][2] = i
        else:
            runs.append([p, i, i])
    for k in range(1, len(runs) - 1):
        c, a_i, b_i = runs[k]
        if b_i - a_i + 1 > 4:
            continue
        a = cleaned[runs[k - 1][2]]
        b = runs[k + 1][0]
        dev_mid = abs(c - (a + b) / 2.0)
        if dev_mid > TOL[ax] and abs(b - a) <= max(2 * TOL[ax], dev_mid):
            for i in range(a_i, b_i + 1):
                frac = (i - (a_i - 1)) / (b_i - a_i + 2)
                cleaned[i] = a + (b - a) * frac
            removed += b_i - a_i + 1
    return cleaned, removed

def _segment_smoothness(seg_rows, ax, seg_idx):
    """Smoothness metrics for one axis in one segment (rows up to FinishMotion)."""
    out = {"segment": seg_idx, "axis": ax, "samples": len(seg_rows)}
    if len(seg_rows) < 4:
        out.update({"traveled": False, "glitches_removed": 0, "cruise_samples": 0,
                    "cruise_median_vel": None, "vel_cv": None, "vel_p95_p5_over_median": None,
                    "jerk_rms": None, "pause_count": 0, "pause_total_ms": 0, "pause_longest_ms": 0,
                    "duty_jump_rms": None, "duty_zero_transitions": 0, "duty_zero_samples": 0})
        return out, [], [], []
    times = [r["t"] for r in seg_rows]
    pos, glitches = _clean_glitches([r["pos"][ax] for r in seg_rows], ax)
    start_pos, target = pos[0], seg_rows[-1]["tgt"][ax]
    distance = abs(target - start_pos)
    sign = 1.0 if target >= start_pos else -1.0
    traveled = distance >= 5 * TOL[ax]
    # 300 ms forward sliding-window velocity (counts/s), along travel direction
    vel = []  # (t, v_along, row_idx)
    j = 0
    for i in range(len(seg_rows)):
        if j <= i:
            j = i + 1
        while j < len(seg_rows) and times[j] - times[i] < 300:
            j += 1
        if j >= len(seg_rows):
            break
        dt = (times[j] - times[i]) / 1000.0
        if dt > 0:
            vel.append((times[i], (pos[j] - pos[i]) / dt * sign, i))
    cruise = []
    if traveled and distance > 0:
        for (t, v, i) in vel:
            progress = (pos[i] - start_pos) * sign / distance
            if 0.2 <= progress <= 0.8 and abs(seg_rows[i]["err"][ax]) > TOL[ax]:
                cruise.append((t, v, i))
    cruise_vels = [v for (_, v, _) in cruise]
    med = _median(cruise_vels)
    vel_cv = vel_spread = jerk_rms = None
    jerks = []
    if cruise_vels and med and med > 0:
        mean = sum(cruise_vels) / len(cruise_vels)
        if mean > 0:
            var = sum((v - mean) ** 2 for v in cruise_vels) / len(cruise_vels)
            vel_cv = math.sqrt(var) / mean
        vel_spread = (_percentile(cruise_vels, 0.95) - _percentile(cruise_vels, 0.05)) / med
        cruise_set = {i for (_, _, i) in cruise}
        for k in range(1, len(vel)):
            if vel[k][2] in cruise_set and vel[k - 1][2] in cruise_set:
                dt = (vel[k][0] - vel[k - 1][0]) / 1000.0
                if dt > 0:
                    jerks.append((vel[k][1] - vel[k - 1][1]) / dt)
        jerk_rms = _rms(jerks)
    # smoothness pauses: started, |err|>tol, v_along < 10% of cruise median for >=300 ms
    pauses = []
    if med and med > 0:
        thr = 0.1 * med
        dts = [vel[k][0] - vel[k - 1][0] for k in range(1, len(vel))]
        dt_med = _median(dts) or 100
        started, run_first, run_last = False, None, None
        for (t, v, i) in vel:
            if v >= thr:
                started = True
            low = started and abs(seg_rows[i]["err"][ax]) > TOL[ax] and v < thr
            if low:
                if run_first is None:
                    run_first = t
                run_last = t
            elif run_first is not None:
                dur = (run_last - run_first) + dt_med
                if dur >= 300:
                    pauses.append(dur)
                run_first = run_last = None
        if run_first is not None:
            dur = (run_last - run_first) + dt_med
            if dur >= 300:
                pauses.append(dur)
    # settle time: LAST entry into final +-2 counts sustained
    # >=500 ms (frozen oracle since 2026-12-11 22:44 HKT, spec
    # Sec.20; X-type pass-through no longer counts). First-dwell
    # (old definition) kept alongside for dual-calibre reporting.
    settle_ms = None
    settle_first_dwell_ms = None
    if seg_rows:
        final_pos = seg_rows[-1]["pos"][ax]
        t0 = seg_rows[0]["t"]
        run_start = None
        for r in seg_rows:
            if abs(r["pos"][ax] - final_pos) <= 2:
                if run_start is None:
                    run_start = r["t"]
                if r["t"] - run_start >= 500:
                    settle_first_dwell_ms = run_start - t0
                    break
            else:
                run_start = None
        last_out = -1
        for k, r in enumerate(seg_rows):
            if abs(r["pos"][ax] - final_pos) > 2:
                last_out = k
        if last_out + 1 < len(seg_rows):
            run_t = seg_rows[last_out + 1]["t"]
            if seg_rows[-1]["t"] - run_t >= 500:
                settle_ms = run_t - t0
    duties = [r["out"][ax] for r in seg_rows]
    jumps = [duties[k] - duties[k - 1] for k in range(1, len(duties))]
    out.update({
        "traveled": traveled, "distance": round(distance, 1), "glitches_removed": glitches,
        "cruise_samples": len(cruise_vels),
        "cruise_median_vel": round(med, 1) if med else None,
        "vel_cv": round(vel_cv, 3) if vel_cv is not None else None,
        "vel_p95_p5_over_median": round(vel_spread, 3) if vel_spread is not None else None,
        "jerk_rms": round(jerk_rms, 1) if jerk_rms is not None else None,
        "pause_count": len(pauses), "pause_total_ms": int(sum(pauses)),
        "pause_longest_ms": int(max(pauses)) if pauses else 0,
        "duty_jump_rms": round(_rms(jumps), 2) if jumps else None,
        "duty_zero_transitions": sum(1 for k in range(1, len(duties)) if duties[k - 1] != 0 and duties[k] == 0),
        "duty_zero_samples": sum(1 for d in duties if d == 0),
        "settle_time_ms": settle_ms,
        "settle_time_first_dwell_ms": settle_first_dwell_ms,
        "cv_confidence": "low" if len(cruise_vels) < 20 else "ok",
    })
    norm_vels = [v / med for v in cruise_vels] if med and med > 0 else []
    return out, jerks, jumps, norm_vels

def compute_smoothness(rows, fins):
    bounds = [f["row_idx"] for f in fins]
    seg_ranges, prev = [], 0
    for b in bounds:
        seg_ranges.append((prev, b))
        prev = b
    if prev < len(rows):
        seg_ranges.append((prev, len(rows)))
    if not seg_ranges and rows:
        seg_ranges = [(0, len(rows))]
    smoothness = {}
    for ax in (1, 2, 3):
        per_seg, all_jerks, all_jumps, all_norm = [], [], [], []
        for si, (a, b) in enumerate(seg_ranges):
            m, jerks, jumps, norm = _segment_smoothness(rows[a:b], ax, si)
            per_seg.append(m)
            all_jerks += jerks
            all_jumps += jumps
            all_norm += norm
        overall = {
            "glitches_removed": sum(m["glitches_removed"] for m in per_seg),
            "pause_count": sum(m["pause_count"] for m in per_seg),
            "pause_total_ms": sum(m["pause_total_ms"] for m in per_seg),
            "pause_longest_ms": max([m["pause_longest_ms"] for m in per_seg], default=0),
            "jerk_rms": round(_rms(all_jerks), 1) if all_jerks else None,
            "duty_jump_rms": round(_rms(all_jumps), 2) if all_jumps else None,
            "duty_zero_transitions": sum(m["duty_zero_transitions"] for m in per_seg),
            "vel_cv_normalized": None, "vel_p95_p5_over_median_normalized": None,
        }
        if all_norm:
            mean = sum(all_norm) / len(all_norm)
            med = _median(all_norm)
            if mean > 0:
                var = sum((v - mean) ** 2 for v in all_norm) / len(all_norm)
                overall["vel_cv_normalized"] = round(math.sqrt(var) / mean, 3)
            if med:
                overall["vel_p95_p5_over_median_normalized"] = round(
                    (_percentile(all_norm, 0.95) - _percentile(all_norm, 0.05)) / med, 3)
        smoothness[ax] = {"per_segment": per_seg, "overall": overall}
    return smoothness

def texts(path):
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                out.append(json.loads(line).get("text", ""))
                continue
            except Exception:
                pass
        out.append(line)
    return out

def main():
    path = sys.argv[1]
    as_json = "--json" in sys.argv
    rows, stops, spreads, fins, segs = [], [], [], [], []
    for t in texts(path):
        m = BM_RE.search(t)
        if m:
            v = [float(x) for x in m.groups()]
            rows.append({"t": int(v[0]),
                         "pos": {1: v[1], 2: v[5], 3: v[9]},
                         "tgt": {1: v[2], 2: v[6], 3: v[10]},
                         "out": {1: v[3], 2: v[7], 3: v[11]},
                         "err": {1: v[4], 2: v[8], 3: v[12]}})
            continue
        m = STOP_RE.search(t)
        if m:
            stops.append({"axis": int(m.group(1)), "t": int(m.group(2)), "err": float(m.group(3)), "ok": m.group(4) == "OK"})
            continue
        m = SPREAD_RE.search(t)
        if m:
            spreads.append(int(m.group(1)))
            continue
        m = FIN_RE.search(t)
        if m:
            fins.append({"t": rows[-1]["t"] if rows else None, "pos": {1: float(m.group(1)), 2: float(m.group(2)), 3: float(m.group(3))}, "row_idx": len(rows)})
            continue
        m = SEG_RE.search(t)
        if m:
            segs.append(m.group(1))
    # pauses: per axis, encoder unchanged spans with |err|>tol after first nonzero output
    pauses, stale = [], []
    boundaries = {f["row_idx"] for f in fins}
    for ax in (1, 2, 3):
        started, run_start, run_pos, prev = False, None, None, None
        for idx, r in enumerate(rows):
            if idx in boundaries or (prev is not None and r["tgt"][ax] != prev["tgt"][ax]):
                started, run_start, prev = False, None, None  # segment boundary: reset pause state
            if r["out"][ax] != 0:
                started = True
            if prev is not None and started and r["pos"][ax] == prev["pos"][ax]:
                if run_start is None:
                    run_start, run_pos = prev["t"], prev["pos"][ax]
            else:
                if run_start is not None:
                    dur = r["t"] - run_start
                    if dur >= 300 and abs(prev["err"][ax]) > TOL[ax]:
                        pauses.append({"axis": ax, "start": run_start, "dur": dur, "err": prev["err"][ax]})
                    jump = abs(r["pos"][ax] - run_pos)
                    if dur >= 300 and jump > VMAX[ax] * 0.3:
                        stale.append({"axis": ax, "start": run_start, "dur": dur, "jump": jump})
                    run_start = None
            prev = r
    stats = {}
    for ax in (1, 2, 3):
        es = [abs(s["err"]) for s in stops if s["axis"] == ax]
        if es:
            stats[ax] = {"n": len(es), "mean": round(sum(es)/len(es), 1), "max": max(es),
                         "rms": round(math.sqrt(sum(e*e for e in es)/len(es)), 1),
                         "in_tol": sum(1 for e in es if e <= TOL[ax])}
    result = {"bm_rows": len(rows), "segments": len(fins), "stops": stops, "spreads": spreads,
              "finishes": fins, "pauses": pauses, "stale": stale, "stats": stats,
              "smoothness": compute_smoothness(rows, fins)}
    if as_json:
        print(json.dumps(result, indent=1))
        return
    print(f"BM rows: {len(rows)}  segments(FinishMotion): {len(fins)}  STOPs: {len(stops)}")
    print("STOP errors:")
    for s in stops:
        print(f"  axis{s['axis']} t={s['t']} err={s['err']:.0f} {'OK' if s['ok'] else 'FAIL'}")
    print(f"SPREADs: {spreads}")
    print(f"Pauses >=300ms: {len(pauses)}")
    for p in pauses:
        print(f"  axis{p['axis']} start={p['start']} dur={p['dur']}ms err={p['err']:.0f}")
    print(f"Stale signatures: {len(stale)}")
    for s in stale:
        print(f"  axis{s['axis']} start={s['start']} dur={s['dur']}ms jump={s['jump']:.0f}")
    print(f"Stats: {stats}")
    print("Smoothness (300ms window velocity; cruise = 20-80% progress, |err|>tol):")
    for ax in (1, 2, 3):
        sm = result["smoothness"][ax]
        ov = sm["overall"]
        print(f"  axis{ax} overall: glitches_removed={ov['glitches_removed']} pauses={ov['pause_count']} "
              f"pause_total={ov['pause_total_ms']}ms longest={ov['pause_longest_ms']}ms "
              f"jerk_rms={ov['jerk_rms']} duty_jump_rms={ov['duty_jump_rms']} "
              f"duty_zero_transitions={ov['duty_zero_transitions']} vel_cv_norm={ov['vel_cv_normalized']} "
              f"vel_p95_p5_norm={ov['vel_p95_p5_over_median_normalized']}")
        for m in sm["per_segment"]:
            print(f"    seg{m['segment']}: traveled={m['traveled']} cruise_n={m['cruise_samples']} "
                  f"med_vel={m['cruise_median_vel']} cv={m['vel_cv']} p95_p5={m['vel_p95_p5_over_median']} "
                  f"jerk_rms={m['jerk_rms']} pauses={m['pause_count']} ({m['pause_total_ms']}ms, longest {m['pause_longest_ms']}ms) "
                  f"duty_jump_rms={m['duty_jump_rms']} zero_trans={m['duty_zero_transitions']} glitches={m['glitches_removed']}")

if __name__ == "__main__":
    main()
