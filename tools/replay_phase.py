#!/usr/bin/env python3
"""Batch 2b phase-planning RED replay (spec 2026-12-09, section 6.1).

Offline analytic + Monte Carlo only. No board, no firmware change.
Baseline firmware 64611a5a (a4), panel CV 0.233/0.249 vs frozen
gate <=0.15. This tool must first reproduce the structural CV floor
of the current per-sub-segment planning (RED), then show the
phase-level constant-V expectation (analytic CV=0 plus measured-
noise Monte Carlo). It also outputs anchor arrival times, terminal
lead sensitivity, reversal / T-low-speed behaviour, 1671 burst
injection at cruise / reversal / blind-zone positions, and the
D4 short-phase degeneration table.

Two CV poolings are reported, deliberately not conflated:
  (a) sub-segment cruise pooling: each traveled sub-segment
      contributes cruise samples (its own progress 0.2-0.8, the
      panel_score segment口径) at its planned V cruise speed,
      duration-weighted. This is spec 6.1 item 1's "各子段 V 巡航
      速度分布与 pooling CV".
  (b) frozen-oracle window pooling (analyze_bm口径): samples in
      phase progress 0.2-0.8 only. Slow sub-segments that fall
      outside the window (Chi wp2/wp3) are invisible to (b); the
      tool prints both so the difference is auditable.

Planning formulas mirror Core/Src/Actuator_Control.c b1_plan:
  T = max(|dV|/Vcap, |dH|/Hcap, |dT|/80, 0.8 s), vV = |dV|/T
  Vcap up 780/1400/2700, down 1100/1600/2900 (30/50/100%)
  Hcap 550/900/1700, T cap 80 counts/s, NOT scaled by speed%.
Phase formulas mirror spec 1.2/2.1. Anchors clamped V<=14733,
H<=6023, T<=369 (T>=75).
"""
import math
import random
import statistics
import sys

CLAMP = [(0, 14733), (0, 6023), (75, 369)]
TOL = [100, 30, 20]

# name -> (up-phase waypoints incl. start, down-phase waypoints)
# Panel/Chi/Siu/Moon from acceptance TDD plan; Small-step up is
# wp1..wp3, down is wp3->wp1 (spec 1.3/7 numbers: up dv2500
# Hpath2500 Tpath140; down dv2500 Hpath500).
TRAJ = {
    "panel": ([(1878, 6086, 154), (2042, 0, 224), (3391, 0, 375),
               (8022, 0, 375), (13958, 5403, 261)],
              [(13958, 5403, 261), (8022, 0, 375), (3391, 0, 375),
               (2042, 0, 224), (1878, 6086, 154)]),
    "Chi": ([(89, 4594, 128), (88, 26, 128), (863, 23, 336),
             (4010, 23, 336)],
            [(4010, 23, 336), (863, 23, 336), (88, 26, 128),
             (89, 4594, 128)]),
    "Small-step": ([(500, 1000, 200), (1500, 2000, 260),
                    (3000, 500, 180)],
                   [(3000, 500, 180), (500, 1000, 200)]),
    "Siu": ([(94, 6098, 185), (94, 2527, 185), (3139, 2526, 305),
             (7882, 2524, 305)],
            [(7882, 2524, 305), (3139, 2526, 305), (94, 2527, 185),
             (94, 6098, 185)]),
    "Moon": ([(90, 6103, 109), (90, 1822, 109), (4758, 1821, 300),
              (6314, 1820, 300)],
             [(6314, 1820, 300), (4758, 1821, 300), (90, 1822, 109),
              (90, 6103, 109)]),
}


def clamp_wp(wps):
    return [tuple(min(max(w[i], CLAMP[i][0]), CLAMP[i][1])
                  for i in range(3)) for w in wps]


def v_cap(pct, up):
    if pct <= 30:
        return 780.0 if up else 1100.0
    if pct >= 100:
        return 2700.0 if up else 2900.0
    return 1400.0 if up else 1600.0


def h_cap(pct):
    return 550.0 if pct <= 30 else (1700.0 if pct >= 100 else 900.0)


T_CAP = 80.0  # calibrated safe max, never scaled by speed%


def cv_of(samples):
    """samples: list of (value, weight_seconds). Population CV."""
    tw = sum(w for _, w in samples)
    if tw <= 0:
        return None
    mean = sum(v * w for v, w in samples) / tw
    if mean <= 0:
        return None
    var = sum(w * (v - mean) ** 2 for v, w in samples) / tw
    return math.sqrt(var) / mean


def subsegments(wps, pct):
    """Current planning per sub-segment. Returns list of dicts."""
    wps = clamp_wp(wps)
    out = []
    for a, b in zip(wps, wps[1:]):
        d = [b[i] - a[i] for i in range(3)]
        up = d[0] >= 0
        tv = abs(d[0]) / v_cap(pct, up)
        th = abs(d[1]) / h_cap(pct)
        tt = abs(d[2]) / T_CAP
        t = max(tv, th, tt, 0.8)
        setter = "V" if t == tv else ("H" if t == th else
                                       ("T" if t == tt else "800ms"))
        out.append({"from": a, "to": b, "d": d, "T": t,
                    "setter": setter, "vV": abs(d[0]) / t})
    return out


def current_pooling_cv(wps, pct):
    """(a) sub-segment cruise pooling, duration-weighted.

    Only traveled V sub-segments (|dV| >= 5*tol, analyze_bm rule)
    contribute; cruise weight = 0.6*T (progress 0.2-0.8)."""
    samples = [(s["vV"], 0.6 * s["T"]) for s in subsegments(wps, pct)
               if abs(s["d"][0]) >= 5 * TOL[0]]
    return cv_of(samples)


def current_window_cv(wps, pct):
    """(b) frozen-oracle phase-window pooling, analytic.

    V position is piecewise linear at each sub-segment cruise
    speed; samples every 100 ms with phase progress in [0.2, 0.8]
    and |err vs sub-segment target| > tol, velocity = analytic
    sub-segment speed (300 ms window of a piecewise-linear path
    equals the segment speed away from boundaries; boundary
    smoothing ignored, stated in report)."""
    wps = clamp_wp(wps)
    start, final = wps[0][0], wps[-1][0]
    dv = abs(final - start)
    if dv < 5 * TOL[0]:
        return None, 0
    sign = 1.0 if final >= start else -1.0
    samples = []
    t = 0.0
    for s in subsegments(wps, pct):
        # sample the sub-segment at 100 ms, V linear start->target
        n = int(s["T"] / 0.1)
        for k in range(n):
            frac = (k + 0.5) / max(n, 1)
            pos = s["from"][0] + frac * s["d"][0]
            prog = (pos - start) * sign / dv
            if 0.2 <= prog <= 0.8 and abs(s["to"][0] - pos) > TOL[0]:
                samples.append((s["vV"], 0.1))
        t += s["T"]
    return cv_of(samples), len(samples)


# ---- phase planning (spec 1.2 / 2.1) ----

TMIN_MS = 2000.0     # D4 proposal, see d4_table()
DV_MIN = 1000.0      # D4 proposal
VV_MIN = 250.0       # D4 proposal


def phase_plan(wps, pct):
    wps = clamp_wp(wps)
    start, final = wps[0], wps[-1]
    dv = abs(final[0] - start[0])
    hpath = sum(abs(b[1] - a[1]) for a, b in zip(wps, wps[1:]))
    tpath = sum(abs(b[2] - a[2]) for a, b in zip(wps, wps[1:]))
    up = final[0] >= start[0]
    t_raw = max(dv / v_cap(pct, up), hpath / h_cap(pct),
                tpath / T_CAP)
    setter = ("V" if t_raw == dv / v_cap(pct, up) else
              ("H" if t_raw == hpath / h_cap(pct) else "T"))
    t_phase = max(t_raw, TMIN_MS / 1000.0)
    return {"wps": wps, "dv": dv, "hpath": hpath, "tpath": tpath,
            "up": up, "t_raw": t_raw, "t_phase": t_phase,
            "setter": setter,
            "vV": dv / t_phase if t_phase else 0.0,
            "v_raw": dv / t_raw if t_raw else 0.0,
            "vH": hpath / t_phase if t_phase else 0.0,
            "vT": tpath / t_phase if t_phase else 0.0,
            "degenerate": (t_raw * 1000 < TMIN_MS or dv < DV_MIN
                           or (dv / t_raw if t_raw else 0) < VV_MIN)}


def anchor_times(plan):
    """Per-anchor arrival time per axis (cumulative path fraction)."""
    wps = plan["wps"]
    totals = [plan["dv"], plan["hpath"], plan["tpath"]]
    cum = [0.0, 0.0, 0.0]
    rows = []
    for a, b in zip(wps, wps[1:]):
        for i in range(3):
            cum[i] += abs(b[i] - a[i])
        rows.append((b, [plan["t_phase"] * cum[i] / totals[i]
                          if totals[i] > 0 else 0.0
                          for i in range(3)]))
    return rows


# ---- Monte Carlo phase V motion ----

def v_cap_speed(rem, up, pct):
    """Terminal cap duty -> speed via inverse V feedforward
    duty = 8 + 0.03*v (cc_v_cap params, tier scale)."""
    scale = min(max(pct / 50.0, 0.6), 2.0)
    cap_scale = 1.0 + (scale - 1.0) * 0.5 if (not up and scale > 1) \
        else scale
    low, k = (24.0, 0.03) if up else (14.0, 0.02)
    zone = (900.0 if up else 1800.0) * scale
    if rem >= zone:
        return None
    duty = max(cap_scale * (low + rem * k), 16.0 if up else 10.0)
    return max((duty - 8.0) / 0.03, 0.0)


def mc_phase_cv(plan, pct, runs=400, seed=20261209, noise_scale=1.0):
    """Simulate phase V: ramp 300/600 ms, constant cruise, terminal
    cap decel; encoder readout plateau 300 ms at start (a4
    measured), encoder age at BM tick ~ U(0,33 ms) (half the 66 ms
    poll, calibrated so segment CV lands in measured 0.01-0.07),
    cruise speed OU noise sd 2% (tau 0.5 s), per-run feedforward
    error sd 3%. CV per analyze_bm口径: 300 ms forward window,
    progress 0.2-0.8, |err vs final| > 100."""
    rng = random.Random(seed)
    dv, v_cruise, up = plan["dv"], plan["vV"], plan["up"]
    ramp = 0.3 if up else 0.6
    cvs = []
    for _ in range(runs):
        ff = 1.0 + rng.gauss(0, 0.03)
        dt = 0.01
        pos, vel, t = 0.0, 0.0, 0.0
        ou = 0.0
        true_hist = []          # (t, pos) at 10 ms
        while pos < dv - 1 and t < plan["t_phase"] + 5:
            ou += (-ou / 0.5) * dt + rng.gauss(
                0, 0.02 * noise_scale * math.sqrt(2 * dt / 0.5))
            target_v = v_cruise * ff * (1.0 + ou)
            if t < ramp:
                target_v *= t / ramp
            cap_v = v_cap_speed(dv - pos, up, pct)
            if cap_v is not None:
                target_v = min(target_v, cap_v)
            vel += (target_v - vel) * dt / 0.15
            pos += vel * dt
            t += dt
            true_hist.append((t, pos))
        # BM samples every 100 ms; encoder age U(0,33ms); first
        # 300 ms readout frozen at start (plateau).
        bm = []
        tb = 0.0
        while tb <= t:
            age = rng.uniform(0, 0.033 * noise_scale)
            te = max(tb - age, 0.0)
            if tb < 0.3:
                p = 0.0
            else:
                idx = min(int(te / dt), len(true_hist) - 1)
                p = true_hist[idx][1] if true_hist else 0.0
            bm.append((tb, round(p)))
            tb += 0.1
        vels = []
        for i in range(len(bm)):
            j = i
            while j < len(bm) and bm[j][0] - bm[i][0] < 0.3:
                j += 1
            if j >= len(bm):
                break
            prog = bm[i][1] / dv if dv else 0
            if 0.2 <= prog <= 0.8 and dv - bm[i][1] > TOL[0]:
                vels.append((bm[j][1] - bm[i][1]) /
                            (bm[j][0] - bm[i][0]))
        if len(vels) >= 5:
            m = statistics.fmean(vels)
            if m > 0:
                cvs.append(statistics.pstdev(vels) / m)
    cvs.sort()
    return {"n": len(cvs), "median": statistics.median(cvs),
            "p95": cvs[int(0.95 * len(cvs)) - 1], "max": cvs[-1]}


# ---- terminal lead model ----

def approach_offset(axis, v_ref, up, pct, coeff_scale=1.0):
    """Settle time relative to reference arrival (s), cap model.

    Axis follows reference until cap zone entry (rem=zone at
    t = Tphase - zone/v_ref), then speed = min(v_ref, cap_speed
    (rem)) integrated to predictive cut rem_cut = v*coast_t+bias,
    plus coast_t. Offset = approach_duration - zone/v_ref.
    Terminal duty->speed uses measured low-duty coefficients, NOT
    feedforward inverse (which gives ~0 speed at H cap floor):
      V speed ~= 35*duty (down50 cap duty20 at rem300, measured
        speed@300 703-707, cut/coast calibration report)
      H speed ~= 20*duty (terminal duty17-20, measured speed
        300-500, control-optimization analysis section 4)
      T speed ~= 1.23*duty-6 (TF1562 calibration line)
    coeff_scale sensitivity 0.75/1.25 brackets mapping error."""
    scale_v = min(max(pct / 50.0, 0.6), 2.0)
    if axis == 0:
        zone = (900.0 if up else 1800.0) * scale_v
        coast_t, bias = (0.05, 30.0) if up else (0.12, 35.0 * scale_v)
        low, k = (24.0, 0.03) if up else (14.0, 0.02)
        cap_scale = 1.0 + (scale_v - 1.0) * 0.5 if (not up and scale_v > 1) else scale_v
        floor_duty = 16.0 if up else 10.0

        def cap_v(rem):
            duty = max(cap_scale * (low + rem * k), floor_duty)
            return 35.0 * coeff_scale * duty
    elif axis == 1:
        zone = 1400.0 * min(max(pct / 50.0, 1.0), 2.0)
        coast_t, bias = (0.12, 12.0) if up else (0.05, 5.0)

        def cap_v(rem):
            duty = max(13.0 + rem * 0.016, 15.0)
            return 20.0 * coeff_scale * duty
    else:
        zone = 90.0
        coast_t, bias = 0.15, 3.0

        def cap_v(rem):
            duty = max(30.0 + rem * 0.25, 26.0)
            return max(1.23 * coeff_scale * duty - 6, 1.0)
    if v_ref <= 0:
        return 0.0
    rem, dur, step = zone, 0.0, 2.0
    while rem > 0:
        v = min(v_ref, cap_v(rem))
        if rem <= v * coast_t + bias:
            break
        dur += step / v
        rem -= step
    dur += coast_t
    return dur - zone / v_ref


def lead_model(plan, pct, coeff_scale=1.0):
    off = [approach_offset(0, plan["vV"], plan["up"], pct, coeff_scale),
           approach_offset(1, plan["vH"], plan["up"], pct, coeff_scale),
           approach_offset(2, plan["vT"], plan["up"], pct, coeff_scale)]
    lead = [0.0, off[1] - off[0], off[2] - off[0]]
    spread_no_lead = (max(off) - min(off)) * 1000
    # Feasibility: axis reference must complete by Tphase-lead
    # while respecting its cap: slack = Tphase - path/cap.
    caps = [v_cap(pct, plan["up"]), h_cap(pct), T_CAP]
    paths = [plan["dv"], plan["hpath"], plan["tpath"]]
    slack = [plan["t_phase"] - paths[i] / caps[i] for i in range(3)]
    extend = max(0.0, lead[1] - slack[1], lead[2] - slack[2])
    return off, lead, spread_no_lead, slack, extend


# ---- reversal + T low speed ----

def reversal_error(v_axis, window_s=0.25):
    """H/T reversal: reference折线 +-v, actual velocity follows
    duty-implied speed with linear duty slew across zero over
    window_s centred on reversal, first-order lag tau=0.15 s.
    Returns max |pos - ref| and overshoot past reversal point."""
    dt, t = 0.005, -1.0
    pos = -v_axis * 1.0     # ref pos at t=-1 (approaching 0)
    vel = v_axis
    max_err, overshoot = 0.0, 0.0
    while t < 1.0:
        ref_v = v_axis if t < 0 else -v_axis
        # duty slew: commanded velocity ramps +v -> -v over window
        if abs(t) < window_s / 2:
            cmd_v = -v_axis * (2 * t / window_s)
        else:
            cmd_v = ref_v
        vel += (cmd_v - vel) * dt / 0.15
        pos += vel * dt
        ref_pos = -abs(v_axis * t) if t < 0 else -abs(v_axis * t)
        ref_pos = v_axis * t if t < 0 else -v_axis * t
        max_err = max(max_err, abs(pos - ref_pos))
        overshoot = max(overshoot, pos)
        t += dt
    return max_err, overshoot


def t_low_speed(plan, break_duty=44.0):
    """T stick-slip simulation at phase reference speed vT.

    Duty = clamp(12+0.7*vT + clamp(err*0.05,-10,10), 0, 95) with
    floor relaxed (spec 2.2); ahead of reference by >20 -> duty 0.
    Moving speed from TF1562 calibration line speed ~= 1.23*duty-6
    (48.5->53.5, 71->82.5, 87.5->101.5). Stuck axis needs
    duty >= break_duty to break away (44 = anti-stiction floor
    rationale; 20 = empty-load min-duty calibration scenario).
    Stall: 1 s window net progress <=2 -> boost +20, budget 2,
    then degraded (current redrive semantics). T path折线 from
    plan waypoints."""
    wps = plan["wps"]
    # reference position along T折线 by time
    segs = []
    t_acc = 0.0
    for a, b in zip(wps, wps[1:]):
        dur = abs(b[2] - a[2]) / plan["vT"] if plan["vT"] else 0
        segs.append((t_acc, t_acc + dur, a[2], b[2]))
        t_acc += dur

    def ref_pos(t):
        for t0, t1, p0, p1 in segs:
            if t <= t1:
                return p0 if t1 == t0 else p0 + (p1 - p0) * (t - t0) / (t1 - t0)
        return segs[-1][3] if segs else wps[0][2]

    dt, t = 0.05, 0.0
    pos = float(wps[0][2])
    moving = False
    boost, boosts_used, degraded = 0.0, 0, False
    stall_ref, stall_t = pos, 0.0
    max_lag, max_ahead, duty0_time = 0.0, 0.0, 0.0
    while t < plan["t_phase"] + 3 and not degraded:
        ref = ref_pos(t)
        # direction of current reference segment
        err = ref - pos
        max_lag = max(max_lag, abs(err))
        duty = 12 + 0.7 * plan["vT"] + max(-10, min(10, err * 0.05))
        # ahead in direction of travel: simplify with signed err
        # vs remaining path direction
        final_dir = 1 if wps[-1][2] >= wps[0][2] else -1
        if -err * final_dir > 20:
            duty = 0.0
            duty0_time += dt
            max_ahead = max(max_ahead, -err * final_dir)
        duty = max(0.0, min(95.0, duty + boost))
        if duty == 0:
            moving = False
        elif not moving and duty >= break_duty:
            moving = True
        if moving and duty > 0:
            speed = max(1.23 * duty - 6, 0.0)
            step_dir = 1 if err >= 0 else -1
            pos += step_dir * min(speed * dt, abs(err) + 5)
            if speed < 5:
                moving = False
        if t >= plan["t_phase"] and abs(wps[-1][2] - pos) <= 20:
            break
        # stall window (only while duty commanded and outside tol)
        if duty > 0 and abs(err) > 20:
            if t - stall_t >= 1.0:
                if abs(pos - stall_ref) <= 2:
                    if boosts_used < 2:
                        boosts_used += 1
                        boost += 20
                    else:
                        degraded = True
                stall_ref, stall_t = pos, t
        else:
            stall_ref, stall_t = pos, t
        t += dt
    return {"final_err": wps[-1][2] - pos, "max_abs_err": max_lag,
            "boosts": boosts_used, "degraded": degraded,
            "duty0_s": duty0_time, "t_end": t}


# ---- 1671 gate injection (mirror of C gate block) ----

class Gate:
    """Mirror of gl_update for V axis (i=0), dt=0.1 s."""

    def __init__(self, start):
        self.last_good = start
        self.prev_good = start
        self.age = 0
        self.fault = False
        self.cand = None
        self.cand_run = 0
        self.prev_raw = None
        self.frozen_run = 0
        self.accepted = True

    def update(self, raw, v_plan, dir_plan, duty_prev=30.0):
        d0 = max(1.5 * 235.0, 5800.0 * 0.1)
        if self.prev_raw is not None and abs(raw - self.prev_raw) <= 2:
            self.frozen_run += 1
        else:
            self.frozen_run = 1
        self.prev_raw = raw
        if self.fault:
            self.accepted = False
            return self.last_good
        allowance = min(d0 + v_plan * self.age * 0.1, 2 * d0)
        reason = 0
        if abs(raw - 1671) <= 10 and abs(self.last_good - 1671) > 100:
            reason = 1
        if reason == 0 and abs(raw - self.last_good) > allowance:
            reason = 2
        if (reason == 0 and abs(raw - 1671) <= 10
                and abs(self.last_good - 1671) <= d0):
            pred = self.last_good + (self.last_good - self.prev_good)
            if abs(raw - pred) > 100:
                reason = 3
        if (reason == 0 and self.frozen_run >= 3 and duty_prev != 0
                and v_plan * 0.1 > 100
                and abs(self.last_good - 1671) <= d0):
            reason = 4
        if reason:
            self.age += 1
            resync = False
            if self.cand is None:
                self.cand, self.cand_run = raw, 1
            else:
                step = raw - self.cand
                if abs(step) <= d0 and dir_plan and step * dir_plan > 0:
                    self.cand, self.cand_run = raw, self.cand_run + 1
                    if self.cand_run >= 3:
                        self.last_good, self.age = raw, 0
                        self.cand, self.cand_run = None, 0
                        resync = True
                else:
                    self.cand, self.cand_run = raw, 1
            if self.age >= 15:
                self.fault = True
            self.accepted = resync
            return self.last_good
        self.prev_good = self.last_good
        self.last_good = raw
        self.age = 0
        self.cand, self.cand_run = None, 0
        self.accepted = True
        return raw


def inject_burst(start_pos, v_plan, dir_plan, burst_len,
                 target=None, pct=50):
    """True V moves at v_plan; raw = 1671 for burst_len ticks
    starting at tick 5. Returns gate trace summary incl. blind
    cut evaluation when target given (rem at burst start)."""
    g = Gate(start_pos)
    true_pos = start_pos
    cut_tick = None
    pos_at_cut = None
    last_good_tick = 0
    coast_t = 0.05 if dir_plan > 0 else 0.12
    scale = min(max(pct / 50.0, 0.6), 2.0)
    bias = 30.0 if dir_plan > 0 else 35.0 * scale
    for tick in range(40):
        if cut_tick is None:
            true_pos += dir_plan * v_plan * 0.1
        raw = 1671.0 if 5 <= tick < 5 + burst_len else true_pos
        gated = g.update(raw, v_plan, dir_plan)
        if g.accepted:
            last_good_tick = tick
        if target is not None and cut_tick is None and g.age > 2:
            rem_along = (target - gated) * dir_plan
            if rem_along <= 1000:
                v_blind = min(v_plan, 700.0 * scale)
                blind_s = (tick - last_good_tick) * 0.1
                rem_pred = rem_along - v_blind * blind_s
                if rem_pred <= v_blind * coast_t + bias \
                        or rem_along <= 150:
                    cut_tick = tick
                    pos_at_cut = true_pos
        if g.fault:
            break
    return {"age": g.age, "fault": g.fault, "gated": g.last_good,
            "true_pos": true_pos, "cut_tick": cut_tick,
            "pos_at_cut": pos_at_cut,
            "accepted_after": g.accepted}


def main():
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("  PASS " if cond else "  FAIL ") + msg)
        if not cond:
            ok = False

    print("== 1. Current sub-segment planning: structural CV floor ==")
    for name, (up_wps, down_wps) in TRAJ.items():
        for pct in (30, 50, 100):
            for label, wps in (("up", up_wps), ("down", down_wps)):
                subs = subsegments(wps, pct)
                speeds = "/".join(f"{s['vV']:.0f}({s['setter']})"
                                  for s in subs)
                pool = current_pooling_cv(wps, pct)
                win, n = current_window_cv(wps, pct)
                print(f"{name} {pct}% {label}: subseg vV {speeds} "
                      f"poolCV={pool if pool is None else round(pool,3)} "
                      f"windowCV={win if win is None else round(win,3)}"
                      f"(n={n})")
    for name in ("panel", "Chi"):
        for label, wps in (("up", TRAJ[name][0]),
                           ("down", TRAJ[name][1])):
            pool = current_pooling_cv(wps, 50)
            check(pool is not None and pool > 0.15,
                  f"RED {name} 50% {label} sub-segment pooling "
                  f"CV={pool:.3f} > 0.15")
    win_panel, _ = current_window_cv(TRAJ["panel"][0], 50)
    check(win_panel > 0.15,
          f"RED panel 50% up frozen-window analytic CV="
          f"{win_panel:.3f} > 0.15")
    win_chi, n_chi = current_window_cv(TRAJ["Chi"][0], 50)
    print(f"  NOTE Chi 50% up frozen-window analytic CV={win_chi:.3f} "
          f"(n={n_chi}): slow T-set sub-segment (vV=298) lies at "
          f"phase progress <0.2, outside the window; window CV "
          f"alone does not capture Chi structural floor. "
          f"Sub-segment pooling above is the RED evidence.")

    print("\n== 2. Phase planning analytic + Monte Carlo ==")
    for name, (up_wps, down_wps) in TRAJ.items():
        for pct in (30, 50, 100):
            for label, wps in (("up", up_wps), ("down", down_wps)):
                p = phase_plan(wps, pct)
                print(f"{name} {pct}% {label}: dv={p['dv']:.0f} "
                      f"Hpath={p['hpath']:.0f} Tpath={p['tpath']:.0f} "
                      f"setter={p['setter']} Tphase={p['t_phase']:.2f}s "
                      f"vV={p['vV']:.0f} vH={p['vH']:.0f} "
                      f"vT={p['vT']:.1f} analyticCV=0"
                      f"{' DEGENERATE(D4)' if p['degenerate'] else ''}")
    for name in ("panel", "Chi"):
        for pct in (30, 50, 100):
            for label, wps in (("up", TRAJ[name][0]),
                               ("down", TRAJ[name][1])):
                p = phase_plan(wps, pct)
                mc = mc_phase_cv(p, pct)
                print(f"MC {name} {pct}% {label}: median={mc['median']:.3f} "
                      f"p95={mc['p95']:.3f} max={mc['max']:.3f} "
                      f"(runs={mc['n']})")
                if pct == 50:
                    check(mc["median"] <= 0.08 and mc["p95"] <= 0.15,
                          f"phase MC {name} 50% {label} median<=0.08 "
                          f"p95<=0.15")
    p = phase_plan(TRAJ["panel"][0], 50)
    mc2 = mc_phase_cv(p, 50, noise_scale=2.0)
    print(f"MC sensitivity panel 50% up noise x2: "
          f"median={mc2['median']:.3f} p95={mc2['p95']:.3f}")

    print("\n== 3. Anchor arrival times (50% up) ==")
    for name in TRAJ:
        p = phase_plan(TRAJ[name][0], 50)
        for wp, times in anchor_times(p):
            print(f"{name} anchor {wp}: V {times[0]:.2f}s "
                  f"H {times[1]:.2f}s T {times[2]:.2f}s")
    # panel H retracted (H=0 first reached) V position
    p = phase_plan(TRAJ["panel"][0], 50)
    t_h0 = 6023 / p["vH"]
    print(f"panel 50% up: H reaches 0 at {t_h0:.2f}s, "
          f"V={1878 + p['vV'] * t_h0:.0f} (D2 spatial path)")

    print("\n== 4. Terminal lead model ==")
    for name in ("panel", "Chi", "Small-step", "Siu", "Moon"):
        for pct in (30, 50, 100):
            for label, wps in (("up", TRAJ[name][0]),
                               ("down", TRAJ[name][1])):
                p = phase_plan(wps, pct)
                if p["degenerate"]:
                    continue
                off, lead, spread, slack, extend = lead_model(p, pct)
                print(f"{name} {pct}% {label}: settle offset vs "
                      f"Tphase V{off[0]*1000:+.0f} H{off[1]*1000:+.0f} "
                      f"T{off[2]*1000:+.0f} ms, no-lead spread "
                      f"{spread:.0f} ms, lead_H={lead[1]*1000:+.0f} ms "
                      f"(H slack {slack[1]*1000:.0f} ms) "
                      f"lead_T={lead[2]*1000:+.0f} ms "
                      f"(T slack {slack[2]*1000:.0f} ms) "
                      f"Tphase_extend={extend*1000:.0f} ms")
    for cs in (0.75, 1.25):
        p = phase_plan(TRAJ["panel"][0], 50)
        off, lead, spread, slack, extend = lead_model(p, 50, cs)
        print(f"sensitivity panel 50% up coeff x{cs}: "
              f"lead_H={lead[1]*1000:+.0f} ms extend={extend*1000:.0f} ms")
    print("  NOTE lead is a pure reference time shift: settle "
          "shifts 1:1, sensitivity = 1.0 ms/ms (spec 6.1 item 4 "
          "'<1' not satisfiable under shift model). Lead error "
          "budget for spread<=500 ms is +-250 ms around optimum "
          "before other variance.")
    print("  NOTE H-setter phases (panel/Chi all tiers) have H "
          "slack 0: positive lead_H is infeasible inside spec 1.2 "
          "Tphase; it requires extending Tphase (V slower, CV "
          "preserved) or reworking H terminal cap. Board "
          "calibration (step 6) sets actual lead; model gives "
          "initial value and feasibility constraint only.")

    print("\n== 5. Reversal + T low speed + duty margins ==")
    for v_axis, label in ((900, "panel H 50%"), (1700, "H 100%"),
                          (25.4, "panel T 50%")):
        for win in (0.2, 0.25, 0.3):
            err, over = reversal_error(v_axis, win)
            print(f"reversal {label} v={v_axis} window={win*1000:.0f}ms "
                  f"max_track_err={err:.0f} overshoot={over:.0f}")
    for name in TRAJ:
        for pct in (30, 50, 100):
            p = phase_plan(TRAJ[name][0], pct)
            duty_v = min(max(8 + 0.03 * p["vV"], 12), 95)
            duty_h = min(max(15 + 0.045 * p["vH"], 18), 95)
            duty_t = 12 + 0.7 * p["vT"]
            print(f"duty {name} {pct}% up: V {duty_v:.1f} "
                  f"H {duty_h:.1f} T {duty_t:.1f} "
                  f"(T floor44, T min20, V+ break~12, V- break~24-30, "
                  f"H break13-15)")
    for name in ("panel", "Chi", "Siu", "Moon"):
        p = phase_plan(TRAJ[name][0], 50)
        for brk in (44.0, 20.0):
            r = t_low_speed(p, break_duty=brk)
            print(f"T low-speed {name} 50% up vT={p['vT']:.1f} "
                  f"break_duty={brk:.0f}: final_err={r['final_err']:.0f} "
                  f"max_abs_err={r['max_abs_err']:.0f} "
                  f"boosts={r['boosts']} degraded={r['degraded']} "
                  f"duty0={r['duty0_s']:.1f}s")

    print("\n== 6. 1671 burst injection (phase v_plan) ==")
    # cruise: panel 50% up mid-phase V=8000, vV=952
    r = inject_burst(8000, 952, 1, 5)
    print(f"cruise burst5: age_end={r['age']} fault={r['fault']} "
          f"gated={r['gated']:.0f} true={r['true_pos']:.0f}")
    check(not r["fault"] and r["age"] == 0,
          "cruise 5-sample burst rejected then recovered, no fault")
    # reversal moment: H reverses, V still cruising (1671 V-only);
    # also phase-start ambiguous zone panel V=1878
    r = inject_burst(1878, 952, 1, 5)
    print(f"phase-start V=1878 burst5: age_end={r['age']} "
          f"fault={r['fault']} gated={r['gated']:.0f}")
    check(not r["fault"], "phase-start burst no fault (gate holds)")
    # blind zone: down phase rem=424 at burst start (tick5), vV=952
    start = 1878 + 900
    r = inject_burst(start, 952, -1, 10, target=1878, pct=50)
    print(f"blind burst10 rem424-at-burst down50: cut_tick={r['cut_tick']} "
          f"fault={r['fault']} true_pos_at_cut={r['pos_at_cut']:.0f} "
          f"(target1878, coast after cut not simulated)")
    check(r["cut_tick"] is not None,
          "blind-zone burst triggers blind cut")
    # rem=900 at burst start: blind clamp 700 < true 952, predicted
    # rem lags; cut may arrive after true target crossing.
    r = inject_burst(1878 + 900 + 476, 952, -1, 15, target=1878, pct=50)
    print(f"blind burst15 rem900-at-burst down50: cut_tick="
          f"{r['cut_tick']} fault={r['fault']} "
          f"true_pos_at_cut={r['pos_at_cut']} (target1878)")
    r = inject_burst(8000, 952, 1, 15)
    print(f"cruise burst15: fault={r['fault']} age={r['age']}")
    check(r["fault"], "15-sample burst -> N_FAULT (L2 I9 consistent)")
    # 100% blind extrapolation error
    p100 = phase_plan(TRAJ["panel"][0], 100)
    v_blind = min(p100["vV"], 700 * 2.0)
    print(f"panel 100% up vV={p100['vV']:.0f} blind clamp "
          f"{v_blind:.0f}: under-travel estimate "
          f"{(p100['vV']-v_blind)*0.5:.0f} counts per 0.5 s burst "
          f"(cap zone up={900*2:.0f}, rem1000 outside zone, "
          f"cruise speed applies)")

    print("\n== 7. D4 short-phase table ==")
    print(f"proposal: Tmin={TMIN_MS:.0f} ms as degeneration "
          f"threshold (not stretch), degenerate if Tphase_raw<"
          f"Tmin or dv<{DV_MIN:.0f} or vV_raw<{VV_MIN:.0f}")
    for name, (up_wps, down_wps) in TRAJ.items():
        for pct in (30, 50, 100):
            for label, wps in (("up", up_wps), ("down", down_wps)):
                p = phase_plan(wps, pct)
                n_win = 0.6 * p["t_phase"] / 0.1
                print(f"{name} {pct}% {label}: Traw={p['t_raw']:.2f}s "
                      f"dv={p['dv']:.0f} vV_raw={p['v_raw']:.0f} "
                      f"window_n~{n_win:.0f}"
                      f"{' CV<20 INCONCLUSIVE' if n_win < 20 else ''}"
                      f"{' DEGENERATE' if p['degenerate'] else ''}")

    print("\nRED RESULT:", "PASS (red reproduced, phase green)"
          if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
