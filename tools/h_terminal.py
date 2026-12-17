#!/usr/bin/env python3
"""H terminal approach analyzer (spec Sec.56, Refs #4).

Parses relay captures (mono + line) with BM/FR/GLITCH lines and emits
one record per H terminal approach attempt (each GLITCH CUT H):
direction, rem/age/estimated speed at cut, post-cap/floor/slew duty
(BM outH), PWM-zero BM tick, first/last +-30 band entry, coast
distance, settle err_h, redrive reason, normal/rescue, static-start
vs moving. Aging travel and post-cut coast are reported separately
(single-count decomposition, Sec.56.4).
"""
import json, re, statistics, sys

BM_RE = re.compile(r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
                   r"(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
                   r"(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)")
CUT_RE = re.compile(r"GLITCH CUT H tick=(\d+) rem_along=(-?[\d.]+) "
                    r"v_along=(-?[\d.]+) age=(\d+)")
REDRIVE_RE = re.compile(r"GLITCH REDRIVE H tick=(\d+) rem=(-?[\d.]+) "
                        r"budget=(\d+) (\w+)")
DONE_RE = re.compile(r"GLITCH DONE H tick=(\d+) rem=(-?[\d.]+)")
WARN_RE = re.compile(r"TERMINAL WARN H (\S+) rem=(-?[\d.]+) tick=(\d+)")


def parse_capture(lines):
    """lines: iterable of (mono, text) or raw capture file lines."""
    bm, fr, events = [], [], []
    for item in lines:
        if isinstance(item, tuple):
            mono, text = item
        else:
            parts = item.rstrip("\n").split(" ", 1)
            if len(parts) < 2:
                continue
            try:
                mono = float(parts[0])
            except ValueError:
                continue
            text = parts[1]
        m = BM_RE.search(text)
        if m:
            v = [float(x) for x in m.groups()]
            bm.append({"tick": int(v[0]), "mono": mono,
                       "pos": [v[1], v[5], v[9]], "tgt": [v[2], v[6], v[10]],
                       "out": [v[3], v[7], v[11]]})
            continue
        if text.startswith("FR,"):
            f = text.split(",")
            if len(f) >= 21:
                fr.append({"tick": int(f[1]), "mono": mono,
                           "h_seq": int(f[8]), "h_age_us": int(f[9]),
                           "h_class": int(f[10]), "h_gate": int(f[11]),
                           "volt_cv": int(f[17])})
            continue
        m = CUT_RE.search(text)
        if m:
            events.append({"kind": "cut", "tick": int(m.group(1)),
                           "rem_along": float(m.group(2)),
                           "v_along": float(m.group(3)),
                           "age_ticks": int(m.group(4))})
            continue
        m = REDRIVE_RE.search(text)
        if m:
            events.append({"kind": "redrive", "tick": int(m.group(1)),
                           "rem": float(m.group(2)),
                           "budget": int(m.group(3)),
                           "reason": m.group(4)})
            continue
        m = DONE_RE.search(text)
        if m:
            events.append({"kind": "done", "tick": int(m.group(1)),
                           "rem": float(m.group(2))})
            continue
        m = WARN_RE.search(text)
        if m:
            events.append({"kind": "warn", "tick": int(m.group(3)),
                           "rem": float(m.group(2)), "reason": m.group(1)})
    bm.sort(key=lambda r: r["tick"])
    fr.sort(key=lambda r: r["tick"])
    events.sort(key=lambda r: r["tick"])
    return {"bm": bm, "fr": fr, "events": events}


def _bm_at(bm, tick):
    best = None
    for r in bm:
        if r["tick"] <= tick:
            best = r
        else:
            break
    return best if best is not None else (bm[0] if bm else None)


def _speed_at(bm, tick, window_ms=300):
    a = _bm_at(bm, tick - window_ms)
    b = _bm_at(bm, tick)
    if not a or not b or b["tick"] <= a["tick"]:
        return None
    return (b["pos"][1] - a["pos"][1]) / ((b["tick"] - a["tick"]) / 1000.0)


def approaches(cap):
    bm, fr, events = cap["bm"], cap["fr"], cap["events"]
    rows = []
    last_redrive = None
    prev_event_tick = None
    for idx, ev in enumerate(events):
        if ev["kind"] == "redrive":
            last_redrive = ev
            continue
        if ev["kind"] in ("done", "warn"):
            prev_event_tick = ev["tick"]
            continue
        if ev["kind"] != "cut":
            continue
        cut_tick = ev["tick"]
        at_cut = _bm_at(bm, cut_tick)
        if at_cut is None:
            continue
        target = at_cut["tgt"][1]
        # direction: duty sign in the 1 s before cut, else rem sign
        duties = [r["out"][1] for r in bm
                  if cut_tick - 1000 <= r["tick"] <= cut_tick and r["out"][1] != 0]
        if duties:
            direction = 1 if statistics.median(duties) > 0 else -1
        else:
            direction = 1 if target >= at_cut["pos"][1] else -1
        # settle: next done/warn/redrive after cut, else +3 s
        settle_tick, settle_kind = cut_tick + 3000, "timeout"
        for e2 in events[idx + 1:]:
            if e2["kind"] in ("done", "warn", "redrive", "cut"):
                settle_tick, settle_kind = e2["tick"], e2["kind"]
                break
        settle_bm = _bm_at(bm, settle_tick)
        # approach window: from zone entry (rem<=1400) or last redrive
        win_start = last_redrive["tick"] if last_redrive else cut_tick - 15000
        if prev_event_tick and prev_event_tick > win_start:
            win_start = prev_event_tick
        window = [r for r in bm if win_start <= r["tick"] <= settle_tick]
        # entry speeds at rem crossings (along direction)
        entry = {}
        for rem_mark in (500, 200, 100):
            spd = None
            for r in window:
                if r["tick"] > cut_tick:
                    break
                rem_along = (target - r["pos"][1]) * direction
                if rem_along <= rem_mark:
                    s = _speed_at(bm, r["tick"])
                    spd = abs(s) if s is not None else None
                    break
            entry[f"entry_speed_{rem_mark}"] = spd
        # band entries +-30 around target, up to settle
        in_band = [r["tick"] for r in window
                   if abs(r["pos"][1] - target) <= 30]
        first_band = in_band[0] if in_band else None
        last_band = None
        if in_band:
            # start of final continuous in-band run (BM 100 ms quantum)
            run_start = in_band[-1]
            ticks = [r["tick"] for r in window]
            band_set = set(in_band)
            for t in reversed(ticks):
                if t in band_set:
                    run_start = t
                elif t < in_band[-1]:
                    break
            last_band = run_start
        pwm_zero = next((r["tick"] for r in bm
                         if r["tick"] >= cut_tick and r["out"][1] == 0), None)
        fr_at = None
        for r in fr:
            if r["tick"] <= cut_tick:
                fr_at = r
            else:
                break
        age_ms = fr_at["h_age_us"] / 1000.0 if fr_at else None
        start_speed = _speed_at(bm, win_start + 300) if window else None
        rescue = bool(last_redrive and
                      (prev_event_tick is None or
                       last_redrive["tick"] >= prev_event_tick))
        rows.append({
            "cut_tick": cut_tick, "dir": direction, "target_h": target,
            "cut_rem_along": ev["rem_along"], "cut_v_along": ev["v_along"],
            "age_ticks": ev["age_ticks"], "age_ms_at_cut": age_ms,
            "h_seq_at_cut": fr_at["h_seq"] if fr_at else None,
            "pos_h_at_cut_bm": at_cut["pos"][1],
            "duty_median_pre_cut": (statistics.median(duties)
                                    if duties else None),
            "duty_last_pre_cut": duties[-1] if duties else None,
            "pwm_zero_tick": pwm_zero,
            "pwm_zero_delay_ms": (pwm_zero - cut_tick
                                  if pwm_zero is not None else None),
            "first_band_tick": first_band, "last_band_tick": last_band,
            "settle_tick": settle_tick, "settle_kind": settle_kind,
            "settle_pos_h": settle_bm["pos"][1] if settle_bm else None,
            "err_h": (settle_bm["pos"][1] - target) if settle_bm else None,
            "coast_counts": ((settle_bm["pos"][1] - at_cut["pos"][1])
                             * direction if settle_bm else None),
            "aging_travel_est": (ev["v_along"] * age_ms / 1000.0
                                 if age_ms is not None else None),
            "rescue": rescue,
            "redrive_reason": last_redrive["reason"] if rescue else None,
            "static_start": bool(start_speed is not None
                                 and abs(start_speed) < 50),
            **entry,
        })
        last_redrive = None
    return rows


def _stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return {"n": 0}
    vals.sort()
    return {"n": len(vals), "median": statistics.median(vals),
            "p90": vals[min(len(vals) - 1, int(0.9 * len(vals)))],
            "max": vals[-1], "min": vals[0]}


def summarize(rows):
    groups = {}
    for r in rows:
        key = ("pos" if r["dir"] > 0 else "neg") + \
              ("_rescue" if r["rescue"] else "_normal")
        groups.setdefault(key, []).append(r)
    out = {"n": len(rows), "groups": {}}
    for key, rs in sorted(groups.items()):
        out["groups"][key] = {
            "n": len(rs),
            "err_h": _stats([r["err_h"] for r in rs]),
            "abs_err_h": _stats([abs(r["err_h"]) for r in rs
                                 if r["err_h"] is not None]),
            "exceed30": sum(1 for r in rs
                            if r["err_h"] is not None and abs(r["err_h"]) > 30),
            "cut_v": _stats([r["cut_v_along"] for r in rs]),
            "age_ms": _stats([r["age_ms_at_cut"] for r in rs]),
            "coast": _stats([r["coast_counts"] for r in rs]),
            "entry500": _stats([r["entry_speed_500"] for r in rs]),
        }
    return out


if __name__ == "__main__":
    all_rows = []
    for path in sys.argv[1:]:
        with open(path) as fh:
            cap = parse_capture(fh.readlines())
        for r in approaches(cap):
            r["capture"] = path
            all_rows.append(r)
    print(json.dumps({"approaches": all_rows,
                      "summary": summarize(all_rows)}, indent=1))
