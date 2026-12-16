#!/usr/bin/env python3
"""Whole-trajectory repeat scoring (frozen oracle 2026-12-04, V start-delay
gate 500 ms since 2026-12-10) + SCORE cross-check.

Merges the former acceptance-rerun score.py (settle landing, advance errors,
validity) with tools/analyze_bm.py smoothness, and cross-checks on-device
SCORE lines when present. Host values are authoritative; SCORE mismatches
are flagged, never silently accepted.

Usage: panel_score.py <tf_log> <run_name> <waypoints_json> [--json]
Waypoints: [[v,h,t],...] commanded targets in panel order.
"""
import json, re, subprocess, sys, os

TOL = [100, 30, 20]
LO = [0, 0, 75]
HI = [14733, 6023, 369]

# Frozen oracle, AGENTS.md section 3 (gate changed 300 -> 500 ms on
# 2026-12-10, user-approved, Refs #4): V start delay <=500 ms per leg.
# Measurand UNCHANGED: position-change delay -- despiked V first moves
# >=3 counts from the segment start (BM 100 ms tick quantum). The 300 ms
# gate was set on OUTPUT delay (calibration firmware's "0"), while the
# same firmware's position-change delay was 397/497 ms; 500 ms is the
# smallest round value (5 BM ticks) containing 497 ms and still fails
# the >=584 ms tail. See
# docs/superpowers/measurements/2026-12-10-v-delay-gate-reevaluation.md.
V_START_DELAY_GATE_MS = 500


# Oracle revision (spec Sec.44, user-approved 2026-12-16 13:09 HKT,
# Refs #4): anchor segment-planner semantics (segplan) make the old
# whole-leg spread / leg-start delay / unexempted pause gates
# structurally fail correct hold behaviour. Revised measurands,
# gates derived from the ABAB B-arm distribution (spec Sec.44.2;
# spread/delay numeric values UNCHANGED, not widened to guarantee
# pass -- panel-up/Small spread_final and panel-down errV remain
# known-defect FAILs). Old fields are retained alongside (dual
# calibre); history is not rewritten.
SPREAD_FINAL_GATE_MS = 500
ANCH_DEV_H_GATE = 90
ANCH_DEV_T_GATE = 60
HOLD_H_GATE = 30
HOLD_T_GATE = 25
V_DELAY_REV_GATE_MS = 500
PAUSE_CRAWL_SPEED_MAX = 100  # counts/s, planned V segment speed


# Scorer evidence gates (spec Sec.52, user-approved 2026-12-16,
# Refs #4): three-state verdicts. FAIL = proven violation, retained
# under truncation/missing evidence; INCONCLUSIVE = evidence
# missing; PASS = every gate evidenced; VACUOUS = gate not
# applicable (true single-axis spread, no anchor/hold segment),
# listed explicitly, never counted as evidence. Gate VALUES and
# judging order unchanged; old pass booleans dual-reported during
# transition. Forward-effective; history not rewritten, selective
# recomputation must cite scorer_version.
SCORER_VERSION = "panel-score-2026-12-16-evidence-v1"
CV_MIN_CRUISE_SAMPLES = 20


def three_state(gates):
    """Aggregate per-gate states: FAIL > INCONCLUSIVE > PASS."""
    vals = list(gates.values()) if isinstance(gates, dict) else list(gates)
    if "FAIL" in vals:
        return "FAIL"
    if "INCONCLUSIVE" in vals or not vals:
        return "INCONCLUSIVE"
    return "PASS"


def smoothness_gate_state(cruise_samples, value, gate, traveled):
    """CV/jerk evidence: cruise samples <20 is INCONCLUSIVE
    (AGENTS Sec.3, implemented Sec.52); untraveled V is VACUOUS."""
    if not traveled:
        return "VACUOUS"
    if cruise_samples is None or cruise_samples < CV_MIN_CRUISE_SAMPLES:
        return "INCONCLUSIVE"
    if value is None:
        return "INCONCLUSIVE"
    return "PASS" if value <= gate else "FAIL"


def _gate_state(value, gate, evidence=True, vacuous=False):
    if vacuous:
        return "VACUOUS"
    if value is None or not evidence:
        return "INCONCLUSIVE"
    return "PASS" if value <= gate else "FAIL"


def v_start_delay_pass(delay_ms):
    """Per-leg verdict under the frozen gate: True if delay_ms <= gate,
    False if over, None if no measurement (segment not traveled / no
    first move observed). A 0 ms reading is a glitch artifact, not
    evidence; it is reported as measured and left to the analysis
    rules, not special-cased here."""
    if delay_ms is None:
        return None
    return delay_ms <= V_START_DELAY_GATE_MS
BM_RE = re.compile(r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)")
SET_RE = re.compile(r"set target ver:(-?\d+), hor:(-?\d+), tilt:(-?\d+)")
FIN_RE = re.compile(r"FinishMotion Encoder Data: ver:(-?\d+), hor:(-?\d+), tilt:(-?\d+)")
REACH_UP_RE = re.compile(r"repeat move up waypoint(\d+) reach")
REACH_DN_RE = re.compile(r"repeat move down waypoint(\d+) reach")
PHASE_RE = re.compile(r"PHASE plan n=(\d+) t_raw=(-?[\d.]+) extend=(-?[\d.]+) t_phase=(-?[\d.]+)(?: leadV=(-?[\d.]+))? leadH=(-?[\d.]+) leadT=(-?[\d.]+) vV=(-?[\d.]+) vH=(-?[\d.]+) vT=(-?[\d.]+) speed=(-?[\d.]+)(?: segplan=(-?[\d.]+) seg_total=(-?[\d.]+))?")
SCORE_RE = re.compile(r"SCORE,seg=(-?\d+),tgt=(-?\d+)/(-?\d+)/(-?\d+),v_delay=(-?\d+),v_cv=(-?\d+),v_jerk=(-?\d+),v_pauses=(-?\d+),v_pause_ms=(-?\d+),v_n=(-?\d+),err=(-?\d+)/(-?\d+)/(-?\d+),settle=(-?\d+)/(-?\d+)/(-?\d+),spread=(-?\d+),fin_err=(-?\d+)/(-?\d+)/(-?\d+),settled=([01])([01])([01]),glitch=(-?\d+)")

def clamp(t):
    return [min(max(t[i], LO[i]), HI[i]) for i in range(3)]


def _h_cap(speed):
    # Firmware b1_h_cruise(pct).
    if speed <= 30.5:
        return 550.0
    if speed >= 99.5:
        return 1700.0
    return 900.0


def seg_plan(wps, eff, t_raw_ms, speed):
    """Reconstruct the anchor segment plan (spec Sec.43/44) from
    geometry only: anchors by direction (eff == clamped last
    waypoint -> up, eff == clamped first -> down), segment times
    Dk=max(300, |dV|/vVplan, |dH|/Hcap, |dT|/80) ms with
    vVplan=sum|dV|/t_raw. Returns None if direction or t_raw is
    unknown. Final-segment lead extension is not part of the
    segment bounds (firmware ph_seg_compute)."""
    if not wps or not t_raw_ms or t_raw_ms <= 0:
        return None
    if list(eff) == clamp(wps[-1]):
        seq, start = wps[1:], wps[0]
    elif list(eff) == clamp(wps[0]):
        seq, start = list(reversed(wps[:-1])), wps[-1]
    else:
        return None
    if not seq:
        return None
    anchors = [clamp(w) for w in seq]
    startc = clamp(start)
    path_v = 0.0
    prev = startc
    for a in anchors:
        path_v += abs(a[0] - prev[0])
        prev = a
    if path_v <= 0:
        return None
    v_vplan = path_v / (t_raw_ms / 1000.0)
    caps = [v_vplan, _h_cap(speed), 80.0]
    seg_ms, deltas, prev = [], [], startc
    for a in anchors:
        d = [a[i] - prev[i] for i in range(3)]
        deltas.append(d)
        seg_ms.append(max([300.0] + [abs(d[i]) / caps[i] * 1000.0
                                      for i in range(3)]))
        prev = a
    bounds = [0.0]
    for dk in seg_ms:
        bounds.append(bounds[-1] + dk)
    return {"anchors": anchors, "start": startc, "deltas": deltas,
            "seg_ms": seg_ms, "bounds_ms": bounds,
            "v_seg_speed": [abs(deltas[k][0]) / (seg_ms[k] / 1000.0)
                            for k in range(len(seg_ms))],
            "v_vplan": v_vplan}

def load(path):
    rows, events, scores = [], [], []
    bad = 0
    build = False
    for ln, line in enumerate(open(path, encoding="utf-8", errors="replace")):
        line = line.strip()
        if not line:
            continue
        try:
            j = json.loads(line)
            text = j.get("text", "")
            up = j.get("uptime_ms")
            typ = j.get("type")
        except Exception:
            bad += 1
            text, up, typ = line, None, None
        if "BUILD elder-" in text:
            build = True
        m = SCORE_RE.search(text)
        if m:
            g = [int(x) for x in m.groups()]
            scores.append({"seg": g[0], "tgt": g[1:4], "v_delay": g[4],
                           "v_cv": g[5] / 1000.0, "v_jerk": g[6],
                           "v_pauses": g[7], "v_pause_ms": g[8], "v_n": g[9],
                           "err": g[10:13], "settle": g[13:16],
                           "spread": g[16], "fin_err": g[17:20],
                           "settled": g[20:23], "glitch": g[23], "up": up,
                           "line": ln})
            continue
        m = BM_RE.search(text)
        if m:
            v = [float(x) for x in m.groups()]
            rows.append({"tick": int(v[0]), "up": up, "line": ln,
                         "pos": [v[1], v[5], v[9]], "tgt": [v[2], v[6], v[10]],
                         "out": [v[3], v[7], v[11]], "err": [v[4], v[8], v[12]]})
            continue
        events.append({"up": up, "line": ln, "type": typ, "text": text})
    return rows, events, scores, bad, build

def row_at_uptime(rows, up):
    best = None
    for r in rows:
        if r["up"] is not None and r["up"] <= up:
            best = r
        elif r["up"] is not None and r["up"] > up:
            break
    return best

def despiked(rows, i0, i1, ax):
    # Same run-based glitch cleaning as analyze_bm._clean_glitches,
    # except the interior run cap is 16, not 4: round 4 showed the V
    # encoder returning 1671 for up to 9 consecutive samples (~900 ms),
    # so the <=4 cap left 5-16 sample glitch runs uncleaned (a fake
    # terminal pause, and seg 4 v_jerk off by 13-19%). A genuine run
    # deviating >tolerance from agreeing flanks would require the axis
    # to teleport away and back, so the flank-consistency test (not
    # the length cap) is the real guard. Edge runs are deliberately
    # NOT cleaned here: during motion, consecutive samples legitimately
    # differ by >1 tolerance, so a blind edge rule corrupts moving
    # tails. Segment starts use the median of the first 3 cleaned
    # samples (seg_start), and settle finals use the FinishMotion
    # anchor (settle / anchor_clean), both defined so the device
    # applies the identical rule.
    pos = [rows[i]["pos"][ax] for i in range(i0, i1 + 1)]
    cleaned = list(pos)
    runs = []
    for i, p in enumerate(pos):
        if runs and runs[-1][0] == p:
            runs[-1][2] = i
        else:
            runs.append([p, i, i])
    for k in range(1, len(runs) - 1):
        c, a_i, b_i = runs[k]
        if b_i - a_i + 1 > 16:
            continue
        a = cleaned[runs[k - 1][2]]
        b = runs[k + 1][0]
        dev_mid = abs(c - (a + b) / 2.0)
        if dev_mid > TOL[ax] and abs(b - a) <= max(2 * TOL[ax], dev_mid):
            for i in range(a_i, b_i + 1):
                frac = (i - (a_i - 1)) / (b_i - a_i + 2)
                cleaned[i] = a + (b - a) * frac
    return cleaned

def anchor_clean(vals, ax, anchor):
    """Trailing glitch anchor (mirror of the device sc_clean trailing
    fixup): a trailing run (<=16 samples) that deviates from the
    FinishMotion position by >1 tolerance while the run before it
    agrees with FinishMotion within tolerance is a glitch (e.g.
    trailing V=1671 runs after the axis settled); replace it with the
    previous run's value. The discriminator is the fin anchor, not
    the deviation size: V=1671 sits only ~200-300 counts from
    positions near 1900. Genuine post-fin creep observed so far is
    <=76 counts (<1 tolerance), so it never trips this rule. Returns
    a new list."""
    if anchor is None or len(vals) < 2:
        return list(vals)
    vals = list(vals)
    runs = []
    for i, p in enumerate(vals):
        if runs and runs[-1][0] == p:
            runs[-1][2] = i
        else:
            runs.append([p, i, i])
    if len(runs) >= 2:
        c, a_i, b_i = runs[-1]
        if (b_i - a_i + 1 <= 16 and abs(c - anchor) > TOL[ax]
                and abs(runs[-2][0] - anchor) <= TOL[ax]):
            for i in range(a_i, b_i + 1):
                vals[i] = runs[-2][0]
    return vals

def seg_start(rows, i0, i1, ax):
    """Segment start position shared with the device: median of the
    first 3 cleaned samples. Robust to a glitch on the very first BM
    row (e.g. V=1671), and identical on both sides because the device
    history's first sample is the same BM row."""
    vals = despiked(rows, i0, i1, ax)[:3]
    vals = sorted(vals)
    return vals[len(vals) // 2]

def _settle_vals(rows, i0, i1, ax, anchor):
    # Trailing glitch anchor: see anchor_clean (shared with the
    # device); the device emits before post-emit idle glitches enter
    # its history, so without this the host final is polluted and
    # settle comes back null.
    return anchor_clean(despiked(rows, i0, i1, ax), ax, anchor)

def settle_first_dwell(rows, i0, i1, ax, anchor=None):
    # OLD definition (pre-2026-12-11 22:44 HKT): first entry into
    # final +-2 counts sustained >= 500 ms. Kept for the dual-calibre
    # historical report and the on-device SCORE cross-check (device
    # SCORE still emits first-dwell). X-type legs (slow pass-through
    # of the final band en route to an intermediate anchor) are
    # captured ~10 s early by this definition; see spec Sec.19.1/20.
    vals = _settle_vals(rows, i0, i1, ax, anchor)
    final_pos = vals[-1]
    run_start = None
    for k in range(len(vals)):
        if abs(vals[k] - final_pos) <= 2:
            if run_start is None:
                run_start = k
            if rows[i0+k]["tick"] - rows[i0+run_start]["tick"] >= 500:
                return i0 + run_start, vals[run_start]
        else:
            run_start = None
    return None, None

def settle(rows, i0, i1, ax, anchor=None):
    # Frozen definition since 2026-12-11 22:44 HKT (user-approved
    # oracle change, spec Sec.20, Refs #4): LAST entry into the
    # segment-final +-2 counts band, sustained >= 500 ms --
    # equivalently the first entry after the last exit from the
    # band. A slow pass-through of the band (X-type) no longer
    # counts as settled. If the final in-band run is < 500 ms at
    # window end the axis is unsettled (None), even if an earlier
    # dwell was sustained.
    vals = _settle_vals(rows, i0, i1, ax, anchor)
    final_pos = vals[-1]
    last_out = -1
    for k in range(len(vals)):
        if abs(vals[k] - final_pos) > 2:
            last_out = k
    run_start = last_out + 1
    if run_start >= len(vals):
        return None, None
    if rows[i1]["tick"] - rows[i0+run_start]["tick"] >= 500:
        return i0 + run_start, vals[run_start]
    return None, None

def v_seg_smoothness(rows, i0, i1, eff_v, anchor=None):
    """V smoothness on the SetTarget window (same bounds as SCORE).
    anchor is the FinishMotion V position; a trailing glitch run in
    the window (e.g. V=1671 after settle) is replaced via anchor_clean
    so it cannot fake a pause, mirroring the device sc_clean."""
    seg = rows[i0:i1+1]
    if len(seg) < 4:
        return {"vel_cv": None, "jerk_rms": None, "pause_count": 0,
                "pause_total_ms": 0, "pause_intervals_ms": [],
                "cruise_samples": 0}
    times = [r["tick"] for r in seg]
    pos = anchor_clean(despiked(rows, i0, i1, 0), 0, anchor)
    start_pos = seg_start(rows, i0, i1, 0)
    distance = abs(eff_v - start_pos)
    sign = 1.0 if eff_v >= start_pos else -1.0
    traveled = distance >= 5 * TOL[0]
    vel = []
    j = 0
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
    cruise = []
    if traveled and distance > 0:
        for (t, v, i) in vel:
            progress = (pos[i] - start_pos) * sign / distance
            if 0.2 <= progress <= 0.8 and abs(pos[i] - eff_v) > TOL[0]:
                cruise.append((t, v, i))
    cvs = [v for (_, v, _) in cruise]
    med = None
    if cvs:
        srt = sorted(cvs)
        med = srt[len(srt)//2] if len(srt) % 2 else (srt[len(srt)//2-1] + srt[len(srt)//2]) / 2
    vel_cv = jerk_rms = None
    if cvs and med and med > 0:
        mean = sum(cvs) / len(cvs)
        if mean > 0:
            var = sum((v - mean) ** 2 for v in cvs) / len(cvs)
            vel_cv = round((var ** 0.5) / mean, 3)
        cset = {i for (_, _, i) in cruise}
        jerks = []
        for k in range(1, len(vel)):
            if vel[k][2] in cset and vel[k-1][2] in cset:
                dt = (vel[k][0] - vel[k-1][0]) / 1000.0
                if dt > 0:
                    jerks.append((vel[k][1] - vel[k-1][1]) / dt)
        if jerks:
            jerk_rms = round((sum(x*x for x in jerks) / len(jerks)) ** 0.5, 1)
    pauses = []
    if med and med > 0:
        thr = 0.1 * med
        dts = [vel[k][0] - vel[k-1][0] for k in range(1, len(vel))]
        dt_med = sorted(dts)[len(dts)//2] if dts else 100
        started, rf, rl = False, None, None
        for (t, v, i) in vel:
            if v >= thr:
                started = True
            low = started and abs(pos[i] - eff_v) > TOL[0] and v < thr
            if low:
                if rf is None:
                    rf = t
                rl = t
            elif rf is not None:
                if (rl - rf) + dt_med >= 300:
                    pauses.append((rf - times[0], rl + dt_med - times[0]))
                rf = rl = None
        if rf is not None and (rl - rf) + dt_med >= 300:
            pauses.append((rf - times[0], rl + dt_med - times[0]))
    return {"vel_cv": vel_cv, "jerk_rms": jerk_rms, "pause_count": len(pauses),
            "pause_total_ms": int(sum(b - a for a, b in pauses)),
            "pause_intervals_ms": [[int(a), int(b)] for a, b in pauses],
            "cruise_samples": len(cvs),
            "cruise_median_vel": round(med, 1) if med else None}

def _median(vals):
    if not vals:
        return None
    srt = sorted(vals)
    n = len(srt)
    return srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2


def _pct_index(vals, p):
    # Index percentile, same calibre as the stutter diagnosis and
    # item1-3 analysis scripts: sorted[min(n-1, int(p*n))].
    if not vals:
        return None
    srt = sorted(vals)
    return srt[min(len(srt) - 1, int(p * len(srt)))]


STUTTER_PHASES = [("start", 0.0, 0.25), ("cruise", 0.25, 0.75),
                  ("terminal", 0.75, 1.01)]


def axis_stutter_metrics(rows, i0, i1, ax, eff, anchor=None):
    """Per-axis stutter metrics (spec Sec.31, record-only, NO gate).

    Diagnosis calibre (2026-12-14-axis-stutter-diagnosis.md): phases
    by the axis's own travel progress (start [0,.25), cruise
    [.25,.75), terminal [.75,1.01)), duty!=0 ticks only, travel
    <150 counts -> all None, phase n<8 -> percentages None.
    zero_inc_pct: ticks whose along-travel position increment is
    exactly 0. ripple300_pct: (p95-p5)/median of 300 ms difference
    velocities (index percentile). duty_low_pct: ticks with
    |duty| < 50% of median |duty| (duty=0 ticks are excluded by
    the duty!=0 filter, so only non-zero collapses count).
    Recorded for trend/threshold discussion only; a hard gate
    needs separate user approval (frozen oracle unchanged)."""
    empty = {"n_ticks": 0, "zero_inc_pct": None, "ripple300_pct": None,
             "duty_low_pct": None, "n_vel300": 0, "vel300_med": None,
             "duty_med": None}
    out = {name: dict(empty) for name, _, _ in STUTTER_PHASES}
    seg = rows[i0:i1 + 1]
    if len(seg) < 2:
        return out
    pos = anchor_clean(despiked(rows, i0, i1, ax), ax, anchor)
    start = seg_start(rows, i0, i1, ax)
    dist = eff - start
    if abs(dist) < 150:
        return out
    sgn = 1.0 if dist > 0 else -1.0
    prog = [(p - start) * sgn / abs(dist) for p in pos]
    tick = [r["tick"] for r in seg]
    duty = [r["out"][ax] for r in seg]
    for name, lo, hi in STUTTER_PHASES:
        idx = [i for i in range(1, len(seg))
               if lo <= prog[i] < hi and duty[i] != 0]
        rec = out[name]
        rec["n_ticks"] = len(idx)
        if len(idx) < 8:
            continue
        inc = [(pos[i] - pos[i - 1]) * sgn for i in idx]
        rec["zero_inc_pct"] = round(
            100.0 * sum(1 for a in inc if a == 0) / len(inc), 2)
        aduty = [abs(duty[i]) for i in idx]
        dmed = _median(aduty)
        rec["duty_med"] = round(dmed, 2) if dmed is not None else None
        if dmed:
            rec["duty_low_pct"] = round(
                100.0 * sum(1 for a in aduty if a < 0.5 * dmed)
                / len(aduty), 2)
        v3 = []
        for i in idx:
            j = i
            while j < len(seg) and tick[j] - tick[i] < 300:
                j += 1
            if j < len(seg) and prog[j] < hi + 0.25:
                dt = (tick[j] - tick[i]) / 1000.0
                if dt > 0:
                    v3.append((pos[j] - pos[i]) * sgn / dt)
        rec["n_vel300"] = len(v3)
        vmed = _median(v3)
        rec["vel300_med"] = round(vmed, 2) if vmed is not None else None
        if len(v3) >= 8 and vmed and vmed > 0:
            rec["ripple300_pct"] = round(
                100.0 * (_pct_index(v3, 0.95) - _pct_index(v3, 0.05))
                / vmed, 2)
    return out


def smoothness(path):
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "analyze_bm.py")
    try:
        out = subprocess.run([sys.executable, tool, path, "--json"],
                             capture_output=True, text=True, timeout=120)
        return json.loads(out.stdout).get("smoothness", {})
    except Exception as e:
        return {"error": str(e)}

def main():
    path, name = sys.argv[1], sys.argv[2]
    wps = json.loads(sys.argv[3])
    as_json = "--json" in sys.argv
    rows, events, scores, bad, build = load(path)
    out = {"run": name, "scorer_version": SCORER_VERSION,
           "bm_rows": len(rows), "bad_json_lines": bad,
           "build_line": build, "score_lines": len(scores),
           "v_start_delay_gate_ms": V_START_DELAY_GATE_MS}
    mono = all(rows[i]["tick"] >= rows[i-1]["tick"] for i in range(1, len(rows)))
    out["tick_monotonic"] = mono

    segs = []
    for e in events:
        m = SET_RE.search(e["text"])
        if m:
            tgt = [int(m.group(1)), int(m.group(2)), int(m.group(3))]
            segs.append({"set_up": e["up"], "set_line": e.get("line"),
                         "cmd": tgt, "eff": clamp(tgt)})
    fins = []
    for e in events:
        m = FIN_RE.search(e["text"])
        if m:
            fins.append({"up": e["up"], "line": e.get("line"),
                         "pos": [float(m.group(1)), float(m.group(2)), float(m.group(3))]})
    # Segment windows are resolved in FILE ORDER (line number), not by
    # uptime comparison. The device history is tick-ordered: its first
    # sample is the first BM row printed after the set-target line, and
    # its last sample is the last BM row before the next set-target
    # line. Uptime ties break this: in capture-derived reconstructed
    # files several BM rows share one mapped uptime (mono plateau), so
    # `up >= start_up` starts the window at the plateau's first row
    # (Chi seg 4 v_delay 650 vs board 300) and `up < end_up` drops the
    # reach row tied at the next set-target's uptime (panel seg 3,
    # Chi seg 3/6 err). File order is exact in both native TF logs
    # (FIFO logger) and reconstructed captures (capture order).
    # Home segment (user decision 2026-12-07): the repeat return
    # segment is out of test scope. It is the first set-target after
    # each "repeat run start" event. It is still reported in the
    # segment table, but never scored or cross-checked. Without a
    # repeat-run marker (e.g. seg: logs) nothing is excluded.
    run_starts = [(e["up"], e.get("line")) for e in events
                  if e["up"] is not None and "repeat run start" in e["text"]]
    home_idx = set()
    for rs_up, rs_line in run_starts:
        for si, s in enumerate(segs):
            if rs_line is not None and s.get("set_line") is not None:
                after = s["set_line"] > rs_line
            else:
                after = s["set_up"] is not None and s["set_up"] >= rs_up
            if after and si not in home_idx:
                home_idx.add(si)
                break
    for si, s in enumerate(segs):
        start_up = s["set_up"]
        end_up = segs[si+1]["set_up"] if si + 1 < len(segs) else None
        if s.get("set_line") is not None:
            next_line = segs[si+1].get("set_line") if si + 1 < len(segs) else None
            idx = [i for i, r in enumerate(rows)
                   if r.get("line") is not None and r["line"] > s["set_line"]
                   and (next_line is None or r["line"] < next_line)]
        else:
            idx = [i for i, r in enumerate(rows) if r["up"] is not None and r["up"] >= start_up and (end_up is None or r["up"] < end_up)]
        s["i0"] = idx[0] if idx else None
        s["i1"] = idx[-1] if idx else None
        if s.get("set_line") is not None:
            next_line = segs[si+1].get("set_line") if si + 1 < len(segs) else None
            s["fin"] = next((f for f in fins
                             if f.get("line") is not None and f["line"] > s["set_line"]
                             and (next_line is None or f["line"] < next_line)), None)
        else:
            s["fin"] = next((f for f in fins if f["up"] >= start_up and (end_up is None or f["up"] < end_up)), None)

    for f in fins:
        # FinishMotion glitch check against the despiked BM series: the
        # old raw before/after bracket failed when the glitch itself
        # spanned several consecutive BM rows (e.g. V=1671 for 3 rows
        # around FinishMotion), so fin_err carried the glitch value
        # (-12287) with fin_glitch_axes empty. A fin value that differs
        # from the cleaned neighbours by >50 counts while the cleaned
        # neighbours agree is a glitch; replace it with the cleaned
        # value at the last BM row at/before the fin event.
        f["glitch_axes"] = []
        k = None
        for i, r in enumerate(rows):
            if r["up"] is not None and r["up"] <= f["up"]:
                k = i
            elif r["up"] is not None and r["up"] > f["up"]:
                break
        if k is None:
            continue
        seg = next((s for s in segs if s["i0"] is not None
                    and s["i0"] <= k <= s["i1"]), None)
        if seg is None:
            continue
        for a in range(3):
            # ck is the median RAW value in +-10 BM rows around the fin
            # row: the fin can fire inside a glitch burst (round 4 run
            # 3 seg 0: the segment opened on a V=1671 burst, and the
            # burst even pulled the despiked interior cleaning so the
            # cleaned rows at the fin read 1671), so neither the
            # single-row cleaned value nor the longest-run value near
            # the fin is trustworthy there. A burst lasts <=9 rows, so
            # it cannot dominate a 21-row median; the median is the
            # stopped position the axis actually sits at.
            lo, hi = max(seg["i0"], k - 10), min(seg["i1"], k + 10)
            near = sorted(rows[i]["pos"][a] for i in range(lo, hi + 1))
            ck = near[len(near) // 2]
            if abs(f["pos"][a] - ck) > 50:
                f["glitch_axes"].append(a)
                f["pos"][a] = ck

    gaps = []
    rep_fin_up = next((e["up"] for e in events if "repeat finish" in e["text"]), None)
    for s in segs:
        if s["i0"] is None:
            continue
        fin_up = s["fin"]["up"] if s["fin"] else None
        started = False
        for i in range(s["i0"] + 1, s["i1"] + 1):
            if fin_up is not None and rows[i]["up"] > fin_up:
                break
            if rep_fin_up is not None and rows[i]["up"] > rep_fin_up:
                break
            if any(o != 0 for o in rows[i-1]["out"]):
                started = True
            if not started:
                continue
            d = rows[i]["tick"] - rows[i-1]["tick"]
            if d > 200:
                gaps.append({"tick": rows[i]["tick"], "gap_ms": d})
    out["motion_gaps_gt200"] = gaps
    # BUILD may precede an extracted window; firmware attribution then
    # rests on the flash record (AGENTS.md section 5). Validity here is
    # log integrity: monotonic ticks, no motion gaps, rows present.
    out["valid"] = bool(mono and not gaps and rows)

    sm = smoothness(path)
    v_sm = sm.get("1", {}) if isinstance(sm, dict) else {}
    v_overall = v_sm.get("overall", {}) if isinstance(v_sm, dict) else {}
    v_per_seg = v_sm.get("per_segment", []) if isinstance(v_sm, dict) else []
    out["v_smoothness"] = {
        "cv_normalized": v_overall.get("vel_cv_normalized"),
        "jerk_rms": v_overall.get("jerk_rms"),
        "pause_count": v_overall.get("pause_count"),
        "pause_total_ms": v_overall.get("pause_total_ms"),
        "pause_longest_ms": v_overall.get("pause_longest_ms"),
        "glitches_removed": v_overall.get("glitches_removed"),
    }

    # PHASE plan lines (parsed before segment scoring: the oracle
    # revision segment reconstruction needs t_raw/speed per leg).
    phase_events = []
    for e in events:
        m = PHASE_RE.search(e["text"])
        if m:
            g = m.groups()
            phase_events.append({
                "line": e.get("line"), "n": int(float(g[0])),
                "t_raw_ms": float(g[1]), "extend_ms": float(g[2]),
                "t_phase_ms": float(g[3]),
                "leadV_ms": float(g[4]) if g[4] is not None else None,
                "leadH_ms": float(g[5]), "leadT_ms": float(g[6]),
                "vV": float(g[7]), "vH": float(g[8]),
                "vT": float(g[9]), "speed": float(g[10]),
                "segplan": float(g[11]) if g[11] is not None else None,
                "seg_total_ms": float(g[12]) if g[12] is not None else None})

    seg_reports = []
    for si, s in enumerate(segs):
        if s["i0"] is None:
            seg_reports.append({"seg": si, "cmd": s["cmd"], "eff": s["eff"],
                                "home": si in home_idx, "error": "no BM rows",
                                "gate_evidence": {"validity": "INCONCLUSIVE"},
                                "verdict": "INCONCLUSIVE"})
            continue
        i0, i1 = s["i0"], s["i1"]
        # Segment start: median of the first 3 cleaned samples (see
        # seg_start); the device uses the identical estimator on the
        # identical first history sample, so progress windows agree.
        start_pos = [seg_start(rows, i0, i1, a) for a in range(3)]
        planned = [abs(s["eff"][a] - start_pos[a]) for a in range(3)]
        traveled = [planned[a] >= 5 * TOL[a] for a in range(3)]
        rep = {"seg": si, "cmd": s["cmd"], "eff": s["eff"], "i0": i0, "i1": i1,
               "start_tick": rows[i0]["tick"], "planned": planned,
               "traveled": traveled, "home": si in home_idx,
               "fin_pos": s["fin"]["pos"] if s["fin"] else None}
        settles = []
        for a in range(3):
            anchor = s["fin"]["pos"][a] if s["fin"] else None
            si_idx, spos = settle(rows, i0, i1, a, anchor=anchor)
            if si_idx is None:
                settles.append({"axis": a, "settle_tick": None, "settle_pos": None,
                                "err_eff": None, "err_cmd": None})
            else:
                settles.append({"axis": a, "settle_tick": rows[si_idx]["tick"], "settle_pos": spos,
                                "err_eff": spos - s["eff"][a], "err_cmd": spos - s["cmd"][a]})
        rep["settles"] = settles
        ts = [st["settle_tick"] for a, st in enumerate(settles) if traveled[a] and st["settle_tick"] is not None]
        rep["settle_spread_traveled_ms"] = (max(ts) - min(ts)) if len(ts) >= 2 else None
        ta = [st["settle_tick"] for st in settles if st["settle_tick"] is not None]
        rep["settle_spread_all_ms"] = (max(ta) - min(ta)) if len(ta) == 3 else None
        # Dual calibre (spec Sec.20): old first-dwell settles/spread
        # alongside the frozen last-entry values above. Historical
        # reports keep their old conclusions; new reports cite both.
        settles_fd = []
        for a in range(3):
            anchor = s["fin"]["pos"][a] if s["fin"] else None
            si_idx, spos = settle_first_dwell(rows, i0, i1, a, anchor=anchor)
            settles_fd.append({"axis": a,
                               "settle_tick": rows[si_idx]["tick"] if si_idx is not None else None,
                               "settle_pos": spos,
                               "err_eff": (spos - s["eff"][a]) if spos is not None else None})
        rep["settles_first_dwell"] = settles_fd
        ts_fd = [st["settle_tick"] for a, st in enumerate(settles_fd) if traveled[a] and st["settle_tick"] is not None]
        rep["settle_spread_traveled_first_dwell_ms"] = (max(ts_fd) - min(ts_fd)) if len(ts_fd) >= 2 else None
        ta_fd = [st["settle_tick"] for st in settles_fd if st["settle_tick"] is not None]
        rep["settle_spread_all_first_dwell_ms"] = (max(ta_fd) - min(ta_fd)) if len(ta_fd) == 3 else None
        if s["fin"]:
            rep["fin_glitch_axes"] = s["fin"].get("glitch_axes", [])
            rep["fin_err_eff"] = [s["fin"]["pos"][a] - s["eff"][a] for a in range(3)]
            rep["coast_after_fin"] = [(settles[a]["settle_pos"] - s["fin"]["pos"][a]) if settles[a]["settle_pos"] is not None else None for a in range(3)]
        if planned[0] >= TOL[0]:
            # Position-change delay (frozen measurand, AGENTS.md section 3):
            # despiked V first moves >=3 counts from the segment start.
            # NOT output delay (first non-zero OUT); the two differ by
            # ~400-500 ms on the calibration firmware (see
            # V_START_DELAY_GATE_MS comment above).
            vdelay = None
            v_clean = despiked(rows, i0, i1, 0)
            for i in range(i0, i1 + 1):
                if abs(v_clean[i - i0] - start_pos[0]) >= 3:
                    vdelay = rows[i]["tick"] - rows[i0]["tick"]
                    break
            rep["v_start_delay_ms"] = vdelay
            rep["v_start_delay_pass"] = v_start_delay_pass(vdelay)
        if s["fin"]:
            nz = 0; rev = [0, 0, 0]
            direction = [1 if s["eff"][a] >= start_pos[a] else -1 for a in range(3)]
            for i in range(i0, i1 + 1):
                if rows[i]["up"] <= s["fin"]["up"]:
                    continue
                if any(o != 0 for o in rows[i]["out"]):
                    nz += 1
                for a in range(3):
                    if (rows[i]["pos"][a] - s["fin"]["pos"][a]) * direction[a] < -2:
                        rev[a] = 1
            rep["post_fin_nonzero_out_rows"] = nz
            rep["post_fin_reverse_axes"] = rev
        rep["closest_err"] = []
        for a in range(3):
            vals = [rows[i]["pos"][a] - s["eff"][a] for i in range(i0, i1 + 1)]
            rep["closest_err"].append(min(vals, key=abs))
        rep["v_seg_smoothness"] = v_seg_smoothness(
            rows, i0, i1, s["eff"][0],
            anchor=s["fin"]["pos"][0] if s["fin"] else None)
        # Stutter metrics (spec Sec.31): record-only per-axis
        # zero-inc/ripple300/duty-low percentages; no gate, does
        # not enter the frozen-oracle verdict.
        rep["stutter"] = {
            ax_name: axis_stutter_metrics(
                rows, i0, i1, a, s["eff"][a],
                anchor=s["fin"]["pos"][a] if s["fin"] else None)
            for a, ax_name in enumerate("VHT")}
        # Oracle revision (spec Sec.44) + old-calibre verdict, dual
        # reporting. Revised measurands need the PHASE line for this
        # leg (last PHASE before the set-target line); without it
        # oracle_rev is None (INCONCLUSIVE), old fields unchanged.
        sm = rep["v_seg_smoothness"]
        err = [st["err_eff"] for st in settles]
        landing = all(e is not None and abs(e) <= TOL[a]
                      for a, e in enumerate(err))
        reverse_ok = (rep.get("post_fin_nonzero_out_rows", 0) == 0
                      and rep.get("post_fin_reverse_axes", [0, 0, 0]) == [0, 0, 0])
        cv_ok = sm["vel_cv"] is not None and sm["vel_cv"] <= 0.15
        jerk_ok = sm["jerk_rms"] is not None and sm["jerk_rms"] <= 950
        spread_old = (rep["settle_spread_traveled_ms"]
                      if all(st["settle_tick"] is not None for st in settles)
                      else None)
        old_gates = {
            "delay": rep.get("v_start_delay_ms") is not None
                     and rep["v_start_delay_ms"] <= V_START_DELAY_GATE_MS,
            "pause": sm["pause_count"] == 0, "cv": cv_ok,
            "jerk": jerk_ok, "reverse": reverse_ok,
            "landing": landing,
            "spread": spread_old is not None and spread_old <= 500}
        rep["oracle_old"] = {"gates": old_gates,
                             "spread_ms": spread_old,
                             "pass": all(old_gates.values())}
        plan_ev = None
        for pe in phase_events:
            if (pe["line"] is not None and s.get("set_line") is not None
                    and pe["line"] < s["set_line"]):
                plan_ev = pe
        plan = (seg_plan(wps, s["eff"], plan_ev["t_raw_ms"],
                         plan_ev["speed"]) if plan_ev else None)
        if plan is None or rep["home"]:
            rep["oracle_rev"] = None
        else:
            tick0 = rows[i0]["tick"]
            ticks = [rows[i]["tick"] - tick0 for i in range(i0, i1 + 1)]
            cols = [anchor_clean(despiked(rows, i0, i1, a), a,
                                 s["fin"]["pos"][a] if s["fin"] else None)
                    for a in range(3)]

            def _pos_at(t):
                k = 0
                for j, tt in enumerate(ticks):
                    if tt <= t:
                        k = j
                    else:
                        break
                return [cols[a][k] for a in range(3)]

            bounds = plan["bounds_ms"]
            anch = {1: [], 2: []}
            for k, a in enumerate(plan["anchors"][:-1]):
                pos = _pos_at(bounds[k + 1])
                for ax in (1, 2):
                    anch[ax].append(abs(pos[ax] - a[ax]))
            hold = {1: [], 2: []}
            for k, a in enumerate(plan["anchors"]):
                d = plan["deltas"][k]
                for ax in (1, 2):
                    if abs(d[ax]) <= TOL[ax] and abs(d[0]) > 500:
                        vals = [abs(cols[ax][j] - a[ax])
                                for j in range(len(ticks))
                                if bounds[k] + 500 <= ticks[j] <= bounds[k + 1]]
                        if vals:
                            hold[ax].append(_median(vals))
            delay_rev = None
            for k, d in enumerate(plan["deltas"]):
                if abs(d[0]) > TOL[0]:
                    base = _pos_at(bounds[k])[0]
                    for j in range(len(ticks)):
                        if (ticks[j] >= bounds[k]
                                and abs(cols[0][j] - base) >= 3):
                            delay_rev = ticks[j] - bounds[k]
                            break
                    break
            pause_rev = 0
            for a_ms, b_ms in sm.get("pause_intervals_ms", []):
                # Cross-window pause (Sec.52): the portion overlapping
                # a fast planned segment counts, even if the pause
                # starts in a crawl/hold segment.
                for kk in range(len(bounds) - 1):
                    overlap = (min(b_ms, bounds[kk + 1])
                               - max(a_ms, bounds[kk]))
                    if (overlap >= 100 and plan["v_seg_speed"][kk]
                            >= PAUSE_CRAWL_SPEED_MAX):
                        pause_rev += 1
                        break
            dfin = plan["deltas"][-1]
            ftrav = [abs(dfin[a]) >= 5 * TOL[a] for a in range(3)]
            fts = [settles[a]["settle_tick"] - tick0 for a in range(3)
                   if ftrav[a] and settles[a]["settle_tick"] is not None]
            spread_final = (max(fts) - min(fts)) if len(fts) >= 2 else None
            anch_h = _median(anch[1])
            anch_t = _median(anch[2])
            hold_h = _median(hold[1])
            hold_t = _median(hold[2])
            rev_gates = {
                "delay": delay_rev is not None
                         and delay_rev <= V_DELAY_REV_GATE_MS,
                "pause": pause_rev == 0, "cv": cv_ok, "jerk": jerk_ok,
                "reverse": reverse_ok, "landing": landing,
                "spread_final": spread_final is None
                                or spread_final <= SPREAD_FINAL_GATE_MS,
                "anch_dev_h": anch_h is None or anch_h <= ANCH_DEV_H_GATE,
                "anch_dev_t": anch_t is None or anch_t <= ANCH_DEV_T_GATE,
                "hold_h": hold_h is None or hold_h <= HOLD_H_GATE,
                "hold_t": hold_t is None or hold_t <= HOLD_T_GATE}
            rep["oracle_rev"] = {
                "v_delay_first_move_seg_ms": delay_rev,
                "pause_count_rev": pause_rev,
                "spread_final_ms": spread_final,
                "spread_final_vacuous": spread_final is None,
                "final_traveled": ftrav,
                "anch_dev_h": anch_h, "anch_dev_t": anch_t,
                "hold_h": hold_h, "hold_t": hold_t,
                "seg_ms": [round(x, 1) for x in plan["seg_ms"]],
                "v_seg_speed": [round(x, 1)
                                for x in plan["v_seg_speed"]],
                "gates": rev_gates, "pass": all(rev_gates.values())}
        # Three-state evidence verdict (Sec.52), dual-reported with
        # the old pass booleans above. Proven FAILs are retained
        # even when other evidence is missing/truncated.
        seg_gaps = sum(1 for i in range(i0 + 1, i1 + 1)
                       if rows[i]["tick"] - rows[i - 1]["tick"] > 200
                       and any(o != 0 for o in rows[i - 1]["out"]))
        if rep.get("post_fin_nonzero_out_rows", 0) > 0 or \
                rep.get("post_fin_reverse_axes", [0, 0, 0]) != [0, 0, 0]:
            reverse_state = "FAIL"
        elif not s["fin"]:
            reverse_state = "INCONCLUSIVE"  # never zero-default pass
        else:
            fin_tick = max([rows[i]["tick"] for i in range(i0, i1 + 1)
                            if rows[i]["up"] is not None
                            and s["fin"]["up"] is not None
                            and rows[i]["up"] <= s["fin"]["up"]],
                           default=rows[i0]["tick"])
            post_span = rows[i1]["tick"] - fin_tick
            reverse_state = "PASS" if post_span >= 500 else "INCONCLUSIVE"
        if any(e is None for e in err):
            landing_state = "INCONCLUSIVE"
        elif any(abs(e) > TOL[a] for a, e in enumerate(err)):
            landing_state = "FAIL"
        else:
            landing_state = "PASS"
        v_traveled = planned[0] >= 5 * TOL[0]
        evidence = {
            "validity": "PASS" if (mono and seg_gaps == 0)
                        else "INCONCLUSIVE",
            "cv": smoothness_gate_state(sm["cruise_samples"],
                                        sm["vel_cv"], 0.15, v_traveled),
            "jerk": smoothness_gate_state(sm["cruise_samples"],
                                          sm["jerk_rms"], 950, v_traveled),
            "reverse": reverse_state,
            "landing": landing_state,
        }
        if rep["oracle_rev"] is not None:
            orev = rep["oracle_rev"]
            evidence["delay"] = _gate_state(
                orev["v_delay_first_move_seg_ms"], V_DELAY_REV_GATE_MS,
                vacuous=planned[0] <= TOL[0])
            if orev["pause_count_rev"] > 0:
                evidence["pause"] = "FAIL"
            elif planned[0] <= TOL[0]:
                evidence["pause"] = "VACUOUS"
            elif not s["fin"]:
                evidence["pause"] = "INCONCLUSIVE"
            else:
                evidence["pause"] = "PASS"
            ftrav = orev["final_traveled"]
            if sum(ftrav) < 2:
                evidence["spread_final"] = "VACUOUS"
            elif any(ftrav[a] and settles[a]["settle_tick"] is None
                     for a in range(3)):
                evidence["spread_final"] = "INCONCLUSIVE"
            else:
                evidence["spread_final"] = _gate_state(
                    orev["spread_final_ms"], SPREAD_FINAL_GATE_MS)
            tick_span = rows[i1]["tick"] - rows[i0]["tick"]
            bounds = plan["bounds_ms"]
            n_mid = len(plan["anchors"]) - 1
            anch_covered = all(tick_span >= bounds[k + 1]
                               for k in range(n_mid))
            for ax, key, gate in ((1, "anch_dev_h", ANCH_DEV_H_GATE),
                                  (2, "anch_dev_t", ANCH_DEV_T_GATE)):
                evidence[key] = _gate_state(
                    orev[key], gate, evidence=anch_covered,
                    vacuous=n_mid == 0)
            for ax, key, gate in ((1, "hold_h", HOLD_H_GATE),
                                  (2, "hold_t", HOLD_T_GATE)):
                hold_segs = [k for k, d in enumerate(plan["deltas"])
                             if abs(d[ax]) <= TOL[ax] and abs(d[0]) > 500]
                if not hold_segs:
                    evidence[key] = "VACUOUS"
                elif orev[key] is None or not all(
                        tick_span >= bounds[k + 1] for k in hold_segs):
                    evidence[key] = "INCONCLUSIVE"
                else:
                    evidence[key] = _gate_state(orev[key], gate)
        else:
            evidence["delay"] = _gate_state(
                rep.get("v_start_delay_ms"), V_START_DELAY_GATE_MS,
                vacuous=planned[0] <= TOL[0])
            if sm["pause_count"] > 0:
                evidence["pause"] = "FAIL"
            elif planned[0] <= TOL[0]:
                evidence["pause"] = "VACUOUS"
            elif not s["fin"]:
                evidence["pause"] = "INCONCLUSIVE"
            else:
                evidence["pause"] = "PASS"
            if sum(traveled) < 2:
                evidence["spread"] = "VACUOUS"
            elif any(traveled[a] and settles[a]["settle_tick"] is None
                     for a in range(3)):
                evidence["spread"] = "INCONCLUSIVE"
            else:
                evidence["spread"] = _gate_state(
                    rep["settle_spread_traveled_ms"], 500)
        rep["gate_evidence"] = evidence
        rep["verdict"] = three_state(evidence)
        seg_reports.append(rep)
    out["segments"] = seg_reports

    # home_result independent of the main verdict (Sec.52); a home
    # leg that never completes so up never starts leaves the run
    # INCONCLUSIVE rather than silently excluded.
    home_verdicts = [r["verdict"] for r in seg_reports if r.get("home")]
    out["home_result"] = (three_state(home_verdicts)
                          if home_verdicts else None)
    leg_verdicts = [r["verdict"] for r in seg_reports
                    if not r.get("home")]
    run_verdict = three_state(leg_verdicts) if leg_verdicts \
        else "INCONCLUSIVE"
    if run_verdict == "PASS" and not out["valid"]:
        run_verdict = "INCONCLUSIVE"
    out["run_verdict"] = run_verdict

    adv = []
    for e in events:
        m = REACH_UP_RE.search(e["text"]) or REACH_DN_RE.search(e["text"])
        if m:
            k = int(m.group(1))
            if 1 <= k <= len(wps):
                eff = clamp(wps[k-1])
                r = row_at_uptime(rows, e["up"])
                if r:
                    adv.append({"event": e["text"], "up": e["up"], "wp": k,
                                "err_eff": [r["pos"][a] - eff[a] for a in range(3)]})
    out["advance_events"] = adv

    # Batch 2b phase anchors (spec section 5): only when the capture
    # contains PHASE plan lines, so old sub-segment captures score
    # identically. For each phase segment, intermediate anchors get
    # per-axis closest-approach error and tick offset searched in
    # the whole phase window (despiked), replacing the advance-event
    # table that phase mode no longer emits.
    if phase_events:
        out["phase_plans"] = phase_events
        anchors_out = []
        for rep in seg_reports:
            if "settles" not in rep or rep.get("home"):
                continue
            seg_line = segs[rep["seg"]].get("set_line")
            plan = None
            for pe in phase_events:
                if pe["line"] is not None and seg_line is not None and pe["line"] < seg_line:
                    plan = pe
            if plan is None:
                continue
            if rep["eff"] == clamp(wps[-1]):
                mids = wps[1:-1]
            elif rep["eff"] == clamp(wps[0]):
                mids = list(reversed(wps[1:-1]))
            else:
                continue
            i0, i1 = rep["i0"], rep["i1"]
            cleaned = [despiked(rows, i0, i1, a) for a in range(3)]
            for wp in mids:
                eff = clamp(wp)
                closest = []
                for a in range(3):
                    best_k = min(range(i1 - i0 + 1),
                                 key=lambda k: abs(cleaned[a][k] - eff[a]))
                    closest.append({
                        "axis": a,
                        "err": cleaned[a][best_k] - eff[a],
                        "tick_offset_ms": rows[i0 + best_k]["tick"] - rows[i0]["tick"],
                        "pos": [rows[i0 + best_k]["pos"][x] for x in range(3)],
                    })
                anchors_out.append({"seg": rep["seg"], "wp": wp,
                                    "eff": eff, "closest": closest})
        out["phase_anchors"] = anchors_out

    # SCORE cross-check (host authoritative). Scores arrive in
    # segment order; match each to the next host segment with the
    # same effective target, walking forward. Home segments, segments
    # with no BM rows, and single-row segments (i0==i1) are excluded
    # from comparison on both sides: the device never emits for them
    # (home: init-variant open; no-op: <2 history samples), and old
    # firmware that did emit for them still aligns because matching
    # is by target, not by position. A scored host segment skipped by
    # the walk has no SCORE line; a SCORE line with no remaining
    # matching segment is reported as present/host-missing.
    #
    # Comparison windows: settle/err/spread are compared on the
    # window the device actually saw, i.e. rows up to the SCORE emit
    # (last BM row before the SCORE line in file order). The device
    # emits at segment close and its history ends there, while the
    # host oracle window runs to the next set-target / end of file;
    # post-emit idle creep (panel seg 10: H 6029 -> 6061 after
    # FinishMotion, device anchored to fin, host full-window settle
    # 6061) would otherwise mismatch forever. The authoritative
    # oracle values in the segment table keep the full window; only
    # the comparison is truncated. v_delay/v_cv/jerk/pauses are
    # motion-phase quantities and are unaffected by the truncation
    # (emit is after motion ends), so they keep the full window.
    def _scored(rep):
        return ("settles" in rep and not rep.get("home")
                and rep.get("i0") is not None and rep.get("i1") is not None
                and rep["i1"] > rep["i0"])

    def _emit_end(rep, sc):
        """Last row index of the device history at SCORE emit: the
        last BM row before the SCORE line in file order (uptime
        fallback: last row with up <= SCORE up). None if unknown."""
        if sc.get("line") is not None:
            cand = [i for i, r in enumerate(rows)
                    if r.get("line") is not None and r["line"] < sc["line"]]
            if cand:
                return cand[-1]
        if sc.get("up") is not None:
            cand = [i for i, r in enumerate(rows)
                    if r["up"] is not None and r["up"] <= sc["up"]]
            if cand:
                return cand[-1]
        return None

    def _cmp_settles(rep, sc):
        """Settle errors / spread on the emit-truncated window.
        Returns (err_eff[3], spread_traveled_ms)."""
        ti1 = rep["i1"]
        ie = _emit_end(rep, sc)
        if ie is not None and ie >= rep["i0"]:
            ti1 = min(ie, rep["i1"])
        fin_pos = rep.get("fin_pos")
        errs = [None, None, None]
        ticks = []
        for a in range(3):
            anchor = fin_pos[a] if fin_pos else None
            # Device SCORE still emits first-dwell settle (spec
            # Sec.20); the cross-check compares like with like. The
            # authoritative host oracle values are last-entry.
            si_idx, spos = settle_first_dwell(rows, rep["i0"], ti1, a, anchor=anchor)
            if si_idx is not None:
                errs[a] = spos - rep["eff"][a]
                if rep.get("traveled", [False, False, False])[a]:
                    ticks.append(rows[si_idx]["tick"])
        spread = (max(ticks) - min(ticks)) if len(ticks) >= 2 else None
        return errs, spread

    mismatches = []
    p = 0
    nseg = len(seg_reports)
    for sc in scores:
        while p < nseg and segs[p]["eff"] != sc["tgt"]:
            rep_p = seg_reports[p]
            if _scored(rep_p):
                mismatches.append({"seg": rep_p["seg"], "field": "score", "score": "missing", "host": "present"})
            p += 1
        if p >= nseg:
            mismatches.append({"seg": sc["seg"], "field": "segment", "score": "present", "host": "missing"})
            continue
        rep = seg_reports[p]
        p += 1
        if not _scored(rep):
            continue
        cmp_errs, cmp_spread = _cmp_settles(rep, sc)
        for a in range(3):
            # Settled axes: compare landing errors on the
            # emit-truncated window. Unsettled axes: SCORE err is
            # the advance error at emit; host equivalent is the last
            # BM row of the emit-truncated window.
            if sc["settled"][a]:
                host_err = cmp_errs[a]
            else:
                # Same anchor-cleaned final as the device emits (see
                # anchor_clean); the raw window final may sit inside
                # a trailing glitch run the device never saw.
                fin_a = (rep.get("fin_pos") or [None, None, None])[a]
                ti1 = rep["i1"]
                ie = _emit_end(rep, sc)
                if ie is not None and ie >= rep["i0"]:
                    ti1 = min(ie, rep["i1"])
                host_err = anchor_clean(despiked(rows, rep["i0"], ti1, a), a, fin_a)[-1] - rep["eff"][a] if "i1" in rep else None
            if host_err is not None and abs(sc["err"][a] - host_err) > 3:
                mismatches.append({"seg": rep["seg"], "field": f"err[{a}]", "score": sc["err"][a], "host": host_err})
        host_spread = cmp_spread
        if host_spread is not None and sc["spread"] >= 0 and abs(sc["spread"] - host_spread) > 200:
            mismatches.append({"seg": rep["seg"], "field": "spread", "score": sc["spread"], "host": host_spread})
        host_delay = rep.get("v_start_delay_ms")
        if host_delay is not None and sc["v_delay"] >= 0 and abs(sc["v_delay"] - host_delay) > 200:
            mismatches.append({"seg": rep["seg"], "field": "v_delay", "score": sc["v_delay"], "host": host_delay})
        vsm = rep.get("v_seg_smoothness", {})
        host_cv = vsm.get("vel_cv")
        if host_cv is not None and abs(sc["v_cv"] - host_cv) > 0.02:
            mismatches.append({"seg": rep["seg"], "field": "v_cv", "score": sc["v_cv"], "host": host_cv})
        host_jerk = vsm.get("jerk_rms")
        if host_jerk and abs(sc["v_jerk"] - host_jerk) > 0.1 * host_jerk:
            mismatches.append({"seg": rep["seg"], "field": "v_jerk", "score": sc["v_jerk"], "host": host_jerk})
        host_pauses = vsm.get("pause_count")
        if host_pauses is not None and sc["v_pauses"] != host_pauses:
            mismatches.append({"seg": rep["seg"], "field": "v_pauses", "score": sc["v_pauses"], "host": host_pauses})
    # Scored host segments the walk never reached have no SCORE line.
    while p < nseg:
        rep_p = seg_reports[p]
        if _scored(rep_p):
            mismatches.append({"seg": rep_p["seg"], "field": "score", "score": "missing", "host": "present"})
        p += 1
    out["score_mismatch"] = mismatches
    out["scores"] = scores

    if as_json:
        print(json.dumps(out, indent=1))
        return
    print(f"# panel_score {name}: valid={out['valid']} BM={out['bm_rows']} SCORE={out['score_lines']} mismatch={len(mismatches)}")
    vs = out["v_smoothness"]
    print(f"V whole: CV={vs['cv_normalized']} jerk={vs['jerk_rms']} pauses={vs['pause_count']} ({vs['pause_total_ms']}ms, longest {vs['pause_longest_ms']}ms)")
    print(f"V start-delay gate: <={V_START_DELAY_GATE_MS} ms/leg (position-change delay)")
    print("| seg | eff target | settle err V/H/T | spread | v_delay |")
    print("|---|---|---|---|---|")
    for rep in seg_reports:
        tag = " home(excluded)" if rep.get("home") else ""
        if "settles" not in rep:
            print(f"| {rep['seg']} | {rep['cmd']} | no BM rows{tag} | | |")
            continue
        errs = "/".join(str(int(st["err_eff"])) if st["err_eff"] is not None else "?" for st in rep["settles"])
        print(f"| {rep['seg']} | {rep['eff']} | {errs} | {rep['settle_spread_traveled_ms']} | {rep.get('v_start_delay_ms')} |{tag}")
    print(f"scorer_version={out['scorer_version']} "
          f"run_verdict={out['run_verdict']} "
          f"home_result={out['home_result']}")
    print("verdicts: " + " ".join(
        f"seg{r['seg']}={r.get('verdict')}"
        f"{'(home)' if r.get('home') else ''}" for r in seg_reports))
    if mismatches:
        print("SCORE mismatches:", json.dumps(mismatches))
    # Appended stutter table (spec Sec.31): cruise zero-inc % /
    # ripple300 % / duty-low % per axis, record-only, no gate.
    # Existing lines above are unchanged (backward compatible).
    def _fmt(v):
        return "-" if v is None else f"{v:.1f}"
    print("stutter cruise zero%/ripple300%/duty-low% per axis "
          "(record-only, no gate; travel<150 counts or n<8 -> -)")
    print("| seg | V | H | T |")
    print("|---|---|---|---|")
    for rep in seg_reports:
        tag = " home(excluded)" if rep.get("home") else ""
        if "stutter" not in rep:
            print(f"| {rep['seg']} | - | - | - |{tag}")
            continue
        cells = []
        for ax_name in "VHT":
            c = rep["stutter"][ax_name]["cruise"]
            cells.append("/".join(_fmt(c[k]) for k in
                                  ("zero_inc_pct", "ripple300_pct",
                                   "duty_low_pct")))
        print(f"| {rep['seg']} | {' | '.join(cells)} |{tag}")

if __name__ == "__main__":
    main()
