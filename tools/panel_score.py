#!/usr/bin/env python3
"""Whole-trajectory repeat scoring (frozen oracle 2026-12-04) + SCORE cross-check.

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
BM_RE = re.compile(r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)")
SET_RE = re.compile(r"set target ver:(-?\d+), hor:(-?\d+), tilt:(-?\d+)")
FIN_RE = re.compile(r"FinishMotion Encoder Data: ver:(-?\d+), hor:(-?\d+), tilt:(-?\d+)")
REACH_UP_RE = re.compile(r"repeat move up waypoint(\d+) reach")
REACH_DN_RE = re.compile(r"repeat move down waypoint(\d+) reach")
SCORE_RE = re.compile(r"SCORE,seg=(-?\d+),tgt=(-?\d+)/(-?\d+)/(-?\d+),v_delay=(-?\d+),v_cv=(-?\d+),v_jerk=(-?\d+),v_pauses=(-?\d+),v_pause_ms=(-?\d+),v_n=(-?\d+),err=(-?\d+)/(-?\d+)/(-?\d+),settle=(-?\d+)/(-?\d+)/(-?\d+),spread=(-?\d+),fin_err=(-?\d+)/(-?\d+)/(-?\d+),settled=([01])([01])([01]),glitch=(-?\d+)")

def clamp(t):
    return [min(max(t[i], LO[i]), HI[i]) for i in range(3)]

def load(path):
    rows, events, scores = [], [], []
    bad = 0
    build = False
    for line in open(path, encoding="utf-8", errors="replace"):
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
                           "settled": g[20:23], "glitch": g[23], "up": up})
            continue
        m = BM_RE.search(text)
        if m:
            v = [float(x) for x in m.groups()]
            rows.append({"tick": int(v[0]), "up": up,
                         "pos": [v[1], v[5], v[9]], "tgt": [v[2], v[6], v[10]],
                         "out": [v[3], v[7], v[11]], "err": [v[4], v[8], v[12]]})
            continue
        events.append({"up": up, "type": typ, "text": text})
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
    vals = [rows[i]["pos"][ax] for i in range(i0, i1 + 1)]
    out = list(vals)
    for k in range(1, len(vals) - 1):
        if abs(vals[k-1] - vals[k+1]) <= 5 and abs(vals[k] - vals[k-1]) > 50:
            out[k] = vals[k-1]
    return out

def settle(rows, i0, i1, ax):
    # Frozen definition (analyze_bm): first time position stays within
    # +-2 counts of the segment-final position for >= 500 ms.
    vals = despiked(rows, i0, i1, ax)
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
    out = {"run": name, "bm_rows": len(rows), "bad_json_lines": bad,
           "build_line": build, "score_lines": len(scores)}
    mono = all(rows[i]["tick"] >= rows[i-1]["tick"] for i in range(1, len(rows)))
    out["tick_monotonic"] = mono

    segs = []
    for e in events:
        m = SET_RE.search(e["text"])
        if m:
            tgt = [int(m.group(1)), int(m.group(2)), int(m.group(3))]
            segs.append({"set_up": e["up"], "cmd": tgt, "eff": clamp(tgt)})
    fins = []
    for e in events:
        m = FIN_RE.search(e["text"])
        if m:
            fins.append({"up": e["up"], "pos": [float(m.group(1)), float(m.group(2)), float(m.group(3))]})
    for si, s in enumerate(segs):
        start_up = s["set_up"]
        end_up = segs[si+1]["set_up"] if si + 1 < len(segs) else None
        idx = [i for i, r in enumerate(rows) if r["up"] is not None and r["up"] >= start_up and (end_up is None or r["up"] < end_up)]
        s["i0"] = idx[0] if idx else None
        s["i1"] = idx[-1] if idx else None
        s["fin"] = next((f for f in fins if f["up"] >= start_up and (end_up is None or f["up"] < end_up)), None)

    for f in fins:
        f["glitch_axes"] = []
        before = row_at_uptime(rows, f["up"])
        after = next((r for r in rows if r["up"] is not None and r["up"] > f["up"] and r["up"] - f["up"] <= 1000), None)
        if before and after:
            for a in range(3):
                if (abs(before["pos"][a] - after["pos"][a]) <= 50
                        and abs(f["pos"][a] - before["pos"][a]) > 50
                        and abs(f["pos"][a] - after["pos"][a]) > 50):
                    f["glitch_axes"].append(a)
                    f["pos"][a] = before["pos"][a]
                elif a == 0 and f["pos"][a] == 1671 and abs(after["pos"][a] - 1671) > 50:
                    f["glitch_axes"].append(a)
                    f["pos"][a] = after["pos"][a]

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

    seg_reports = []
    for si, s in enumerate(segs):
        if s["i0"] is None:
            seg_reports.append({"seg": si, "cmd": s["cmd"], "error": "no BM rows"})
            continue
        i0, i1 = s["i0"], s["i1"]
        start_pos = rows[i0]["pos"]
        planned = [abs(s["eff"][a] - start_pos[a]) for a in range(3)]
        traveled = [planned[a] >= 5 * TOL[a] for a in range(3)]
        rep = {"seg": si, "cmd": s["cmd"], "eff": s["eff"],
               "start_tick": rows[i0]["tick"], "planned": planned,
               "traveled": traveled,
               "fin_pos": s["fin"]["pos"] if s["fin"] else None}
        settles = []
        for a in range(3):
            si_idx, spos = settle(rows, i0, i1, a)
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
        if s["fin"]:
            rep["fin_glitch_axes"] = s["fin"].get("glitch_axes", [])
            rep["fin_err_eff"] = [s["fin"]["pos"][a] - s["eff"][a] for a in range(3)]
            rep["coast_after_fin"] = [(settles[a]["settle_pos"] - s["fin"]["pos"][a]) if settles[a]["settle_pos"] is not None else None for a in range(3)]
        if planned[0] >= TOL[0]:
            vdelay = None
            for i in range(i0, i1 + 1):
                if abs(rows[i]["pos"][0] - start_pos[0]) >= 3:
                    vdelay = rows[i]["tick"] - rows[i0]["tick"]
                    break
            rep["v_start_delay_ms"] = vdelay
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
        if si < len(v_per_seg):
            rep["v_seg_smoothness"] = v_per_seg[si]
        seg_reports.append(rep)
    out["segments"] = seg_reports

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

    # SCORE cross-check (host authoritative)
    mismatches = []
    for si, sc in enumerate(scores):
        if si >= len(seg_reports) or "settles" not in seg_reports[si]:
            mismatches.append({"seg": si, "field": "segment", "score": "present", "host": "missing"})
            continue
        rep = seg_reports[si]
        for a in range(3):
            host_err = rep["settles"][a]["err_eff"]
            if host_err is not None and abs(sc["err"][a] - host_err) > 3:
                mismatches.append({"seg": si, "field": f"err[{a}]", "score": sc["err"][a], "host": host_err})
        host_spread = rep.get("settle_spread_traveled_ms")
        if host_spread is not None and sc["spread"] >= 0 and abs(sc["spread"] - host_spread) > 200:
            mismatches.append({"seg": si, "field": "spread", "score": sc["spread"], "host": host_spread})
        host_delay = rep.get("v_start_delay_ms")
        if host_delay is not None and sc["v_delay"] >= 0 and abs(sc["v_delay"] - host_delay) > 200:
            mismatches.append({"seg": si, "field": "v_delay", "score": sc["v_delay"], "host": host_delay})
        vsm = rep.get("v_seg_smoothness", {})
        host_cv = vsm.get("vel_cv")
        if host_cv is not None and abs(sc["v_cv"] - host_cv) > 0.02:
            mismatches.append({"seg": si, "field": "v_cv", "score": sc["v_cv"], "host": host_cv})
        host_jerk = vsm.get("jerk_rms")
        if host_jerk and abs(sc["v_jerk"] - host_jerk) > 0.1 * host_jerk:
            mismatches.append({"seg": si, "field": "v_jerk", "score": sc["v_jerk"], "host": host_jerk})
        host_pauses = vsm.get("pause_count")
        if host_pauses is not None and sc["v_pauses"] != host_pauses:
            mismatches.append({"seg": si, "field": "v_pauses", "score": sc["v_pauses"], "host": host_pauses})
    out["score_mismatch"] = mismatches
    out["scores"] = scores

    if as_json:
        print(json.dumps(out, indent=1))
        return
    print(f"# panel_score {name}: valid={out['valid']} BM={out['bm_rows']} SCORE={out['score_lines']} mismatch={len(mismatches)}")
    vs = out["v_smoothness"]
    print(f"V whole: CV={vs['cv_normalized']} jerk={vs['jerk_rms']} pauses={vs['pause_count']} ({vs['pause_total_ms']}ms, longest {vs['pause_longest_ms']}ms)")
    print("| seg | eff target | settle err V/H/T | spread | v_delay |")
    print("|---|---|---|---|---|")
    for rep in seg_reports:
        if "settles" not in rep:
            print(f"| {rep['seg']} | {rep['cmd']} | no BM rows | | |")
            continue
        errs = "/".join(str(int(st["err_eff"])) if st["err_eff"] is not None else "?" for st in rep["settles"])
        print(f"| {rep['seg']} | {rep['eff']} | {errs} | {rep['settle_spread_traveled_ms']} | {rep.get('v_start_delay_ms')} |")
    if mismatches:
        print("SCORE mismatches:", json.dumps(mismatches))

if __name__ == "__main__":
    main()
