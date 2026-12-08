#!/usr/bin/env python3
"""Offline RED replay for the T landing defect (spec 2026-12-08).

Parses a relay capture text file (BM lines + event lines, e.g. the
terminal-degraded panel.txt, TF segment 1560) and reproduces:
  1. T driven intervals (Tout != 0): duration, T travel, target, duty.
  2. Shared H/T approach cap prediction cap=28+rem_along*0.03 vs |Tout|.
  3. Per-tick still-detector simulation on T position during driven
     intervals: |dpos|<=2 per 100 ms tick counts as still, 3 in a row
     triggers redrive; budget 2 then retry-exhausted degraded.
  4. T TERMINAL WARN / REDRIVE event lines as recorded on board.

Usage: replay_tilt.py <capture.txt>
"""
import json
import re
import sys


def parse(path):
    rows, events = [], []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("BM,"):
            parts = line.split(",")[1:]
            if len(parts) >= 13:
                v = [float(x) for x in parts[:13]]
                rows.append({
                    "tick": int(v[0]),
                    "pos": [v[1], v[5], v[9]],
                    "tgt": [v[2], v[6], v[10]],
                    "out": [v[3], v[7], v[11]],
                    "err": [v[4], v[8], v[12]],
                })
        if "TERMINAL WARN T" in line or "GLITCH REDRIVE T" in line:
            events.append(line.strip())
    return rows, events


def driven_intervals(rows, axis=2):
    intervals, start, prev = [], None, None
    for r in rows + [None]:
        driven = r is not None and abs(r["out"][axis]) > 0
        if driven and start is None:
            start = r
        if not driven and start is not None:
            intervals.append((start, prev))
            start = None
        prev = r
    return intervals


def main():
    rows, events = parse(sys.argv[1])
    gaps = [b["tick"] - a["tick"] for a, b in zip(rows, rows[1:])]
    out = {
        "capture": sys.argv[1],
        "bm_rows": len(rows),
        "bm_max_gap_ms": max(gaps) if gaps else None,
        "bm_gaps_gt_200": sum(1 for g in gaps if g > 200),
        "t_events": events,
        "t_driven_intervals": [],
    }
    for start, end in driven_intervals(rows):
        seg = [r for r in rows if start["tick"] <= r["tick"] <= end["tick"]]
        # Cap prediction vs actual |Tout| on driven rows.
        cap_err = []
        for r in seg:
            rem_along = (r["tgt"][2] - r["pos"][2]) * (1 if r["out"][2] > 0 else -1)
            cap = 28.0 + rem_along * 0.03
            cap_err.append(abs(cap - abs(r["out"][2])))
        # Still-detector simulation: |dpos|<=2 per tick -> still++.
        still, triggers, max_still = 0, 0, 0
        for a, b in zip(seg, seg[1:]):
            if abs(b["pos"][2] - a["pos"][2]) <= 2:
                still += 1
            else:
                still = 0
            max_still = max(max_still, still)
            if still >= 3:
                triggers += 1
                still = 0
        dur_s = (end["tick"] - start["tick"]) / 1000.0
        travel = end["pos"][2] - start["pos"][2]
        out["t_driven_intervals"].append({
            "tick_start": start["tick"],
            "tick_end": end["tick"],
            "duration_s": round(dur_s, 3),
            "t_start": start["pos"][2],
            "t_end": end["pos"][2],
            "t_target": end["tgt"][2],
            "travel_counts": travel,
            "speed_counts_s": round(abs(travel) / dur_s, 1) if dur_s else None,
            "out_start": start["out"][2],
            "out_end": end["out"][2],
            "cap_pred_max_err": round(max(cap_err), 2) if cap_err else None,
            "still_triggers_simulated": triggers,
            "still_max_run": max_still,
        })
    json.dump(out, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
