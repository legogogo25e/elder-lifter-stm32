#!/usr/bin/env python3
"""Chi spread lead replay (2026-12-09, Refs #4).

Offline analysis of Batch 2b relay captures (hidden_files
batch2b-2026-12-09/captures/*.log; PHASE plan + SCORE settle rows
extracted verbatim into ROWS below). Question: why does the panel
A/B-calibrated fixed lead trim (leadH up +650 / down +1950 ms on
top of the cap-approach model) leave Chi spread 2844/2654/4346 ms
up while panel spread is 294-750 ms?

Finding: terminal cap/cut are only eligible in the final leg
(ph_terminal_eligible). The cap-approach delay therefore scales
with zone_eff = min(cap zone, terminal-leg distance), not the
full zone. Panel H terminal legs are 5403/6023 counts (full
1400 zone, H settle offset ~+2900..+3400 ms vs its reference);
Chi up H terminal leg is 0 (last nonzero leg -3, offset ~0 ms),
so the fixed trim over-leads H by ~2.8-4.3 s. Chi down H
terminal leg is 4568 (full zone, offset like panel). The same
mechanism applies to V (panel down terminal leg 164, Chi down
1: no cap slowing, V settles early) and T.

New lead (firmware ph_plan_compute): lead_i = off_i - off_V with
off_i a generic function of terminal-leg direction, terminal-leg
distance, whole-axis path length, axis reference speed and speed
tier -- no per-trajectory constants, no trajectory-name branch:
  V/H: P-lag term (feedforward vs fitted duty->speed affine,
       saturated at the P clamp, transient-scaled by path) plus
       cap-zone traversal integral over zone_eff with the fitted
       speed model, minus zone_eff/v_ref, plus const + c*path.
  T:   regression on direction, vT, terminal-leg distance, path
       (T stick-slip/ahead-wait does not follow the cap integral;
       fitted RMSE ~300 ms, disclosed).
Coefficients fitted on the 14 clean phase runs below (panel
F/G/H, Chi 50/30/100, Small 50; small-down T settle is bogus
(settle=24, T not traveled) and excluded from the T fit).
Lead is solved iteratively in the plan (lead changes axis speeds
which change offsets; damped 0.6, model input speeds clamped to
the fitted range, lead clamped, T axis speed soft-capped at
50 counts/s by extending the phase; T planning cap stays 80).
"""
import math

TRAJ = {
    "panelUp": ((1878, 6023, 154),
                [(2042, 0, 224), (3391, 0, 369), (8022, 0, 369),
                 (13958, 5403, 261)]),
    "panelDn": ((13958, 5403, 261),
                [(8022, 0, 369), (3391, 0, 369), (2042, 0, 224),
                 (1878, 6023, 154)]),
    "chiUp": ((89, 4594, 128),
              [(88, 26, 128), (863, 23, 336), (4010, 23, 336)]),
    "chiDn": ((4010, 23, 336),
              [(863, 23, 336), (88, 26, 128), (89, 4594, 128)]),
    "smallUp": ((500, 1000, 200), [(1500, 2000, 260), (3000, 500, 180)]),
    "smallDn": ((3000, 500, 180), [(1500, 2000, 260), (500, 1000, 200)]),
}
# name, traj, pct, t_phase, leadH, leadT, settle V/H/T (SCORE ms)
ROWS = [
    ("panelF-up", "panelUp", 50, 14886, 2180, 197, (15804, 16098, 15348)),
    ("panelF-dn", "panelDn", 50, 16018, 3297, -270, (15588, 15588, 15988)),
    ("panelG-up", "panelUp", 50, 14881, 2180, 190, (15805, 16099, 15999)),
    ("panelG-dn", "panelDn", 50, 16012, 3297, -267, (15587, 15786, 15886)),
    ("panelH-up", "panelUp", 50, 14884, 2180, 192, (15898, 15598, 15698)),
    ("panelH-dn", "panelDn", 50, 15986, 3295, -265, (15487, 15487, 15995)),
    ("chi50-up", "chiUp", 50, 7261, 2191, 307, (7888, 5044, 7688)),
    ("chi50-dn", "chiDn", 50, 8532, 3427, -28, (7827, 7727, 8778)),
    ("chi30-up", "chiUp", 30, 9632, 1333, 227, (10795, 8141, 9248)),
    ("chi30-dn", "chiDn", 30, 10824, 2471, -213, (9637, 10087, 11088)),
    ("chi100-up", "chiUp", 100, 6204, 3515, 1114, (7167, 2821, 5314)),
    ("chi100-dn", "chiDn", 100, 7536, 4834, 749, (6999, 7090, 7644)),
    ("small-up", "smallUp", 50, 4948, 2160, 521, (6092, 6386, 6486)),
    ("small-dn", "smallDn", 50, 6127, 3331, 45, (5375, 6576, 24)),
]
TOL = (100, 30, 20)
# (axis, dir) -> alpha (counts/s per duty), duty0, const ms, c_path ms/count
COEF = {(0, -1): (20, 3, -2131, -0.0039), (0, 1): (24, 6, -124, -0.0326),
        (1, -1): (40, 13, 95, 0.0234), (1, 1): (22, 7, -73, 0.0486)}


def feats(traj):
    start, wps = TRAJ[traj]
    path, legs, prev = [0, 0, 0], [], list(start)
    for w in wps:
        leg = [w[i] - prev[i] for i in range(3)]
        legs.append(leg)
        for i in range(3):
            path[i] += abs(leg[i])
        prev = list(w)
    dirs = [next((1 if L[i] > 0 else -1) for L in reversed(legs)
                 if abs(L[i]) > TOL[i]) for i in range(3)]
    return path, legs[-1], dirs


def cap_params(axis, dirn, pct):
    if axis == 0:
        scale = min(2, max(0.6, pct / 50))
        cs = 1 + (scale - 1) * 0.5 if dirn < 0 and scale > 1 else scale
        low, k, zone, floor = (24, 0.03, 900, 16) if dirn > 0 \
            else (14, 0.02, 1800, 10)
        return low * cs, k * cs, zone * scale, floor
    if axis == 1:
        return 13, 0.016, 1400 * min(2, max(1, pct / 50)), 15
    return 30, 0.25, 90, 26


def ff(axis, v):
    return (8 + 0.03 * v, 15 + 0.045 * v, 12 + 0.7 * v)[axis]


KP, PMAX = (0.006, 0.05, 0.05), (6, 10, 10)


def offset(axis, dirn, path, legdist, v, pct):
    """Predicted settle offset vs reference completion, ms."""
    if v <= 0:
        return 0.0
    low, k, zone, floor = cap_params(axis, dirn, pct)
    ze = min(zone, legdist)
    if axis == 2:
        return (1188 - 128 * dirn + 32.1 * v
                + 13.0 * min(legdist, 120) - 8.58 * min(path, 350))
    alpha, duty0, const, cpath = COEF[(axis, dirn)]
    err = (duty0 + v / alpha - ff(axis, v)) / KP[axis]
    err = max(-PMAX[axis] / KP[axis], min(PMAX[axis] / KP[axis], err))
    err *= path / (path + 300)
    vmax = alpha * (ff(axis, v) + PMAX[axis] - duty0)
    dur, rem = 0.0, ze
    while rem > 0:
        duty = max(floor, low + rem * k)
        spd = max(3.0, min(vmax, alpha * max(0.5, duty - duty0)))
        step = min(10.0, rem)
        dur += step / spd
        rem -= step
    return err / v * 1000 + (dur - ze / v) * 1000 + const + cpath * path


def plan(traj, pct):
    """Mirror of firmware ph_plan_compute lead iteration."""
    start, wps = TRAJ[traj]
    path, leg, dirs = feats(traj)
    up = wps[-1][0] >= start[0]
    cap = [(780 if pct <= 30 else 2700 if pct >= 100 else 1400) if up
           else (1100 if pct <= 30 else 2900 if pct >= 100 else 1600),
           550 if pct <= 30 else 1700 if pct >= 100 else 900, 80]
    need = [abs(wps[-1][0] - start[0]), path[1], path[2]]
    t_raw = max(need[i] / cap[i] * 1000 for i in range(3))
    lead = [0.0, 0.0, 0.0]
    t_phase = axis = v = offs = None
    for _ in range(12):
        extend = max([0.0, path[2] / 50 * 1000 - t_raw] +
                     [lead[i] - (t_raw - need[i] / cap[i] * 1000)
                      for i in (1, 2)])
        t_phase = t_raw + extend
        axis = [t_phase, t_phase - lead[1], t_phase - lead[2]]
        v = [path[i] / (axis[i] / 1000) for i in range(3)]
        vc = [min(1200, max(350, v[0])), min(1750, max(400, v[1])),
              min(50, max(15, v[2]))]
        offs = [offset(i, dirs[i], path[i], abs(leg[i]), vc[i], pct)
                for i in range(3)]
        new = [0.0, max(-2000, min(5200, offs[1] - offs[0])),
               max(-1700, min(1700, offs[2] - offs[0]))]
        lead = [0.0, lead[1] + 0.6 * (new[1] - lead[1]),
                lead[2] + 0.6 * (new[2] - lead[2])]
    return dict(t_raw=t_raw, t_phase=t_phase, lead=lead, v=v, off=offs)


def main():
    print("== settle offsets and needed lead (capture data) ==")
    err_h, err_t = [], []
    for name, traj, pct, t_phase, lead_h, lead_t, settle in ROWS:
        path, leg, dirs = feats(traj)
        axis = [t_phase, t_phase - lead_h, t_phase - lead_t]
        off = [settle[i] - axis[i] for i in range(3)]
        v = [path[i] / (axis[i] / 1000) for i in range(3)]
        pred = [offset(i, dirs[i], path[i], abs(leg[i]), v[i], pct)
                for i in range(3)]
        need_h, need_t = off[1] - off[0], off[2] - off[0]
        pred_h, pred_t = pred[1] - pred[0], pred[2] - pred[0]
        err_h.append(abs(pred_h - need_h))
        if name != "small-dn":
            err_t.append(abs(pred_t - need_t))
        print(f"{name:11s} leg={leg} off={off} needLeadH={need_h:6d} "
              f"oldLeadH={lead_h:5d} predLeadH={pred_h:7.0f} "
              f"needLeadT={need_t:6d} predLeadT={pred_t:7.0f}")
    print(f"new-formula leadH mean|err|={sum(err_h)/len(err_h):.0f} ms "
          f"max={max(err_h):.0f}; leadT mean|err|="
          f"{sum(err_t)/len(err_t):.0f} ms max={max(err_t):.0f} "
          f"(small-dn T excluded, settle bogus)")
    print("\n== new plans ==")
    for traj, pct in [("panelUp", 50), ("panelDn", 50), ("chiUp", 50),
                      ("chiDn", 50), ("chiUp", 30), ("chiDn", 30),
                      ("chiUp", 100), ("chiDn", 100), ("smallUp", 50),
                      ("smallDn", 50)]:
        p = plan(traj, pct)
        print(f"{traj} {pct}% t_raw={p['t_raw']:.0f} "
              f"t_phase={p['t_phase']:.0f} leadH={p['lead'][1]:.0f} "
              f"leadT={p['lead'][2]:.0f} "
              f"v={[round(x) for x in p['v']]}")


if __name__ == "__main__":
    main()
