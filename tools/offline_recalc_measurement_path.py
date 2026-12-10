#!/usr/bin/env python3
"""Offline recalculation for the measurement-path plan (stage 0, 2026-12-10).

Reads only existing relay captures / score JSONs / trial tables. No board
access, no code changes to firmware, no TF pull.

Items (plan docs/superpowers/plans/2026-12-10-measurement-path-plan.md §2):
  1. per-axis spread (Chi50 up): all axes / excl. T / excl. V.
  2. innovation-gate (300 counts) rescoring of spread / CV / jerk /
     start delay, with detection / false-rejection audit.
  3. lag-1 autocorrelation of arrival error and start delay.
  4. correlation of arrival error / start delay / V cruise with BMS
     voltage / SOC / charge current and with run order.
  5. std / IQR / bootstrap 95% CI of the primary endpoint (Chi50 up
     arrival-time error); recheck of the spec §5 sigma ~= 185 ms
     assumption and the n=30 detectable effect.
  6. arrival error / start delay vs tick phase (scatter + binned means).

Usage:
  python3 tools/offline_recalc_measurement_path.py [--hidden-root DIR]
      [--out DIR] [--json-out FILE]
  Defaults: hidden root
  ~/workspace/goals/elder-lifter-stm32-controller/hidden_files ;
  gated recon files go to --out (default /tmp/offline-recalc-gated).
  Prints human-readable tables to stdout and writes the full numeric
  result as JSON to --json-out (default <out>/offline_recalc.json).

Definitions (frozen oracle AGENTS.md §3):
  - settle tick: panel_score settle (first time within +-2 counts of the
    segment-final position for >= 500 ms).
  - arrival error of an axis in a leg = settle_tick(axis) -
    mean(settle_tick over traveled axes in that leg).
  - spread = max(settle_tick) - min(settle_tick) over traveled axes.
  - start delay: panel_score v_start_delay_ms (despiked V, >= 3 counts
    from segment start); 0 means the segment opened on a V=1671 glitch
    burst and is excluded from delay statistics (reported, not counted).
  - tick phase = settle_tick mod 100 (100 ms control tick).

Innovation gate (item 2, spec §4.2, 300-count initial threshold):
  per axis, velocity-aware prediction pred = g + v_est * dt_ticks, where
  g is the last accepted value, v_est the median of the last <=3 accepted
  per-100-ms deltas clamped to +-150 counts/tick, dt_ticks the elapsed
  BM ticks since the last accepted sample / 100 ms. |raw - pred| > 300
  flags a spike (sample held, not accepted). Resync safety: >=5
  consecutive flagged samples whose last 3 are mutually within 60 counts
  and whose median lies strictly between g and the axis target (progress
  toward target), and which is not the known V=1671 glitch value on the
  V axis, re-accepts the median as the new g; such runs count as
  false rejections. Runs that end by the raw value returning to within
  300 counts of prediction count as true glitches. Runs unresolved at
  segment end are reported separately.
"""
import json
import math
import os
import re
import subprocess
import sys
from collections import defaultdict

import numpy as np
from scipy import stats

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_HIDDEN = os.path.expanduser(
    "~/workspace/goals/elder-lifter-stm32-controller/hidden_files")
GATE = 300
RNG = np.random.RandomState(20261210)

AXES = ["V", "H", "T"]
CHI_UP = [4010, 23, 336]
PANEL_UP = [13958, 5403, 261]
PANEL_DOWN = [1878, 6023, 154]
CHI_WPS = [[89, 4594, 128], [4010, 23, 336]]
PANEL_WPS = [[1878, 6086, 154], [2042, 0, 224], [3391, 0, 375],
             [8022, 0, 375], [13958, 5403, 261]]
BM_RE = re.compile(
    r"BM,(\d+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
    r"(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),"
    r"(-?[\d.]+)")
BMS_RE = re.compile(
    r"BMS Data: vol:(-?[\d.]+)V, current:(-?[\d.]+)A, percent:(\d+)")

# Manifest: (run label, session, firmware label, chronological order,
#            score.json rel path, recon.jsonl rel path or None)
# Order by file mtime / session sequence: chi-spread (2026-12-09 ~04:0x)
# -> L4 (04:2x) -> start-stop-comp (07:4x-08:0x) -> comp-recheck (12-10).
RUNS = [
    ("chi-spread-chi50", "chi-spread", "lead-fix ca8fb26b", 1,
     "chi-spread-2026-12-09/chi50-score.json",
     "chi-spread-2026-12-09/chi50-recon.jsonl"),
    ("l4-chi50-1", "l4", "formal 20bcb4ac", 2,
     "l4-2026-12-09/chi50-1-score.json",
     "l4-2026-12-09/chi50-1-recon.jsonl"),
    ("l4-chi50-2", "l4", "formal 20bcb4ac", 3,
     "l4-2026-12-09/chi50-2-score.json",
     "l4-2026-12-09/chi50-2-recon.jsonl"),
    ("l4-chi50-3", "l4", "formal 20bcb4ac", 4,
     "l4-2026-12-09/chi50-3-score.json",
     "l4-2026-12-09/chi50-3-recon.jsonl"),
    ("l4-chi50-3b", "l4", "formal 20bcb4ac", 5,
     "l4-2026-12-09/chi50-3b-score.json",
     "l4-2026-12-09/chi50-3b-recon.jsonl"),
    ("comp-chi50-1", "start-stop-comp", "comp-v3 07e70193", 6,
     "start-stop-comp-2026-12-09/chi50-1-score.json",
     "start-stop-comp-2026-12-09/chi50-1-recon.jsonl"),
    ("comp-chi50-2", "start-stop-comp", "comp-v3 07e70193", 7,
     "start-stop-comp-2026-12-09/chi50-2-score.json",
     "start-stop-comp-2026-12-09/chi50-2-recon.jsonl"),
    ("comp-chi50-3", "start-stop-comp", "comp-v3 07e70193", 8,
     "start-stop-comp-2026-12-09/chi50-3-score.json",
     "start-stop-comp-2026-12-09/chi50-3-recon.jsonl"),
    ("recheck-chi50-comp", "comp-recheck", "comp-v3 07e70193", 9,
     "comp-recheck-2026-12-10/chi50-comp-score.json",
     "comp-recheck-2026-12-10/chi50-comp-recon.jsonl"),
    ("recheck-chi50-formal", "comp-recheck", "formal 20bcb4ac", 10,
     "comp-recheck-2026-12-10/chi50-formal-score.json",
     "comp-recheck-2026-12-10/chi50-formal-recon.jsonl"),
]
PANEL_RUNS = [
    ("chi-spread-panel1", "chi-spread", "lead-fix ca8fb26b", 1,
     "chi-spread-2026-12-09/panel1-score.json",
     "chi-spread-2026-12-09/panel1-recon.jsonl"),
    ("chi-spread-panel2", "chi-spread", "lead-fix ca8fb26b", 1,
     "chi-spread-2026-12-09/panel2-score.json",
     "chi-spread-2026-12-09/panel2-recon.jsonl"),
    ("l4-panel-1", "l4", "formal 20bcb4ac", 2,
     "l4-2026-12-09/panel-1-score.json",
     "l4-2026-12-09/panel-1-recon.jsonl"),
    ("l4-panel-2", "l4", "formal 20bcb4ac", 2,
     "l4-2026-12-09/panel-2-score.json",
     "l4-2026-12-09/panel-2-recon.jsonl"),
    ("l4-panel-3", "l4", "formal 20bcb4ac", 2,
     "l4-2026-12-09/panel-3-score.json",
     "l4-2026-12-09/panel-3-recon.jsonl"),
    ("comp-panel-1", "start-stop-comp", "comp-v3 07e70193", 6,
     "start-stop-comp-2026-12-09/panel-1-score.json",
     "start-stop-comp-2026-12-09/panel-1-recon.jsonl"),
    ("comp-panel-2", "start-stop-comp", "comp-v3 07e70193", 6,
     "start-stop-comp-2026-12-09/panel-2-score.json",
     "start-stop-comp-2026-12-09/panel-2-recon.jsonl"),
    ("comp-panel-3", "start-stop-comp", "comp-v3 07e70193", 6,
     "start-stop-comp-2026-12-09/panel-3-score.json",
     "start-stop-comp-2026-12-09/panel-3-recon.jsonl"),
    ("comp-panel-4", "start-stop-comp", "comp-v3 07e70193", 6,
     "start-stop-comp-2026-12-09/panel-4-score.json",
     "start-stop-comp-2026-12-09/panel-4-recon.jsonl"),
    ("recheck-panel-comp", "comp-recheck", "comp-v3 07e70193", 9,
     "comp-recheck-2026-12-10/panel-comp-score.json",
     "comp-recheck-2026-12-10/panel-comp-recon.jsonl"),
    ("recheck-panel-formal", "comp-recheck", "formal 20bcb4ac", 10,
     "comp-recheck-2026-12-10/panel-formal-score.json",
     "comp-recheck-2026-12-10/panel-formal-recon.jsonl"),
]


def _f(x):
    return None if x is None else float(x)


def load_score(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def extract_legs(score, run_label, session, firmware, order):
    """Return leg dicts for Chi50-up / panel-up / panel-down segments."""
    legs = []
    for s in score.get("segments", []):
        if "settles" not in s:
            continue
        eff = s["eff"]
        if eff == CHI_UP:
            kind = "chi50-up"
        elif eff == PANEL_UP:
            kind = "panel-up"
        elif eff == PANEL_DOWN and not s.get("home"):
            kind = "panel-down"
        else:
            continue
        st = [x["settle_tick"] for x in s["settles"]]
        if any(t is None for t in st):
            continue
        trav = s.get("traveled", [True, True, True])
        idx = [a for a in range(3) if trav[a]]
        if len(idx) < 2:
            continue
        ticks = [st[a] for a in idx]
        mean_tick = sum(ticks) / len(ticks)
        dev = {AXES[a]: st[a] - mean_tick for a in idx}
        sm = s.get("v_seg_smoothness") or {}
        legs.append({
            "run": run_label, "session": session, "firmware": firmware,
            "order": order, "kind": kind, "seg": s["seg"],
            "settle_tick": st, "settle_dev": dev,
            "spread_all": max(ticks) - min(ticks),
            "spread_excl_T": (abs(st[0] - st[1]) if 0 in idx and 1 in idx
                              else None),
            "spread_excl_V": (abs(st[1] - st[2]) if 1 in idx and 2 in idx
                              else None),
            "v_delay": s.get("v_start_delay_ms"),
            "start_tick": s.get("start_tick"),
            "cruise_v": sm.get("cruise_median_vel"),
            "cv": sm.get("vel_cv"), "jerk": sm.get("jerk_rms"),
            "cruise_n": sm.get("cruise_samples"),
        })
    return legs


def bms_from_capture(path):
    """Median of sane BMS readings in one relay capture (None if none).

    Sane: 40 <= V <= 55, 0 <= I <= 10, 1 <= SOC <= 100. Readings outside
    (e.g. 38.84 V / 654.92 A / 0%) are BMS readout glitches, excluded.
    """
    vs, cs, ss = [], [], []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = BMS_RE.search(line)
                if m:
                    v, c, soc = float(m.group(1)), float(m.group(2)), int(m.group(3))
                    if 40 <= v <= 55 and 0 <= c <= 10 and 1 <= soc <= 100:
                        vs.append(v)
                        cs.append(c)
                        ss.append(soc)
    except FileNotFoundError:
        return None
    if not vs:
        return None
    return {"v": float(np.median(vs)), "i": float(np.median(cs)),
            "soc": float(np.median(ss)), "n": len(vs)}


def lag1(x):
    """Lag-1 autocorrelation with Fisher-z 95% CI. Returns dict or None."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < 4 or np.std(x) == 0:
        return None
    x = x - x.mean()
    r = float(np.sum(x[1:] * x[:-1]) / np.sum(x * x))
    if n - 3 <= 0:
        return {"n": n, "r": r, "ci_lo": None, "ci_hi": None}
    z = 0.5 * math.log((1 + r) / (1 - r)) if abs(r) < 0.999 else math.copysign(8.0, r)
    se = 1.0 / math.sqrt(n - 3)
    lo = math.tanh(z - 1.96 * se)
    hi = math.tanh(z + 1.96 * se)
    return {"n": n, "r": round(r, 3), "ci_lo": round(float(lo), 3),
            "ci_hi": round(float(hi), 3)}


def corr(x, y):
    """Pearson + Spearman with p-values. Returns dict or None."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    n = len(x)
    if n < 3 or np.std(x) == 0 or np.std(y) == 0:
        return None
    pr = stats.pearsonr(x, y)
    sr = stats.spearmanr(x, y)
    return {"n": n, "pearson": round(float(pr.statistic), 3),
            "pearson_p": round(float(pr.pvalue), 4),
            "spearman": round(float(sr.statistic), 3),
            "spearman_p": round(float(sr.pvalue), 4)}


def boot_ci(values, stat_fn, b=5000):
    """Bootstrap percentile 95% CI of a statistic."""
    v = np.asarray(values, dtype=float)
    n = len(v)
    if n < 3:
        return None
    boots = []
    for _ in range(b):
        sample = RNG.choice(v, size=n, replace=True)
        boots.append(stat_fn(sample))
    boots = np.asarray(boots)
    return {"lo": round(float(np.percentile(boots, 2.5)), 1),
            "hi": round(float(np.percentile(boots, 97.5)), 1)}


def std_iqr(values):
    v = np.asarray(values, dtype=float)
    q1, q3 = np.percentile(v, [25, 75])
    return {"n": len(v), "mean": round(float(np.mean(v)), 1),
            "std": round(float(np.std(v, ddof=1)), 1) if len(v) > 1 else None,
            "median": round(float(np.median(v)), 1),
            "iqr": round(float(q3 - q1), 1),
            "q1": round(float(q1), 1), "q3": round(float(q3), 1),
            "min": round(float(np.min(v)), 1), "max": round(float(np.max(v)), 1),
            "range": round(float(np.max(v) - np.min(v)), 1)}


def ftest_detectable(n_per_group, power=0.8, alpha=0.05):
    """Smallest std ratio rho = sigma_B/sigma_A detectable with the given
    power by a one-sided F-test (reject when sA^2/sB^2 > Fcrit).

    Power = P(F(df,df) > Fcrit * rho^2); solve rho by bisection.
    """
    df = n_per_group - 1
    fcrit = stats.f.ppf(1 - alpha, df, df)
    lo, hi = 0.05, 0.999
    for _ in range(60):
        mid = (lo + hi) / 2
        p = 1 - stats.f.cdf(fcrit * mid * mid, df, df)
        if p > power:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 3)


def n_for_ratio(rho, power=0.8, alpha=0.05):
    """Per-group n needed to detect std ratio rho with given power."""
    for n in range(3, 400):
        df = n - 1
        fcrit = stats.f.ppf(1 - alpha, df, df)
        p = 1 - stats.f.cdf(fcrit * rho * rho, df, df)
        if p >= power:
            return n
    return None


# ---------------- item 2: innovation gate ----------------

def gate_series(rows):
    """rows: list of dicts {tick, pos[3], tgt[3], out[3]} in file order.

    Returns (gated_rows, audit) with per-axis flag counts, run audit and
    resync counts. Gate is applied per axis independently.
    """
    gated = []
    audit = {a: {"flagged": 0, "runs": 0, "true_glitch_samples": 0,
                 "false_reject_samples": 0, "unresolved_samples": 0,
                 "resyncs": 0, "flagged_1671": 0}
             for a in range(3)}
    # per-axis state
    g = [None, None, None]
    last_tick = [None, None, None]
    vest_hist = [[], [], []]
    # open flagged run per axis: list of (tick, raw)
    open_run = [[], [], []]
    for r in rows:
        tick = r["tick"]
        grow = [None, None, None]
        for a in range(3):
            raw = r["pos"][a]
            tgt = r["tgt"][a]
            if g[a] is None:
                g[a] = raw
                last_tick[a] = tick
                grow[a] = raw
                continue
            vest = float(np.median(vest_hist[a])) if vest_hist[a] else 0.0
            dt = max(1.0, (tick - last_tick[a]) / 100.0)
            pred = g[a] + vest * dt
            if abs(raw - pred) > GATE:
                audit[a]["flagged"] += 1
                if a == 0 and raw == 1671:
                    audit[a]["flagged_1671"] += 1
                open_run[a].append((tick, raw))
                grow[a] = g[a]  # hold last accepted value
                # resync safety: >=5 flagged in a row, last 3 mutually
                # consistent, median between g and target (progress),
                # and not the known V=1671 glitch value on V.
                run = open_run[a]
                if len(run) >= 5:
                    last3 = [v for _, v in run[-3:]]
                    med = float(np.median(last3))
                    between = ((g[a] < med < tgt) if tgt > g[a]
                               else (tgt < med < g[a]) if tgt < g[a] else False)
                    not_glitch = not (a == 0 and med == 1671)
                    if (max(last3) - min(last3) <= 60 and between
                            and not_glitch):
                        audit[a]["resyncs"] += 1
                        audit[a]["false_reject_samples"] += len(run)
                        g[a] = med
                        last_tick[a] = run[-1][0]
                        vest_hist[a] = []
                        open_run[a] = []
                        grow[a] = med
                continue
            # accepted: close any open run as a true glitch (returned)
            if open_run[a]:
                audit[a]["runs"] += 1
                audit[a]["true_glitch_samples"] += len(open_run[a])
                open_run[a] = []
            delta = raw - g[a]
            vest_hist[a].append(delta / dt)
            vest_hist[a] = vest_hist[a][-3:]
            vest_hist[a] = [max(-150.0, min(150.0, v)) for v in vest_hist[a]]
            g[a] = raw
            last_tick[a] = tick
            grow[a] = raw
        gated.append({"tick": tick, "pos": grow, "tgt": list(r["tgt"]),
                      "out": list(r["out"])})
    for a in range(3):
        if open_run[a]:
            audit[a]["runs"] += 1
            audit[a]["unresolved_samples"] += len(open_run[a])
    return gated, audit


def load_recon_bm(path):
    """Return (bm_rows, raw_lines) for a recon jsonl file."""
    rows, lines = [], []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            lines.append(line)
            try:
                j = json.loads(line)
            except Exception:
                continue
            text = j.get("text", "")
            m = BM_RE.search(text)
            if m:
                v = [float(x) for x in m.groups()]
                rows.append({"tick": int(v[0]),
                             "pos": [v[1], v[5], v[9]],
                             "tgt": [v[2], v[6], v[10]],
                             "out": [v[3], v[7], v[11]]})
    return rows, lines


def write_gated_recon(src_path, gated_rows, dst_path):
    """Rewrite a recon file with gated BM positions (err = tgt - gated)."""
    gi = 0
    with open(src_path, encoding="utf-8") as fh, \
            open(dst_path, "w", encoding="utf-8") as out:
        for line in fh:
            line = line.rstrip("\n")
            try:
                j = json.loads(line)
            except Exception:
                out.write(line + "\n")
                continue
            text = j.get("text", "")
            m = BM_RE.search(text)
            if m and gi < len(gated_rows):
                gr = gated_rows[gi]
                gi += 1
                vals = []
                for a in range(3):
                    vals += [gr["pos"][a], gr["tgt"][a], gr["out"][a],
                             gr["tgt"][a] - gr["pos"][a]]
                new_text = ("BM,%d,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s" % (
                    gr["tick"],
                    *[("%g" % v) for v in vals]))
                j["text"] = new_text
                out.write(json.dumps(j, ensure_ascii=False) + "\n")
            else:
                out.write(line + "\n")
    return gi


def run_panel_score(recon_path, run_name, wps):
    tool = os.path.join(REPO, "tools", "panel_score.py")
    out = subprocess.run(
        [sys.executable, tool, recon_path, run_name, json.dumps(wps),
         "--json"], capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        return {"error": out.stderr[-500:] or out.stdout[-500:]}
    return json.loads(out.stdout)


def seg_leg_from_score(score, kind, eff):
    for s in score.get("segments", []):
        if s.get("eff") == eff and "settles" in s:
            if kind == "panel-down" and s.get("home"):
                continue
            return s
    return None


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--hidden-root", default=DEFAULT_HIDDEN)
    ap.add_argument("--out", default="/tmp/offline-recalc-gated")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()
    hidden = args.hidden_root
    os.makedirs(args.out, exist_ok=True)
    json_out = args.json_out or os.path.join(args.out, "offline_recalc.json")
    res = {"gate_threshold_counts": GATE}

    # ---------- leg inventory ----------
    chi_legs, panel_legs = [], []
    for (label, session, fw, order, score_rel, recon_rel) in RUNS:
        score = load_score(os.path.join(hidden, score_rel))
        chi_legs += extract_legs(score, label, session, fw, order)
    for (label, session, fw, order, score_rel, recon_rel) in PANEL_RUNS:
        score = load_score(os.path.join(hidden, score_rel))
        panel_legs += extract_legs(score, label, session, fw, order)
    chi_legs = [l for l in chi_legs if l["kind"] == "chi50-up"]
    chi_legs.sort(key=lambda l: l["order"])
    panel_legs.sort(key=lambda l: (l["order"], l["run"], l["kind"]))
    res["n_chi50_up_legs"] = len(chi_legs)
    res["n_panel_legs"] = len(panel_legs)
    res["chi50_up_legs"] = chi_legs
    res["panel_legs"] = panel_legs

    print("== Chi50 up legs (chronological) ==")
    print("run | fw | spread_all | excl_T | excl_V | Vdev Hdev Tdev | v_delay | cruiseV")
    for l in chi_legs:
        d = l["settle_dev"]
        print("%s | %s | %d | %s | %s | %+.0f %+.0f %+.0f | %s | %s" % (
            l["run"], l["firmware"], l["spread_all"], l["spread_excl_T"],
            l["spread_excl_V"], d.get("V", float("nan")),
            d.get("H", float("nan")), d.get("T", float("nan")),
            l["v_delay"], l["cruise_v"]))

    # ---------- item 1: per-axis spread ----------
    formal = [l for l in chi_legs if l["firmware"].startswith("formal")]
    item1 = {}
    for name, legs in [("all_chi50_up", chi_legs),
                       ("formal_A_group", formal)]:
        item1[name] = {
            "n": len(legs),
            "spread_all": std_iqr([l["spread_all"] for l in legs]),
            "spread_excl_T": std_iqr([l["spread_excl_T"] for l in legs]),
            "spread_excl_V": std_iqr([l["spread_excl_V"] for l in legs]),
        }
    res["item1_per_axis_spread"] = item1
    print("\n== item 1: per-axis spread (Chi50 up, ms) ==")
    for name, t in item1.items():
        print(name, "n=%d" % t["n"])
        for k in ("spread_all", "spread_excl_T", "spread_excl_V"):
            s = t[k]
            print("  %-14s median %.0f mean %.0f range %d-%d" % (
                k, s["median"], s["mean"], s["min"], s["max"]))

    # ---------- item 2: innovation gate ----------
    gate_rows = []
    gate_audit_total = {a: defaultdict(int) for a in range(3)}
    gate_total_samples = 0
    gate_detail = []
    for manifest, wps in ((RUNS, CHI_WPS), (PANEL_RUNS, PANEL_WPS)):
        for (label, session, fw, order, score_rel, recon_rel) in manifest:
            recon_path = os.path.join(hidden, recon_rel)
            if not os.path.exists(recon_path):
                gate_detail.append({"run": label, "error": "recon missing"})
                continue
            rows, _ = load_recon_bm(recon_path)
            gated, audit = gate_series(rows)
            gate_total_samples += len(rows)
            for a in range(3):
                for k, v in audit[a].items():
                    gate_audit_total[a][k] += v
            dst = os.path.join(
                args.out, "%s-%s" % (label, os.path.basename(recon_rel)))
            n_written = write_gated_recon(recon_path, gated, dst)
            before = load_score(os.path.join(hidden, score_rel))
            after = run_panel_score(dst, label + "-gated", wps)
            entry = {"run": label, "session": session, "firmware": fw,
                     "bm_rows": len(rows), "gated_rows_written": n_written,
                     "whole_smoothness_before": before.get("v_smoothness"),
                     "whole_smoothness_after": (after.get("v_smoothness")
                                                if "v_smoothness" in after
                                                else {"error": after.get("error")}),
                     "audit": {AXES[a]: dict(audit[a]) for a in range(3)}}
            # per-leg before/after comparison
            comp = []
            for kind, eff in (("chi50-up", CHI_UP), ("panel-up", PANEL_UP),
                              ("panel-down", PANEL_DOWN)):
                sb = seg_leg_from_score(before, kind, eff)
                sa = (seg_leg_from_score(after, kind, eff)
                      if "segments" in after else None)
                if sb is None or sa is None:
                    continue
                sm_b, sm_a = sb.get("v_seg_smoothness") or {}, sa.get("v_seg_smoothness") or {}
                comp.append({
                    "kind": kind,
                    "spread_before": sb.get("settle_spread_traveled_ms"),
                    "spread_after": sa.get("settle_spread_traveled_ms"),
                    "cv_before": sm_b.get("vel_cv"),
                    "cv_after": sm_a.get("vel_cv"),
                    "jerk_before": sm_b.get("jerk_rms"),
                    "jerk_after": sm_a.get("jerk_rms"),
                    "vdelay_before": sb.get("v_start_delay_ms"),
                    "vdelay_after": sa.get("v_start_delay_ms"),
                })
            entry["legs_before_after"] = comp
            gate_detail.append(entry)
    res["item2_gate"] = {
        "total_bm_samples": gate_total_samples,
        "audit_total": {AXES[a]: dict(gate_audit_total[a]) for a in range(3)},
        "runs": gate_detail,
    }
    print("\n== item 2: 300-count innovation gate ==")
    for a in range(3):
        t = gate_audit_total[a]
        print("axis %s: flagged %d (%.2f%% of %d samples), runs %d, "
              "true-glitch %d, false-reject %d, unresolved %d, "
              "resyncs %d, flagged-1671 %d" % (
                  AXES[a], t["flagged"],
                  100.0 * t["flagged"] / max(1, gate_total_samples),
                  gate_total_samples, t["runs"], t["true_glitch_samples"],
                  t["false_reject_samples"], t["unresolved_samples"],
                  t["resyncs"], t["flagged_1671"]))
    print("run | kind | spread before->after | cv before->after | "
          "jerk before->after | vdelay before->after")
    for e in gate_detail:
        for c in e.get("legs_before_after", []):
            print("%s | %s | %s->%s | %s->%s | %s->%s | %s->%s" % (
                e["run"], c["kind"], c["spread_before"], c["spread_after"],
                c["cv_before"], c["cv_after"], c["jerk_before"],
                c["jerk_after"], c["vdelay_before"], c["vdelay_after"]))

    # ---------- item 3: lag-1 autocorrelation ----------
    item3 = {}
    # arrival deviation per axis, Chi50 up, chronological
    for name, legs in [("chi50_up_formal_A", formal),
                       ("chi50_up_all", chi_legs)]:
        for ax in AXES:
            seq = [l["settle_dev"][ax] for l in legs if ax in l["settle_dev"]]
            item3["%s_arrival_dev_%s" % (name, ax)] = lag1(seq)
        # spread sequence itself
        item3["%s_spread" % name] = lag1([l["spread_all"] for l in legs])
    # V start delay across Chi50-up legs (exclude 0 = glitch-opened)
    vd = [l["v_delay"] for l in chi_legs
          if l["v_delay"] not in (None, 0)]
    item3["chi50_up_all_vdelay"] = lag1(vd)
    vd_f = [l["v_delay"] for l in formal
            if l["v_delay"] not in (None, 0)]
    item3["chi50_up_formal_vdelay"] = lag1(vd_f)
    # start-delay trials: per (axis, dir, speed), file order = run order
    trials = json.load(open(os.path.join(
        hidden, "start-delay-2026-12-09/trials.json"), encoding="utf-8"))
    groups = defaultdict(list)
    for t in trials:
        if t.get("valid"):
            groups[(t["axis"], t["dir"], t["speed"])].append(t)
    for key in sorted(groups):
        g = groups[key]
        if len(g) >= 6:
            item3["trials_%s%s_%d_out_to_move2" % (
                key[0], "+" if key[1] > 0 else "-", key[2])] = lag1(
                    [t["out_to_move2_ms"] for t in g])
            item3["trials_%s%s_%d_cmd_to_move2" % (
                key[0], "+" if key[1] > 0 else "-", key[2])] = lag1(
                    [t["cmd_to_move2_ms"] for t in g])
    res["item3_lag1"] = item3
    print("\n== item 3: lag-1 autocorrelation ==")
    for k, v in item3.items():
        print("%-42s %s" % (k, v))

    # ---------- item 4: supply / run-order correlation ----------
    # BMS per run: capture value if present, else session fallback.
    # comp-recheck chi50-comp has no BMS line in its capture: carried
    # forward last known value from the report timeline (48.31 V / 54%),
    # flagged as carried-forward, not measured in-run.
    bms_override = {
        "recheck-chi50-comp": {"v": 48.31, "i": 4.86, "soc": 54.0,
                               "carried_forward": True},
    }
    session_bms = {}
    for (label, session, fw, order, score_rel, recon_rel) in RUNS + PANEL_RUNS:
        cap = os.path.join(
            hidden, os.path.dirname(recon_rel), "captures",
            os.path.basename(recon_rel).replace("-recon.jsonl", ".log"))
        # capture filenames differ (chi50-1.log etc.); try both patterns
        cands = [cap,
                 os.path.join(hidden, os.path.dirname(recon_rel),
                              "captures",
                              os.path.basename(score_rel).replace(
                                  "-score.json", ".log"))]
        val = None
        for c in cands:
            val = bms_from_capture(c)
            if val:
                break
        if val:
            session_bms.setdefault(session, []).append(val)
    session_bms_med = {}
    for s, vals in session_bms.items():
        session_bms_med[s] = {
            "v": float(np.median([v["v"] for v in vals])),
            "i": float(np.median([v["i"] for v in vals])),
            "soc": float(np.median([v["soc"] for v in vals]))}
    all_legs = chi_legs + panel_legs
    for l in all_legs:
        run_label = l["run"]
        if run_label in bms_override:
            l["bms"] = dict(bms_override[run_label])
        else:
            # per-capture value for this run if any, else session median
            val = None
            for (label, session, fw, order, score_rel, recon_rel) in RUNS + PANEL_RUNS:
                if label == run_label:
                    for c in (os.path.join(
                            hidden, os.path.dirname(recon_rel), "captures",
                            os.path.basename(score_rel).replace("-score.json", ".log")),):
                        val = bms_from_capture(c)
                        if val:
                            break
                    break
            l["bms"] = val or dict(session_bms_med.get(l["session"], {}))
    res["session_bms_median"] = session_bms_med
    res["bms_override_carried_forward"] = bms_override
    item4 = {}
    metrics = {
        "spread": lambda l: l["spread_all"],
        "arrival_dev_V": lambda l: l["settle_dev"].get("V"),
        "arrival_dev_H": lambda l: l["settle_dev"].get("H"),
        "arrival_dev_T": lambda l: l["settle_dev"].get("T"),
        "abs_arrival_dev_V": lambda l: abs(l["settle_dev"]["V"]) if "V" in l["settle_dev"] else None,
        "abs_arrival_dev_H": lambda l: abs(l["settle_dev"]["H"]) if "H" in l["settle_dev"] else None,
        "abs_arrival_dev_T": lambda l: abs(l["settle_dev"]["T"]) if "T" in l["settle_dev"] else None,
        "v_delay": lambda l: l["v_delay"] if l["v_delay"] not in (None, 0) else None,
        "cruise_v": lambda l: l["cruise_v"],
    }
    drivers = {
        "run_order": lambda l: l["order"],
        "bms_v": lambda l: (l.get("bms") or {}).get("v"),
        "bms_soc": lambda l: (l.get("bms") or {}).get("soc"),
        "bms_i": lambda l: (l.get("bms") or {}).get("i"),
    }
    for scope, legs in [("chi50_up_all", chi_legs),
                        ("chi50_up_formal", formal),
                        ("all_legs", all_legs)]:
        for mname, mfn in metrics.items():
            for dname, dfn in drivers.items():
                xs = [dfn(l) for l in legs]
                ys = [mfn(l) for l in legs]
                pairs = [(x, y) for x, y in zip(xs, ys)
                         if x is not None and y is not None]
                if len(pairs) >= 3:
                    c = corr([p[0] for p in pairs], [p[1] for p in pairs])
                    if c:
                        item4["%s | %s vs %s" % (scope, mname, dname)] = c
    res["item4_correlations"] = item4
    print("\n== item 4: correlations (Pearson + Spearman) ==")
    print("session BMS medians:", json.dumps(session_bms_med))
    for k, v in item4.items():
        print("%-48s %s" % (k, v))

    # ---------- item 5: std / IQR / bootstrap CI ----------
    item5 = {}
    for name, legs in [("formal_A_chi50_up", formal),
                       ("all_chi50_up", chi_legs)]:
        devs = []
        for l in legs:
            devs += [l["settle_dev"][a] for a in AXES
                     if a in l["settle_dev"]]
        spreads = [l["spread_all"] for l in legs]
        d = std_iqr(devs)
        d["bootstrap_ci_std"] = boot_ci(devs, lambda s: np.std(s, ddof=1))
        d["bootstrap_ci_iqr"] = boot_ci(
            devs, lambda s: float(np.percentile(s, 75) - np.percentile(s, 25)))
        s = std_iqr(spreads)
        s["bootstrap_ci_std"] = boot_ci(spreads, lambda x: np.std(x, ddof=1))
        # Systematic offsets vs random scatter: per-axis means of the
        # arrival deviations, and the residual std after removing them.
        # A measurement path can only plausibly shrink the residual;
        # the offsets are a lead problem, not a measurement problem.
        per_axis = {}
        resid = []
        for ax in AXES:
            vals = np.array([l["settle_dev"][ax] for l in legs
                             if ax in l["settle_dev"]], dtype=float)
            per_axis[ax] = {"n": len(vals),
                            "mean": round(float(np.mean(vals)), 1),
                            "std": round(float(np.std(vals, ddof=1)), 1)
                            if len(vals) > 1 else None}
            resid += list(vals - vals.mean())
        resid = np.asarray(resid)
        r = std_iqr(resid)
        r["bootstrap_ci_std"] = boot_ci(resid, lambda x: np.std(x, ddof=1))
        item5[name] = {"arrival_dev_pooled": d, "spread": s,
                       "per_axis_dev": per_axis,
                       "arrival_dev_residual_after_axis_mean": r}
    res["item5_std_iqr_bootstrap"] = item5
    # spec §5 sigma assumption recheck + detectable effects
    sig_a = item5["formal_A_chi50_up"]["arrival_dev_pooled"]["std"]
    item5["spec_sigma_recheck"] = {
        "spec_assumed_sigma_ms": 185,
        "recomputed_pooled_arrival_dev_std_ms": sig_a,
        "ratio_recomputed_over_assumed": (
            round(sig_a / 185.0, 2) if sig_a else None),
        "residual_after_axis_mean_std_ms": item5[
            "formal_A_chi50_up"]["arrival_dev_residual_after_axis_mean"]["std"],
        "note": ("Pooled std is dominated by systematic V-early/T-late "
                 "offsets (formal per-axis means V -416 / H -68 / T +484 ms); "
                 "the residual random scatter is smaller than assumed. "
                 "F-test power is scale-free, so relative detectable "
                 "effects below do not depend on which sigma is used."),
        "n30_detectable_std_ratio_rho": ftest_detectable(30),
        "n30_detectable_std_drop_pct": (
            round(100 * (1 - ftest_detectable(30)), 1)),
        "n_needed_for_25pct_drop": n_for_ratio(0.75),
        "n_needed_for_37pct_drop": n_for_ratio(0.63),
    }
    print("\n== item 5: std / IQR / bootstrap CI ==")
    print(json.dumps(item5, indent=1, ensure_ascii=False))

    # ---------- item 6: error vs tick phase ----------
    item6 = {}
    for name, legs in [("chi50_up_all", chi_legs),
                       ("chi50_up_formal", formal),
                       ("all_legs", all_legs)]:
        for ax in AXES:
            xs, ys = [], []
            for l in legs:
                if ax in l["settle_dev"]:
                    xs.append(l["settle_tick"][AXES.index(ax)] % 100)
                    ys.append(l["settle_dev"][ax])
            c = corr(xs, ys)
            bins = {}
            for lo in (0, 25, 50, 75):
                vals = [y for x, y in zip(xs, ys) if lo <= x < lo + 25]
                bins["%d-%d" % (lo, lo + 24)] = {
                    "n": len(vals),
                    "mean": round(float(np.mean(vals)), 1) if vals else None}
            item6["%s arrival_dev_%s vs settle_phase" % (name, ax)] = {
                "corr": c, "bins": bins}
        # start delay vs segment-start tick phase
        xs, ys = [], []
        for l in legs:
            if l["v_delay"] not in (None, 0) and l.get("start_tick") is not None:
                xs.append(l["start_tick"] % 100)
                ys.append(l["v_delay"])
        c = corr(xs, ys)
        bins = {}
        for lo in (0, 25, 50, 75):
            vals = [y for x, y in zip(xs, ys) if lo <= x < lo + 25]
            bins["%d-%d" % (lo, lo + 24)] = {
                "n": len(vals),
                "mean": round(float(np.mean(vals)), 1) if vals else None}
        item6["%s vdelay vs start_phase" % name] = {"corr": c, "bins": bins}
    res["item6_tick_phase"] = item6
    print("\n== item 6: error vs tick phase ==")
    print(json.dumps(item6, indent=1, ensure_ascii=False))

    with open(json_out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, ensure_ascii=False)
    print("\nJSON written to", json_out)


if __name__ == "__main__":
    main()
