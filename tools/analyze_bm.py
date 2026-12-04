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
              "finishes": fins, "pauses": pauses, "stale": stale, "stats": stats}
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

if __name__ == "__main__":
    main()
