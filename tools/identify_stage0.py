#!/usr/bin/env python3
"""Stage 0 offline identification tool (spec 2026-12-11 §5/§5.1, plan §1).

Fits a first-order step model to single-axis constant-duty steps:

    v(t) = 0                                  t < t0 + theta
    v(t) = v_ss * (1 - exp(-(t-t0-theta)/tau))  t >= t0 + theta

with v_ss = K * (duty - duty0) across duty levels (multi-leg
regression gives K and duty0). theta is the command-to-motion lag
(pure / equivalent dead time, an input to the MO T_Sigma).

Velocity comes from BM position data with the SAME estimator the
firmware uses (cc_v_vel / cc_h_vel): a fixed 4-sample window
difference over gated positions; only fresh samples enter the window
and stale / spike samples hold the last credible value. NO EWMA or
second filter is stacked on top (spec §0 item 2).

Unidentifiable, not fake: when the curve is not first-order (low R^2),
when the signal is drowned by noise (v_ss not significant against the
pre-step velocity noise), or when the best tau sits on the search
bound, the fit reports status "unidentifiable" with a reason and
returns NO tau/K. That is the plan §1.4 kill condition, implemented
as a return value instead of a raised exception so batch runs can
record it per leg.

BM line format (Actuator_Control.c, 10 Hz):
  BM,tick_ms,Vpos,Vtgt,Vout,Verr,Hpos,Htgt,Hout,Herr,Tpos,Ttgt,Tout,Terr
Positions are counts; tick is HAL_GetTick() ms; BM quantum is 100 ms.

Usage:
  python3 -m unittest tools.test_identify_stage0 -v
  python3 tools/identify_stage0.py <capture.log> --axis V --duty 50 \
      --t0-s <step epoch seconds, monotonic clock of the capture>
"""
import argparse
import json
import math
import re
import statistics
import sys

# Known single-sample encoder glitch value (AGENTS.md §8): a sample
# equal to this is never a real position.
SPIKE_VALUE = 1671.0
# A consecutive-sample jump larger than this cannot be physical motion
# at 10 Hz (V cruise <= ~1800 counts/s -> <= 180 counts/tick; T <= 8):
# it is the stale-read signature (flat then jump), so hold.
MAX_STEP_COUNTS = 600.0
# Fit quality gates (plan §1.4: non-first-order / noise-drowned -> stop).
MIN_R2 = 0.70
MIN_SIGNAL_NOISE = 5.0   # v_ss must exceed this multiple of pre-step noise
TAU_MIN_S = 0.05         # search bounds; a best fit on a bound is not
TAU_MAX_S = 3.00         # a resolved tau, it is "faster/slower than range"
THETA_MAX_S = 1.00
WINDOW_DEFAULT = 4       # firmware cc_v_vel / cc_h_vel window (samples)

BM_RE = re.compile(
    r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
    r"(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
    r"(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)")
BMS_RE = re.compile(
    r"BMS Data: vol:([\d.]+)V, current:(-?[\d.]+)A, percent:(\d+)")

AXIS_INDEX = {"V": 0, "H": 1, "T": 2}


def parse_bm_lines(text):
    """Parse BM lines out of a relay capture / TF-log text dump.

    Returns a list of dicts with tick_ms (int), pos/tgt/out/err
    (3-float lists, axes V/H/T) and mono_s when the line carries a
    leading monotonic timestamp (relay capture format).
    """
    rows = []
    for line in text.splitlines():
        m = BM_RE.search(line)
        if not m:
            continue
        vals = [float(x) for x in m.groups()]
        mono = None
        head = line[:m.start()].strip()
        if head:
            try:
                mono = float(head.split()[0])
            except ValueError:
                mono = None
        rows.append({
            "tick_ms": int(vals[0]),
            "pos": [vals[1], vals[5], vals[9]],
            "tgt": [vals[2], vals[6], vals[10]],
            "out": [vals[3], vals[7], vals[11]],
            "err": [vals[4], vals[8], vals[12]],
            "mono_s": mono,
        })
    return rows


def parse_bms_lines(text):
    """Extract (mono_s, voltage, current, percent) from BMS Data lines."""
    out = []
    for line in text.splitlines():
        m = BMS_RE.search(line)
        if not m:
            continue
        mono = None
        head = line[:m.start()].strip()
        if head:
            try:
                mono = float(head.split()[0])
            except ValueError:
                mono = None
        out.append({"mono_s": mono, "voltage": float(m.group(1)),
                    "current": float(m.group(2)),
                    "percent": int(m.group(3))})
    return out


def windowed_velocity(times_s, pos, window=WINDOW_DEFAULT):
    """Fixed-window difference velocity, firmware-mirror.

    times_s / pos are parallel sample lists (10 Hz BM ticks).
    A sample is rejected (never enters the window, velocity held) when
    it equals the known spike value or jumps more than MAX_STEP_COUNTS
    from the last accepted sample (stale-read signature). Otherwise
    the window slides over the last `window` accepted samples and
    v = (pos[-1] - pos[0]) / (t[-1] - t[0]); with 2..window-1 samples
    the partial window is used, exactly like cc_v_est_update.
    Returns [(t_s, v_counts_per_s), ...], one entry per accepted
    sample once at least 2 samples are in the window.
    """
    hist_t, hist_p = [], []
    vel = []
    last_v = None
    for t, p in zip(times_s, pos):
        if p == SPIKE_VALUE:
            continue  # hold: glitch never enters the window
        if hist_p and abs(p - hist_p[-1]) > MAX_STEP_COUNTS:
            continue  # hold: stale jump, not physical motion
        hist_t.append(t)
        hist_p.append(p)
        if len(hist_t) > window:
            hist_t.pop(0)
            hist_p.pop(0)
        if len(hist_t) >= 2:
            dt = hist_t[-1] - hist_t[0]
            if dt > 0.01:
                last_v = (hist_p[-1] - hist_p[0]) / dt
                vel.append((t, last_v))
    return vel


def _fit_grid(vel, t0, tau_grid, theta_grid):
    """Least-squares v_ss for each (tau, theta); return best SSE fit."""
    best = None
    for tau in tau_grid:
        for theta in theta_grid:
            num = den = sse_num = 0.0
            # First pass: optimal v_ss for this (tau, theta).
            fs = []
            for t, v in vel:
                if t < t0 + theta:
                    f = 0.0
                else:
                    f = 1.0 - math.exp(-(t - t0 - theta) / tau)
                fs.append(f)
                num += v * f
                den += f * f
            if den <= 0:
                continue
            v_ss = num / den
            if v_ss <= 0:
                continue
            sse = sum((v - v_ss * f) ** 2 for (_, v), f in zip(vel, fs))
            if best is None or sse < best["sse"]:
                best = {"tau": tau, "theta": theta, "v_ss": v_ss,
                        "sse": sse}
    return best


def _logspace(lo, hi, n):
    return [lo * (hi / lo) ** (i / (n - 1)) for i in range(n)]


def fit_first_order_step(vel, t0):
    """Fit v(t) = v_ss*(1-exp(-(t-t0-theta)/tau)) to a velocity series.

    vel: [(t_s, v)] with t in seconds (same clock as t0).
    Only the rise + cruise part is fitted: the series is truncated at
    the first sustained fall below 70% of the plateau (terminal
    deceleration), so a step leg's cut/coast tail cannot bend the fit.
    Returns {"status": "ok", "tau_s", "v_ss", "theta_s", "r2",
    "noise_std", "n"} or {"status": "unidentifiable", "reason": ...}.
    """
    if len(vel) < 10:
        return {"status": "unidentifiable",
                "reason": "too few velocity samples (%d)" % len(vel)}
    pre = [v for t, v in vel if t < t0]
    post = [(t, v) for t, v in vel if t >= t0]
    if len(post) < 10:
        return {"status": "unidentifiable",
                "reason": "too few post-step samples (%d)" % len(post)}
    noise = statistics.pstdev(pre) if len(pre) >= 4 else 0.0
    # Plateau = robust high percentile of post-step velocity; truncate
    # at the END of the cruise: keep data up to the last sample that
    # still reaches 90% of the plateau, so the terminal deceleration
    # (a sustained fall to ~0) cannot bend the fit, while a dip that
    # later recovers (oscillation / noisy cruise) stays in the fit.
    plateau = sorted(v for _, v in post)[int(0.9 * (len(post) - 1))]
    if plateau <= 0:
        return {"status": "unidentifiable",
                "reason": "no positive cruise velocity (plateau %.1f)"
                % plateau}
    last_high = max(i for i, (_, v) in enumerate(post)
                    if v >= 0.9 * plateau)
    fit_vel = post[:last_high + 1]
    if len(fit_vel) < 10:
        fit_vel = post
    # Coarse grid, then two refinement rounds around the best point.
    best = _fit_grid(
        fit_vel, t0,
        _logspace(TAU_MIN_S, TAU_MAX_S, 40),
        [i * 0.02 for i in range(int(THETA_MAX_S / 0.02) + 1)])
    if best is None:
        return {"status": "unidentifiable",
                "reason": "no positive v_ss on the (tau, theta) grid"}
    for _ in range(2):
        taus = _logspace(max(TAU_MIN_S, best["tau"] * 0.7),
                         min(TAU_MAX_S, best["tau"] * 1.4), 15)
        thetas = [best["theta"] + d for d in
                  (-0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04)]
        thetas = [th for th in thetas if 0.0 <= th <= THETA_MAX_S]
        refined = _fit_grid(fit_vel, t0, taus, thetas)
        if refined is not None and refined["sse"] < best["sse"]:
            best = refined
    mean_v = statistics.fmean(v for _, v in fit_vel)
    sst = sum((v - mean_v) ** 2 for _, v in fit_vel)
    r2 = 1.0 - best["sse"] / sst if sst > 0 else 0.0
    if best["tau"] <= TAU_MIN_S * 1.05 or best["tau"] >= TAU_MAX_S * 0.95:
        return {"status": "unidentifiable",
                "reason": "tau on search bound (%.3f s): rise faster "
                "than one sample or slower than the window" % best["tau"]}
    if r2 < MIN_R2:
        return {"status": "unidentifiable",
                "reason": "not first-order: R2=%.3f < %.2f" % (r2, MIN_R2)}
    if noise > 0 and best["v_ss"] < MIN_SIGNAL_NOISE * noise:
        return {"status": "unidentifiable",
                "reason": "signal drowned by noise: v_ss=%.1f, "
                "pre-step noise std=%.1f" % (best["v_ss"], noise)}
    return {"status": "ok", "tau_s": best["tau"], "v_ss": best["v_ss"],
            "theta_s": best["theta"], "r2": r2, "noise_std": noise,
            "n": len(fit_vel)}


def identify_axis(legs):
    """Identify one axis from several constant-duty step legs.

    legs: [{"duty": float, "vel": [(t_s, v)], "t0": float}].
    Returns {"status": "ok", "tau_s", "theta_s",
    "legs": [{"duty", "v_ss", "tau_s", "theta_s", "r2"}]}
    plus "K" / "duty0" / "k_r2" when >= 2 distinct duties regress
    v_ss = K*(duty-duty0); otherwise no K (single duty cannot
    separate K from duty0). Any unidentifiable leg -> whole axis
    unidentifiable (no partial K).
    """
    fits = []
    for leg in legs:
        fit = fit_first_order_step(leg["vel"], leg["t0"])
        if fit["status"] != "ok":
            return {"status": "unidentifiable",
                    "reason": "leg duty=%s: %s"
                    % (leg["duty"], fit["reason"])}
        fits.append({"duty": leg["duty"], "v_ss": fit["v_ss"],
                     "tau_s": fit["tau_s"], "theta_s": fit["theta_s"],
                     "r2": fit["r2"]})
    out = {"status": "ok",
           "tau_s": statistics.median(f["tau_s"] for f in fits),
           "theta_s": statistics.median(f["theta_s"] for f in fits),
           "legs": fits}
    duties = sorted({f["duty"] for f in fits})
    if len(duties) >= 2:
        xs = [f["duty"] for f in fits]
        ys = [f["v_ss"] for f in fits]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        if sxx <= 0:
            return {"status": "unidentifiable",
                    "reason": "duty regression degenerate (sxx=0)"}
        k = sxy / sxx
        b = my - k * mx
        sst = sum((y - my) ** 2 for y in ys)
        sse = sum((y - (k * x + b)) ** 2 for x, y in zip(xs, ys))
        kr2 = 1.0 - sse / sst if sst > 0 else 0.0
        if k <= 0 or kr2 < 0.80:
            return {"status": "unidentifiable",
                    "reason": "v_ss-vs-duty not linear: K=%.3f, R2=%.3f"
                    % (k, kr2)}
        out["K"] = k
        out["duty0"] = -b / k
        out["k_r2"] = kr2
    return out


def _resample_fine(u_t, u_v, t_start, t_end, dt=0.01):
    """Resample a (possibly sparse) input series onto a fixed fine grid.

    Piecewise-linear interpolation; 0 before the first sample, last
    value held after the final sample.
    """
    n = int((t_end - t_start) / dt) + 1
    out = []
    j = 0
    for i in range(n):
        t = t_start + i * dt
        if t <= u_t[0]:
            out.append(0.0)
            continue
        if t >= u_t[-1]:
            out.append(u_v[-1])
            continue
        while j + 1 < len(u_t) and u_t[j + 1] < t:
            j += 1
        t0_, t1_ = u_t[j], u_t[j + 1]
        v0_, v1_ = u_v[j], u_v[j + 1]
        out.append(v0_ + (v1_ - v0_) * (t - t0_) / (t1_ - t0_)
                   if t1_ != t0_ else v1_)
    return out


def _filter_response(u_fine, tau, theta, eval_t, t_start, dt=0.01):
    """First-order filter of a delayed fine-grid input, Euler dt.

    u_fine: input values on the grid t_start + i*dt. The input is
    delayed by theta (an integer number of grid steps, rounded).
    Returns the filter output at each eval_t (linear interpolation
    between grid steps). State starts at 0 at t_start.
    """
    shift = int(round(theta / dt))
    n = len(u_fine)
    x = 0.0
    # Simulate once over the whole grid, record x at grid points.
    xs = [0.0] * (n + 1)
    for i in range(n):
        src = i - shift
        u = u_fine[src] if 0 <= src < n else 0.0
        x += (u - x) / tau * dt
        xs[i + 1] = x
    out = []
    for t in eval_t:
        pos = (t - t_start) / dt
        i0 = int(pos)
        if i0 < 0:
            out.append(0.0)
        elif i0 >= n:
            out.append(xs[n])
        else:
            frac = pos - i0
            out.append(xs[i0] * (1 - frac) + xs[i0 + 1] * frac)
    return out


def _ls_2col(f1, f2, y):
    """Least squares y ~ a*f1 + b*f2. Returns (a, b, sse) or None."""
    s11 = sum(v * v for v in f1)
    s12 = sum(a * b for a, b in zip(f1, f2))
    s22 = sum(v * v for v in f2)
    sy1 = sum(a * b for a, b in zip(f1, y))
    sy2 = sum(a * b for a, b in zip(f2, y))
    det = s11 * s22 - s12 * s12
    if abs(det) < 1e-12:
        return None
    a = (sy1 * s22 - sy2 * s12) / det
    b = (s11 * sy2 - s12 * sy1) / det
    sse = sum((yy - a * x1 - b * x2) ** 2
              for yy, x1, x2 in zip(y, f1, f2))
    return a, b, sse


def _truncate_cruise_end(vel):
    """Keep rise + cruise, drop the terminal deceleration.

    vel: [(t, v_along)] with v_along >= 0. Keeps data up to the last
    sample reaching 90% of the plateau (90th percentile); a dip that
    later recovers stays in the fit.
    """
    if len(vel) < 10:
        return vel
    plateau = sorted(v for _, v in vel)[int(0.9 * (len(vel) - 1))]
    if plateau <= 0:
        return vel
    last_high = max(i for i, (_, v) in enumerate(vel)
                    if v >= 0.9 * plateau)
    out = vel[:last_high + 1]
    return out if len(out) >= 10 else vel


def _filter_fine(u_fine, tau, theta, dt=0.01):
    """First-order filter over a whole fine grid; returns x[0..n].

    x[0] = 0 at t_start; x[i+1] is the state after step i, driven by
    the input delayed by theta (integer grid steps, rounded).
    """
    shift = int(round(theta / dt))
    n = len(u_fine)
    xs = [0.0] * (n + 1)
    x = 0.0
    for i in range(n):
        src = i - shift
        u = u_fine[src] if 0 <= src < n else 0.0
        x += (u - x) / tau * dt
        xs[i + 1] = x
    return xs


def _sample_grid(xs, t_start, t, dt=0.01):
    """Linear interpolation of a fine-grid series at time t."""
    pos = (t - t_start) / dt
    i0 = int(pos)
    if i0 < 0:
        return 0.0
    if i0 >= len(xs) - 1:
        return xs[-1]
    frac = pos - i0
    return xs[i0] * (1 - frac) + xs[i0 + 1] * frac


def fit_position(legs):
    """First-order fit in the POSITION domain (window-free tau).

    Same plant model as fit_driven, but the model output is
    integrated to position and compared with the measured positions.
    The velocity-domain fit smears the rise through the 4-sample
    window (apparent tau grows with window length), so this fit
    gives the unbiased plant tau; K must agree between the two.
    Gates: velocity-domain R^2 of this fit's model against the
    windowed velocity >= 0.70, and position residual RMS <= 5% of
    the leg travel; otherwise unidentifiable.
    legs: {"t", "u", "pos", "t0", "sign"} (along coordinates; "vel"
    optional -- computed from pos when absent).
    Returns {"status": "ok", "tau_s", "theta_s", "K", "duty0",
    "r2_pos", "r2_vel", ...} or {"status": "unidentifiable", ...}.
    """
    if not legs:
        return {"status": "unidentifiable", "reason": "no legs"}
    prep = []
    for leg in legs:
        t = leg["t"]
        pos = leg["pos"]
        t0 = leg["t0"]
        vel = leg.get("vel")
        if vel is None:
            vel = windowed_velocity(t, pos, window=WINDOW_DEFAULT)
        vel_post = [(tt, vv) for tt, vv in vel if tt >= t0]
        if len(vel_post) < 10:
            return {"status": "unidentifiable",
                    "reason": "leg t0=%.1f: too few post-step samples"
                    % t0}
        vel_tr = _truncate_cruise_end(vel_post)
        t_end = vel_tr[-1][0]
        # Reference position: last sample at or before t0.
        pos0 = pos[0]
        for tt, pp in zip(t, pos):
            if tt <= t0:
                pos0 = pp
            else:
                break
        idx = [i for i, tt in enumerate(t) if t0 <= tt <= t_end]
        if len(idx) < 10:
            return {"status": "unidentifiable",
                    "reason": "leg t0=%.1f: too few position samples"
                    % t0}
        travel = max(pos[i] for i in idx) - pos0
        if travel <= 0:
            return {"status": "unidentifiable",
                    "reason": "leg t0=%.1f: no travel" % t0}
        t_start = t0 - 1.0
        t_end_grid = t[-1] + 0.5
        prep.append({**leg, "t_start": t_start,
                     "u_fine": _resample_fine(t, leg["u"],
                                              t_start, t_end_grid),
                     "step_fine": _resample_fine(
                         [t0, t[-1] + 1.0], [1.0, 1.0],
                         t_start, t_end_grid),
                     "pos0": pos0, "idx": idx, "travel": travel,
                     "vel_tr": vel_tr})

    def evaluate(tau, theta):
        p1_all, p2_all, y_all = [], [], []
        for leg in prep:
            xs1 = _filter_fine(leg["u_fine"], tau, theta)
            xs2 = _filter_fine(leg["step_fine"], tau, theta)
            # Cumulative trapezoidal integrals (position basis).
            dt = 0.01
            c1 = [0.0] * len(xs1)
            c2 = [0.0] * len(xs2)
            for i in range(1, len(xs1)):
                c1[i] = c1[i - 1] + 0.5 * (xs1[i] + xs1[i - 1]) * dt
                c2[i] = c2[i - 1] + 0.5 * (xs2[i] + xs2[i - 1]) * dt
            t_start = leg["t_start"]
            for i in leg["idx"]:
                tt = leg["t"][i]
                p1_all.append(_sample_grid(c1, t_start, tt))
                p2_all.append(_sample_grid(c2, t_start, tt))
                y_all.append(leg["pos"][i] - leg["pos0"])
        sol = _ls_2col(p1_all, p2_all, y_all)
        if sol is None:
            return None
        k, neg_c, sse = sol
        c = -neg_c
        if k <= 0 or c <= 0:
            return None
        return {"tau": tau, "theta": theta, "K": k, "duty0": c / k,
                "sse": sse, "n": len(y_all)}

    best = None
    for tau in _logspace(TAU_MIN_S, TAU_MAX_S, 25):
        for theta in [i * 0.05
                      for i in range(int(THETA_MAX_S / 0.05) + 1)]:
            res = evaluate(tau, theta)
            if res is not None and (best is None
                                    or res["sse"] < best["sse"]):
                best = res
    if best is None:
        return {"status": "unidentifiable",
                "reason": "no (tau, theta) with K>0 and duty0>0"}
    for _ in range(2):
        for tau in _logspace(max(TAU_MIN_S, best["tau"] * 0.7),
                             min(TAU_MAX_S, best["tau"] * 1.4), 11):
            for theta in [best["theta"] + d for d in
                          (-0.05, -0.025, 0.0, 0.025, 0.05)]:
                if not 0.0 <= theta <= THETA_MAX_S:
                    continue
                res = evaluate(tau, theta)
                if res is not None and res["sse"] < best["sse"]:
                    best = res
    # Gates: position R^2, velocity-domain R^2 of the same model,
    # residual RMS vs travel, tau not on a bound.
    y_all = []
    resid_sq = 0.0
    travel_max = max(leg["travel"] for leg in prep)
    for leg in prep:
        xs1 = _filter_fine(leg["u_fine"], best["tau"], best["theta"])
        xs2 = _filter_fine(leg["step_fine"], best["tau"], best["theta"])
        dt = 0.01
        c1 = [0.0] * len(xs1)
        c2 = [0.0] * len(xs2)
        for i in range(1, len(xs1)):
            c1[i] = c1[i - 1] + 0.5 * (xs1[i] + xs1[i - 1]) * dt
            c2[i] = c2[i - 1] + 0.5 * (xs2[i] + xs2[i - 1]) * dt
        for i in leg["idx"]:
            tt = leg["t"][i]
            pred = (best["K"] * _sample_grid(c1, leg["t_start"], tt)
                    - best["K"] * best["duty0"]
                    * _sample_grid(c2, leg["t_start"], tt))
            y = leg["pos"][i] - leg["pos0"]
            y_all.append(y)
            resid_sq += (y - pred) ** 2
    mean_y = statistics.fmean(y_all)
    sst = sum((y - mean_y) ** 2 for y in y_all)
    r2_pos = 1.0 - best["sse"] / sst if sst > 0 else 0.0
    resid_rms = (resid_sq / len(y_all)) ** 0.5
    # Velocity-domain R^2 of the same (tau, theta, K, duty0).
    v_pred, v_meas = [], []
    for leg in prep:
        f1 = _filter_response(leg["u_fine"], best["tau"],
                              best["theta"],
                              [t for t, _ in leg["vel_tr"]],
                              leg["t_start"])
        f2 = _filter_response(leg["step_fine"], best["tau"],
                              best["theta"],
                              [t for t, _ in leg["vel_tr"]],
                              leg["t_start"])
        for a, b, (_, vm) in zip(f1, f2, leg["vel_tr"]):
            v_pred.append(best["K"] * a
                          - best["K"] * best["duty0"] * b)
            v_meas.append(vm)
    mean_v = statistics.fmean(v_meas)
    sst_v = sum((v - mean_v) ** 2 for v in v_meas)
    sse_v = sum((a - b) ** 2 for a, b in zip(v_pred, v_meas))
    r2_vel = 1.0 - sse_v / sst_v if sst_v > 0 else 0.0
    if best["tau"] <= TAU_MIN_S * 1.05 or best["tau"] >= TAU_MAX_S * 0.95:
        return {"status": "unidentifiable",
                "reason": "tau on search bound (%.3f s)" % best["tau"]}
    if r2_vel < MIN_R2:
        return {"status": "unidentifiable",
                "reason": "not first-order in velocity: R2=%.3f < %.2f"
                % (r2_vel, MIN_R2),
                "diag": {"tau_s": best["tau"], "theta_s": best["theta"],
                         "K": best["K"], "duty0": best["duty0"],
                         "r2_pos": r2_pos, "r2_vel": r2_vel,
                         "resid_rms": resid_rms,
                         "note": "diagnostic only: best grid point, "
                         "NOT an identified value"}}
    if resid_rms > 0.05 * travel_max:
        return {"status": "unidentifiable",
                "reason": "position residual RMS %.1f > 5%% of travel "
                "%.1f" % (resid_rms, travel_max),
                "diag": {"tau_s": best["tau"], "theta_s": best["theta"],
                         "K": best["K"], "duty0": best["duty0"],
                         "r2_pos": r2_pos, "r2_vel": r2_vel,
                         "resid_rms": resid_rms,
                         "note": "diagnostic only: best grid point, "
                         "NOT an identified value"}}
    return {"status": "ok", "tau_s": best["tau"],
            "theta_s": best["theta"], "K": best["K"],
            "duty0": best["duty0"], "r2_pos": r2_pos,
            "r2_vel": r2_vel, "resid_rms": resid_rms,
            "n": best["n"]}


def fit_driven(legs):
    """Joint first-order fit of seg: legs driven by RECORDED duty.

    Each leg: {"t": [tick s], "u": [duty, along coordinates, >= 0],
    "vel": [(t_s, v_along)], "t0": command tick s, "sign": +1/-1}.
    The plant model is v = K*(u(t-theta) - duty0) passed through
    1/(tau*s+1); (tau, theta) are gridded, (K, K*duty0) solved by
    joint linear least squares across all legs. The velocity series
    is the firmware-style 4-sample windowed velocity, so the fitted
    theta INCLUDES the window's ~150 ms group delay and tau is
    slightly inflated by the window smoothing -- both are the
    loop-relevant values (the speed loop sees the same v_est), and
    both biases are reported with the result, not corrected away.
    Returns {"status": "ok", "tau_s", "theta_s", "K", "duty0",
    "r2", "noise_std", "legs": [...]} or {"status":
    "unidentifiable", "reason": ...}.
    """
    if not legs:
        return {"status": "unidentifiable", "reason": "no legs"}
    # Per-leg truncation + noise estimate from pre-step samples.
    prep = []
    noises = []
    for leg in legs:
        vel = _truncate_cruise_end(
            [(t, v) for t, v in leg["vel"] if t >= leg["t0"]])
        if len(vel) < 10:
            return {"status": "unidentifiable",
                    "reason": "leg t0=%.1f: too few post-step samples"
                    % leg["t0"]}
        pre = [v for t, v in leg["vel"] if t < leg["t0"]]
        if len(pre) >= 4:
            noises.append(statistics.pstdev(pre))
        prep.append({**leg, "vel": vel})
    noise = statistics.median(noises) if noises else 0.0
    pooled = sorted(v for leg in prep for _, v in leg["vel"])
    plateau = pooled[int(0.9 * (len(pooled) - 1))]
    if plateau <= 0:
        return {"status": "unidentifiable",
                "reason": "no positive cruise velocity"}
    if noise > 0 and plateau < MIN_SIGNAL_NOISE * noise:
        return {"status": "unidentifiable",
                "reason": "signal drowned by noise: plateau=%.1f, "
                "pre-step noise std=%.1f" % (plateau, noise)}

    # Pre-resample each leg's duty waveform (and the unit deadzone
    # step) onto a fine grid once; the (tau, theta) grid then only
    # re-runs the cheap Euler filter.
    for leg in prep:
        t_start = leg["t0"] - 1.0
        t_end = leg["t"][-1] + 0.5
        leg["t_start"] = t_start
        leg["u_fine"] = _resample_fine(leg["t"], leg["u"],
                                        t_start, t_end)
        leg["step_fine"] = _resample_fine(
            [leg["t0"], leg["t"][-1] + 1.0], [1.0, 1.0], t_start, t_end)

    def evaluate(tau, theta):
        f1_all, f2_all, y_all = [], [], []
        for leg in prep:
            eval_t = [t for t, _ in leg["vel"]]
            f1 = _filter_response(leg["u_fine"], tau, theta,
                                  eval_t, leg["t_start"])
            f2 = _filter_response(leg["step_fine"], tau, theta,
                                  eval_t, leg["t_start"])
            # f2 is the response to a unit step in the ALONG direction;
            # the deadzone term is -K*duty0 * F(1), so use +F(1) as
            # the second column and expect a NEGATIVE coefficient.
            f1_all.extend(f1)
            f2_all.extend(f2)
            y_all.extend(v for _, v in leg["vel"])
        # y ~ K*f1 - C*f2 with C = K*duty0 > 0.
        sol = _ls_2col(f1_all, f2_all, y_all)
        if sol is None:
            return None
        k, neg_c, sse = sol
        c = -neg_c
        if k <= 0 or c <= 0:
            return None
        return {"tau": tau, "theta": theta, "K": k, "duty0": c / k,
                "sse": sse, "n": len(y_all)}

    best = None
    taus = _logspace(TAU_MIN_S, TAU_MAX_S, 25)
    thetas = [i * 0.05 for i in range(int(THETA_MAX_S / 0.05) + 1)]
    for tau in taus:
        for theta in thetas:
            res = evaluate(tau, theta)
            if res is not None and (best is None
                                    or res["sse"] < best["sse"]):
                best = res
    if best is None:
        return {"status": "unidentifiable",
                "reason": "no (tau, theta) with K>0 and duty0>0"}
    for _ in range(2):
        taus = _logspace(max(TAU_MIN_S, best["tau"] * 0.7),
                         min(TAU_MAX_S, best["tau"] * 1.4), 11)
        thetas = [best["theta"] + d for d in
                  (-0.05, -0.025, 0.0, 0.025, 0.05)]
        thetas = [th for th in thetas if 0.0 <= th <= THETA_MAX_S]
        for tau in taus:
            for theta in thetas:
                res = evaluate(tau, theta)
                if res is not None and res["sse"] < best["sse"]:
                    best = res
    y_all = [v for leg in prep for _, v in leg["vel"]]
    mean_y = statistics.fmean(y_all)
    sst = sum((y - mean_y) ** 2 for y in y_all)
    r2 = 1.0 - best["sse"] / sst if sst > 0 else 0.0
    if best["tau"] <= TAU_MIN_S * 1.05 or best["tau"] >= TAU_MAX_S * 0.95:
        return {"status": "unidentifiable",
                "reason": "tau on search bound (%.3f s)" % best["tau"]}
    if r2 < MIN_R2:
        return {"status": "unidentifiable",
                "reason": "not first-order: R2=%.3f < %.2f" % (r2, MIN_R2)}
    return {"status": "ok", "tau_s": best["tau"],
            "theta_s": best["theta"], "K": best["K"],
            "duty0": best["duty0"], "r2": r2, "noise_std": noise,
            "n": best["n"],
            "legs": [{"t0": leg["t0"], "sign": leg["sign"],
                      "n": len(leg["vel"])} for leg in prep]}


def start_delay_ms(times_s, pos, t0, move_counts=3.0):
    """First de-spiked move >= move_counts after t0 (frozen-oracle口径).

    Reference is the last sample at or before t0. Spike (1671) and
    stale-jump (>600 counts in one tick) samples are skipped, never
    counted as motion. Returns delay in ms, or None if no motion.
    """
    ref = None
    for t, p in zip(times_s, pos):
        if t <= t0:
            if p != SPIKE_VALUE:
                ref = p
        else:
            break
    if ref is None:
        return None
    prev = ref
    for t, p in zip(times_s, pos):
        if t <= t0:
            continue
        if p == SPIKE_VALUE or abs(p - prev) > MAX_STEP_COUNTS:
            continue
        prev = p
        if abs(p - ref) >= move_counts:
            return (t - t0) * 1000.0
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("capture", help="relay capture log with BM lines")
    ap.add_argument("--axis", choices=["V", "H", "T"], required=True)
    ap.add_argument("--duty", type=float, required=True,
                    help="constant duty of this step leg")
    ap.add_argument("--t0-s", type=float, required=True,
                    help="step command time, monotonic seconds as in "
                    "the capture file")
    ap.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    args = ap.parse_args(argv)
    text = open(args.capture, encoding="utf-8", errors="replace").read()
    rows = parse_bm_lines(text)
    if not rows:
        print(json.dumps({"status": "unidentifiable",
                          "reason": "no BM rows in capture"}))
        return 1
    ai = AXIS_INDEX[args.axis]
    times = [r["tick_ms"] / 1000.0 for r in rows]
    pos = [r["pos"][ai] for r in rows]
    vel = windowed_velocity(times, pos, window=args.window)
    fit = fit_first_order_step(vel, args.t0_s)
    delay = start_delay_ms(times, pos, args.t0_s)
    fit["start_delay_ms"] = delay
    fit["axis"] = args.axis
    fit["duty"] = args.duty
    fit["n_bm"] = len(rows)
    bms = parse_bms_lines(text)
    if bms:
        fit["bms_last"] = bms[-1]
    print(json.dumps(fit, indent=2, default=str))
    return 0 if fit["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
