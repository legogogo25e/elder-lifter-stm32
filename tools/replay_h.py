#!/usr/bin/env python3
"""RED replay: H terminal landing (spec 2026-12-08-h-landing-fix).

Parses relay captures from three panel rounds (seg40 relay-first recon,
TF1560 terminal-degraded panel, TF1567 tilt-landing panel), extracts
H terminal approaches, reproduces the current cut rule
(rem_along <= v_raw*0.70+20 and v_raw<=220, v_raw = single-tick diff)
and evaluates a2 options (i) predictive cut with gated multi-tick
velocity, (ii) relaxed v gate, (iv) bias change on the recorded
trajectory. Option (iii) approach-cap change alters the trajectory
itself and cannot be replayed offline; it needs board calibration.

Usage: replay_h.py [capture paths...]  (defaults to the three rounds)
"""
import json
import re
import sys

BM_RE = re.compile(
    r"BM,(\d+),([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+),"
    r"([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+),([\d.-]+)")

DEFAULTS = [
    ("seg40", "/home/hatch/workspace/goals/elder-lifter-stm32-controller/"
              "hidden_files/relay-stage1-prep/recon-panel-relayfirst-1.log"),
    ("TF1560", "/home/hatch/workspace/goals/elder-lifter-stm32-controller/"
               "hidden_files/terminal-degraded-2026-12-08/captures/panel.log"),
    ("TF1567", "/home/hatch/workspace/goals/elder-lifter-stm32-controller/"
               "hidden_files/tilt-landing-2026-12-08/captures/panel3.log"),
]


def parse_bm(path):
    rows = []
    for line in open(path, errors="replace"):
        m = BM_RE.search(line)
        if m:
            v = [float(x) for x in m.groups()]
            rows.append({"tick": v[0], "h": v[5], "htgt": v[6], "hout": v[7]})
    return rows


def segments(rows):
    segs, seg, cur = [], [], None
    for r in rows:
        if cur is None or r["htgt"] != cur:
            if seg:
                segs.append((cur, seg))
            seg, cur = [], r["htgt"]
        seg.append(r)
    if seg:
        segs.append((cur, seg))
    return segs


def vel_raw(seg, i):
    # firmware: b1_vel = dv*10 per 100 ms tick, |dv|<600 else hold
    if i == 0:
        return 0.0
    dv = seg[i]["h"] - seg[i - 1]["h"]
    return dv * 10.0 if abs(dv) < 600 else vel_raw(seg, i - 1)


def vel_gated(seg, i, intervals=3):
    """3-interval average over gated positions (plateau samples included,
    denominator spans the plateau, same principle as V estimator)."""
    j = max(0, i - intervals)
    dt = (seg[i]["tick"] - seg[j]["tick"]) / 1000.0
    if dt <= 0.01:
        return 0.0
    return (seg[i]["h"] - seg[j]["h"]) / dt


def first_cut(seg, tgt, rule):
    """Return index where rule fires while hout nonzero, else None."""
    direction = 1 if tgt >= seg[0]["h"] else -1
    seen_nonzero = False
    for i, r in enumerate(seg):
        if r["hout"] != 0:
            seen_nonzero = True
        if not seen_nonzero:
            continue
        rem_along = (tgt - r["h"]) * direction
        if rule(seg, i, rem_along, direction):
            return i
    return None


RULES = {
    "current(v<=220,coast0.70,bias20,raw)":
        lambda seg, i, rem, d: (v := vel_raw(seg, i) * d) >= 0
        and v <= 220 and rem <= v * 0.70 + 20,
    "(ii) vgate400":
        lambda seg, i, rem, d: (v := vel_raw(seg, i) * d) >= 0
        and v <= 400 and rem <= v * 0.70 + 20,
    "(iv) bias60":
        lambda seg, i, rem, d: (v := vel_raw(seg, i) * d) >= 0
        and v <= 220 and rem <= v * 0.70 + 60,
    "(i) predictive gated coast0.12 bias15 nogate":
        lambda seg, i, rem, d: (v := max(vel_gated(seg, i) * d, 0.0))
        and rem <= v * 0.12 + 15,
    "(i) predictive gated coast0.20 bias15 nogate":
        lambda seg, i, rem, d: (v := max(vel_gated(seg, i) * d, 0.0))
        and rem <= v * 0.20 + 15,
}


def main():
    paths = [(f"arg{n}", p) for n, p in enumerate(sys.argv[1:])] or DEFAULTS
    out = []
    for name, path in paths:
        rows = parse_bm(path)
        for tgt, seg in segments(rows):
            if tgt not in (0.0, 5403.0, 6023.0):
                continue
            if max(abs(r["hout"]) for r in seg) == 0:
                continue
            if abs(seg[-1]["h"] - seg[0]["h"]) < 1000:
                continue  # not a traveled H approach
            direction = 1 if tgt >= seg[0]["h"] else -1
            nz = [i for i, r in enumerate(seg) if r["hout"] != 0]
            last_nz = seg[nz[-1]]
            settle = seg[-1]["h"]
            rec = {
                "round": name, "tgt": tgt, "dir": direction,
                "start_h": seg[0]["h"], "settle_h": settle,
                "err": settle - tgt,
                "last_nonzero_h": last_nz["h"],
                "last_nonzero_rem_along": (tgt - last_nz["h"]) * direction,
                "last_nonzero_hout": last_nz["hout"],
                "coast_after_last_nonzero": (settle - last_nz["h"]) * direction,
                "rules": {},
            }
            for rname, rule in RULES.items():
                idx = first_cut(seg, tgt, rule)
                if idx is None:
                    rec["rules"][rname] = None
                else:
                    r = seg[idx]
                    rec["rules"][rname] = {
                        "tick": r["tick"], "h": r["h"],
                        "rem_along": (tgt - r["h"]) * direction,
                        "hout": r["hout"],
                        "v_gated_along": round(vel_gated(seg, idx) * direction, 1),
                    }
            out.append(rec)
    print(json.dumps(out, indent=1))
    pos = [r for r in out if r["dir"] > 0]
    neg = [r for r in out if r["dir"] < 0]
    print(f"# H+ approaches n={len(pos)} errs={[r['err'] for r in pos]}")
    print(f"# H- approaches n={len(neg)} errs={[r['err'] for r in neg]}")
    bad = [r for r in out if abs(r["err"]) > 30]
    print(f"# RED: {len(bad)}/{len(out)} approaches outside +/-30")


if __name__ == "__main__":
    main()
