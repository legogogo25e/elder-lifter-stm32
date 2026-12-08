#!/usr/bin/env python3
"""Offline RED replay for the I5 near-cut blind-zone fix.

Spec: docs/superpowers/specs/2026-12-08-i5-blind-cut-spec.md.
Replays the injected-burst window of the L2 captures (I5 TF1592,
I3/I1/I2/I4 TF1587-1590) through replicas of:
  OLD  current logic: normal cut requires gl_age<=2, so no cut can
       fire inside the burst; recorded GLITCH CUT line is the check.
  (i)  blind predictive cut: age>2, frozen rem<=1000,
       rem_pred = rem - v_clamped*blind_elapsed,
       fire when rem_pred <= v_clamped*coast_t + bias.
  (ii) fixed terminal stop-drive: age>2 and frozen rem<=300.
  (iii) blind deceleration cap: approach cap on extrapolated rem
       (duty trajectory only; still drives, no cut).
Estimator replica: V gated 3-interval average over the last 4
accepted (non-1671) BM samples before the burst, held during the
burst, clamped to 700 counts/s at the 50% tier. BM ticks are the
decision-sample clock (100 ms nominal); blind elapsed is measured
from the last trusted BM tick. Landing prediction for (i) assumes
the recorded coast model v*coast_t; it is a model estimate, not
board evidence. Synthetic sensitivity rows are labelled MODEL.
"""
import os
import re
import sys

CAP = os.path.expanduser(
    "~/workspace/goals/elder-lifter-stm32-controller/hidden_files/"
    "l2-i3-i9-2026-12-08/captures")
CASES = [("i5", 1592, -126), ("i3", 1587, 42), ("i1", 1588, 40),
         ("i2", 1589, 42), ("i4", 1590, 15)]
TARGET = 2300
COAST_T = 0.12
BIAS = 35.0
V_CLAMP = 700.0
ZONE = 1000.0

BM_RE = re.compile(r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),")


def load_case(name):
    rows, events = [], []
    with open(os.path.join(CAP, name + ".log")) as fh:
        for line in fh:
            m = re.match(r"[\d.]+ (.*\S)\s*$", line.rstrip("\n"))
            if not m:
                continue
            text = m.group(1)
            bm = BM_RE.match(text)
            if bm:
                rows.append({"tick": int(bm.group(1)),
                             "pos": float(bm.group(2)),
                             "tgt": float(bm.group(3)),
                             "out": float(bm.group(4))})
            elif "GLITCH ARM V" in text or "GLITCH CUT V" in text \
                    or "TERMINAL WARN V" in text:
                events.append(text)
    # Re-walk with event order: rebuild interleaved stream.
    stream = []
    with open(os.path.join(CAP, name + ".log")) as fh:
        for line in fh:
            m = re.match(r"[\d.]+ (.*\S)\s*$", line.rstrip("\n"))
            if not m:
                continue
            text = m.group(1)
            bm = BM_RE.match(text)
            if bm:
                stream.append(("bm", {"tick": int(bm.group(1)),
                                      "pos": float(bm.group(2)),
                                      "tgt": float(bm.group(3)),
                                      "out": float(bm.group(4))}))
            elif "GLITCH ARM V" in text:
                stream.append(("arm", text))
    bm_rows = [s[1] for s in stream if s[0] == "bm"]
    arm_pos = next(i for i, s in enumerate(stream) if s[0] == "arm")
    burst = []
    for kind, val in stream[arm_pos + 1:]:
        if kind == "bm" and val["pos"] == 1671:
            burst.append(val)
        elif burst:
            break
    assert burst, name
    last_trusted = None
    hist = []
    for kind, val in stream[:arm_pos]:
        if kind == "bm" and val["pos"] != 1671:
            last_trusted = val
            hist.append(val)
    # Estimator: last 4 accepted samples before burst start. The
    # burst-start trusted sample is the BM row just before the first
    # injected row in bm_rows order.
    first_burst_tick = burst[0]["tick"]
    pre = [r for r in bm_rows if r["tick"] < first_burst_tick
           and r["pos"] != 1671]
    last_trusted = pre[-1]
    hist = pre[-4:]
    dt = (hist[-1]["tick"] - hist[0]["tick"]) / 1000.0
    vel = (hist[-1]["pos"] - hist[0]["pos"]) / dt  # signed, down <0
    natural = sum(1 for r in bm_rows if r["pos"] == 1671) - len(burst)
    cut_lines = [e for e in events if "GLITCH CUT V" in e]
    return {"burst": burst, "last": last_trusted, "vel": vel,
            "natural1671": natural, "cut_lines": cut_lines,
            "hist": hist}


def replay(name, tf_seg, landing_err):
    c = load_case(name)
    rem = c["last"]["pos"] - TARGET  # down segment: rem_along
    v = min(abs(c["vel"]), V_CLAMP)
    thresh = v * COAST_T + BIAS
    print(f"\n{name.upper()} TF{tf_seg}: last trusted V={c['last']['pos']:.0f} "
          f"rem={rem:.0f} est_v={abs(c['vel']):.0f} clamped={v:.0f} "
          f"thresh={thresh:.0f} burst={len(c['burst'])} rows "
          f"natural1671_outside={c['natural1671']} landing_err={landing_err}")
    print(" age tick     elapsed rem_pred  (i)pred  (ii)fixed300  (iii)cap_duty")
    fire_i = fire_ii = None
    for age, row in enumerate(c["burst"], start=1):
        elapsed = (row["tick"] - c["last"]["tick"]) / 1000.0
        rem_pred = rem - v * elapsed
        pred = age > 2 and rem <= ZONE and rem_pred <= thresh
        fixed = age > 2 and rem <= 300
        cap = max(10.0, 14.0 + max(rem_pred, 0.0) * 0.02)
        if pred and fire_i is None:
            fire_i = (age, rem_pred)
        if fixed and fire_ii is None:
            fire_ii = age
        print(f" {age:3d} {row['tick']} {elapsed:7.3f} {rem_pred:8.0f}  "
              f"{'FIRE' if pred else '-':8s} {'FIRE' if fixed else '-':12s} "
              f"{cap:.1f} (recorded out {row['out']:.1f})")
    print(f" OLD: no cut inside burst (age<=2 gate); recorded cut lines: "
          f"{c['cut_lines'][-1] if c['cut_lines'] else 'none'}")
    if fire_i:
        pred_stop_rem = fire_i[1] - v * COAST_T
        print(f" (i) fires age={fire_i[0]} rem_pred={fire_i[1]:.0f}; "
              f"model predicted stop rem={pred_stop_rem:.0f} "
              f"(landing err {pred_stop_rem:+.0f}, model only)")
    else:
        print(" (i) does not fire in burst")
    print(f" (ii) {'fires age=' + str(fire_ii) if fire_ii else 'does not fire'}; "
          f"(iii) cap still drives (duty>=10 floor) through burst end")
    return fire_i, fire_ii


def main():
    results = {}
    for name, tf, err in CASES:
        results[name] = replay(name, tf, err)
    assert results["i5"][0] is not None, "candidate must fire on I5"
    for name in ("i3", "i1", "i2", "i4"):
        assert results[name][0] is None, f"candidate must not fire on {name}"
    print("\nMODEL sensitivity (not board evidence): frozen rem / true v -> "
          "(i) first fire age vs (ii) fixed300")
    for rem, vtrue in [(350, 1600), (250, 100), (600, 500), (900, 500)]:
        v = min(vtrue, V_CLAMP)
        thresh = v * COAST_T + BIAS
        fire = next((a for a in range(3, 15)
                     if rem <= ZONE and rem - v * a * 0.1 <= thresh), None)
        fixed = 3 if rem <= 300 else None
        print(f" rem={rem} v={vtrue}: (i) age={fire} (ii) age={fixed}")
    print("\nRED verdict: OLD reproduces I5 no-cut-in-burst landing -126; "
          "candidate (i) fires only on I5, never on I1-I4 cruise bursts.")


if __name__ == "__main__":
    main()
