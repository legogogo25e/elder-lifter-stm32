#!/usr/bin/env python3
"""Host-side POLL/BM merge analyzer (2026-12-10 poll-order diagnostic).

Parses the TEMP-diag POLL lines emitted by Encoder.c:
  POLL,seq,ord,ax,req_us,resp_us,lat_us,age_us,raw,tick
  seq   global poll counter (increments per request)
  ord   0 forward V->H->T, 1 reverse T->H->V
  ax    axis 1=V, 2=H, 3=T
  req_us/resp_us  DWT CYCCNT us timestamps (32-bit, wraps ~59.6 s;
                  on-device lat_us/age_us are unsigned-diff safe,
                  this module recomputes diffs mod 2**32)
  lat_us  resp_us - req_us (request->response latency)
  age_us  resp_us - previous response of the same axis
          (per-axis update interval)
  raw   raw encoder count before invert/zero-offset
  tick  HAL_GetTick() ms at response (monotonic ms clock,
        wraps ~49.7 days; used for BM alignment)

Also parses BMS Data rows for per-leg voltage.

Functions:
  parse_poll(text) -> [record, ...] (malformed lines skipped)
  poll_stats(records) -> counts, per-axis median intervals, sweep,
      median latency, order (FWD/REV/MIXED), order switches
  settle_sample_ages(records, {axis: settle_tick_ms}) -> {axis: age_ms}
      age of the newest sample of each axis at its settle tick
  parse_bms(text) -> [{vol, cur, pct}, ...]
"""
import re
import statistics

POLL_RE = re.compile(
    r"POLL,(\d+),(\d+),(\d+),(\d+),(\d+),(\d+),(\d+),(\d+),(\d+)")
BMS_RE = re.compile(
    r"BMS Data: vol:([\d.]+)V, current:([\d.]+)A, percent:(\d+)")
# DWT CYCCNT wraps at 2**32 cycles; the us value is CYCCNT//72, so it
# wraps at floor(2**32/72)+1 = 59652324 us (~59.65 s), NOT at 2**32 us.
# Unsigned 32-bit subtraction on the device is only wrap-safe when no
# CYCCNT wrap falls between the two samples; a request straddling the
# wrap prints lat/age ~4.2e9. The analyzer therefore diffs resp_us
# with this modulus and drops printed lat/age > 1 s as wrap outliers.
US_MOD = 59652324
OUTLIER_US = 1000000


def _udiff(b, a):
    return (b - a) % US_MOD


def parse_poll(text):
    recs = []
    for line in text.splitlines():
        m = POLL_RE.search(line)
        if not m:
            continue
        seq, ordv, ax, req, resp, lat, age, raw, tick = (
            int(x) for x in m.groups())
        if ax not in (1, 2, 3) or ordv not in (0, 1):
            continue
        recs.append({"seq": seq, "ord": ordv, "ax": ax,
                     "req_us": req, "resp_us": resp, "lat_us": lat,
                     "age_us": age, "raw": raw, "tick": tick})
    return recs


def _run_orders(recs):
    """Order (FWD/REV/AMBIG) of each contiguous same-ord run."""
    runs = []
    start = 0
    for i in range(1, len(recs) + 1):
        if i == len(recs) or recs[i]["ord"] != recs[start]["ord"]:
            axes = [r["ax"] for r in recs[start:i]]
            order = "AMBIG"
            if axes[:3] == [1, 2, 3]:
                order = "FWD"
            elif axes[:3] == [3, 2, 1]:
                order = "REV"
            runs.append({"ord": recs[start]["ord"], "order": order,
                         "first_seq": recs[start]["seq"],
                         "n": i - start})
            start = i
    return runs


def poll_stats(recs):
    counts = {1: 0, 2: 0, 3: 0}
    for r in recs:
        counts[r["ax"]] += 1
    per_axis = {}
    for ax in (1, 2, 3):
        stamps = [r["resp_us"] for r in recs if r["ax"] == ax]
        diffs = [_udiff(b, a) for a, b in zip(stamps, stamps[1:])]
        # Successive samples of the same axis are one sweep apart; a
        # missed response shows up as a ~2x interval sample, which the
        # median absorbs.
        per_axis[ax] = statistics.median(diffs) if diffs else None
    sweep = statistics.median(
        [v for v in per_axis.values() if v is not None]) if any(
        v is not None for v in per_axis.values()) else None
    lats = [r["lat_us"] for r in recs if r["lat_us"] < OUTLIER_US]
    ages = [r["age_us"] for r in recs if r["age_us"] < OUTLIER_US]
    seqs = [r["seq"] for r in recs]
    missing = (seqs[-1] - seqs[0] + 1 - len(seqs)) if seqs else 0
    runs = _run_orders(recs)
    orders = {run["order"] for run in runs} - {"AMBIG"}
    order = orders.pop() if len(orders) == 1 else "MIXED"
    switches = [{"seq": recs[i]["seq"], "ord": recs[i]["ord"]}
                for i in range(1, len(recs))
                if recs[i]["ord"] != recs[i - 1]["ord"]]
    return {"counts": counts, "per_axis_interval_us": per_axis,
            "sweep_us": sweep,
            "median_lat_us": statistics.median(lats) if lats else None,
            "median_age_us": statistics.median(ages) if ages else None,
            "wrap_outlier_lat": sum(1 for r in recs
                                    if r["lat_us"] >= OUTLIER_US),
            "wrap_outlier_age": sum(1 for r in recs
                                    if r["age_us"] >= OUTLIER_US),
            "seq_missing": missing,
            "order": order, "runs": runs, "switches": switches}


def settle_sample_ages(records, settle_ticks):
    """{axis: age_ms} of the newest sample at each axis' settle tick.

    settle_ticks: {axis: HAL tick ms}. Age = settle tick minus the tick
    of the last POLL record of that axis at or before the settle tick.
    Returns None for an axis with no earlier record.
    """
    out = {}
    for ax, stk in settle_ticks.items():
        prev = None
        for r in records:
            if r["ax"] == ax and r["tick"] <= stk:
                prev = r
        out[ax] = (stk - prev["tick"]) if prev is not None else None
    return out


def parse_bms(text):
    out = []
    for m in BMS_RE.finditer(text):
        out.append({"vol": float(m.group(1)), "cur": float(m.group(2)),
                    "pct": int(m.group(3))})
    return out
