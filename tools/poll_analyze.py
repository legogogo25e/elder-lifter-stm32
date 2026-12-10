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
  parse_rxraw(text) -> [RXRAW record, ...] (2026-12-10 RX framing)
  rxraw_stats(records) -> per-axis rej/bad counts, hex patterns, drops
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


# RX framing capture lines (TEMP diag 2026-12-10, Refs #4):
#   RXRAW,rej,<expect_ax>,<first_ax>,<len>,<count>,<hex>,<dropped>
#     a plausible frame start (first byte 1..3) that failed
#     CRC/length/byte-count; hex = first min(len,16) snapshot bytes
#   RXRAW,accbad,<ax>,<raw>,<count>,<hex>,<dropped>
#     an accepted frame whose raw value is implausible (raw > 65535);
#     hex = the full accepted frame
# Malformed lines are skipped.
RXRAW_REJ_RE = re.compile(
    r"RXRAW,rej,(\d+),(\d+),(\d+),(\d+),([0-9A-Fa-f]+),(\d+)")
RXRAW_BAD_RE = re.compile(
    r"RXRAW,accbad,(\d+),(\d+),(\d+),([0-9A-Fa-f]+),(\d+)")
# SWOPT 2026-12-10 M3 slew gate (Refs #4): same fields as accbad,
# kind "slew" -- a frame that passed framing and the range gate but
# jumped too far from the last accepted sample of its axis.
RXRAW_SLEW_RE = re.compile(
    r"RXRAW,slew,(\d+),(\d+),(\d+),([0-9A-Fa-f]+),(\d+)")


def parse_rxraw(text):
    out = []
    for line in text.splitlines():
        m = RXRAW_REJ_RE.search(line)
        if m:
            expect_ax, ax, ln, count, hx, dropped = m.groups()
            out.append({"kind": "rej", "expect_ax": int(expect_ax),
                        "ax": int(ax), "len": int(ln),
                        "count": int(count), "hex": hx.upper(),
                        "dropped": int(dropped)})
            continue
        m = RXRAW_SLEW_RE.search(line)
        if m:
            ax, raw, count, hx, dropped = m.groups()
            out.append({"kind": "slew", "ax": int(ax),
                        "raw": int(raw), "count": int(count),
                        "hex": hx.upper(), "dropped": int(dropped)})
            continue
        m = RXRAW_BAD_RE.search(line)
        if not m:
            continue
        ax, raw, count, hx, dropped = m.groups()
        out.append({"kind": "accbad", "ax": int(ax),
                    "raw": int(raw), "count": int(count),
                    "hex": hx.upper(), "dropped": int(dropped)})
    return out


def rxraw_stats(records):
    """Per-axis reject / implausible-accept / slew-reject counts,
    distinct frame-byte patterns (hex prefix groups), and the
    rate-limit dropped total."""
    rej_by_ax = {}
    bad_by_ax = {}
    slew_by_ax = {}
    patterns = {}
    dropped_max = 0
    for r in records:
        if r["kind"] == "rej":
            rej_by_ax[r["ax"]] = rej_by_ax.get(r["ax"], 0) + 1
        elif r["kind"] == "slew":
            slew_by_ax[r["ax"]] = slew_by_ax.get(r["ax"], 0) + 1
        else:
            bad_by_ax[r["ax"]] = bad_by_ax.get(r["ax"], 0) + 1
        patterns[r["hex"]] = patterns.get(r["hex"], 0) + 1
        # `dropped` is a cumulative counter carried on every line:
        # the total is its max, not the sum over lines.
        dropped_max = max(dropped_max, r["dropped"])
    return {"rej_by_ax": rej_by_ax, "bad_by_ax": bad_by_ax,
            "slew_by_ax": slew_by_ax,
            "patterns": patterns, "dropped_total": dropped_max,
            "n_rej": sum(rej_by_ax.values()),
            "n_bad": sum(bad_by_ax.values()),
            "n_slew": sum(slew_by_ax.values())}


# Single-axis polling boundary snapshots (TEMP diag 2026-12-10, Refs #4):
#   POLLONLY mode=<mode> rej1=<n> rej2=<n> rej3=<n>
#            bad1=<n> bad2=<n> bad3=<n> dropped=<n>
# Counters are cumulative since boot (same counters as the RXRAW lines
# carry); per-window garbage evidence is the END minus START snapshot,
# never the count of rate-limited printed RXRAW lines.
POLLONLY_RE = re.compile(
    r"POLLONLY mode=(\d+) rej1=(\d+) rej2=(\d+) rej3=(\d+)"
    r" bad1=(\d+) bad2=(\d+) bad3=(\d+) dropped=(\d+)")


def parse_pollonly(text):
    out = []
    for line in text.splitlines():
        m = POLLONLY_RE.search(line)
        if not m:
            continue
        mode, r1, r2, r3, b1, b2, b3, dr = (int(x) for x in m.groups())
        out.append({"mode": mode, "rej": [r1, r2, r3],
                    "bad": [b1, b2, b3], "dropped": dr})
    return out


GARBAGE_RAWS = {0x109A1036, 0xF000121B}


def _is_garbage(raw):
    return raw in GARBAGE_RAWS or raw > 65535


def window_garbage_stats(poll_recs, rxraw_recs, start_snap, end_snap,
                         duration_s):
    """Per-window garbage statistics for one single-axis polling window.

    poll_recs / rxraw_recs: parse_poll / parse_rxraw output for the
    window. start_snap / end_snap: parse_pollonly snapshots bracketing
    the window (end is the next window's start snapshot). duration_s:
    window length in seconds (host-measured).
    Returns per-axis POLL counts and garbage rates (garbage = raw in
    {0x109A1036, 0xF000121B} or raw > 65535), rej/bad counter deltas by
    axis, the rej1 event rate per second, the dropped-counter delta,
    the distinct RXRAW hex patterns seen (printed lines only: mode
    evidence, not quantity evidence), and the POLL seq gap count.
    """
    polls_by_ax = {1: 0, 2: 0, 3: 0}
    garb_by_ax = {1: 0, 2: 0, 3: 0}
    for r in poll_recs:
        polls_by_ax[r["ax"]] += 1
        if _is_garbage(r["raw"]):
            garb_by_ax[r["ax"]] += 1
    rej_delta = [end_snap["rej"][i] - start_snap["rej"][i]
                 for i in range(3)]
    bad_delta = [end_snap["bad"][i] - start_snap["bad"][i]
                 for i in range(3)]
    patterns = {}
    for r in rxraw_recs:
        patterns[r["hex"]] = patterns.get(r["hex"], 0) + 1
    seqs = [r["seq"] for r in poll_recs]
    seq_missing = (seqs[-1] - seqs[0] + 1 - len(seqs)) if seqs else 0
    dur = duration_s if duration_s and duration_s > 0 else 1.0
    return {
        "polls_by_ax": polls_by_ax,
        "garb_by_ax": garb_by_ax,
        "garb_rate_by_ax": {
            ax: 100.0 * garb_by_ax[ax] / max(polls_by_ax[ax], 1)
            for ax in (1, 2, 3)},
        "rej_delta_by_first_ax": {1: rej_delta[0], 2: rej_delta[1],
                                  3: rej_delta[2]},
        "bad_delta_by_ax": {1: bad_delta[0], 2: bad_delta[1],
                            3: bad_delta[2]},
        "rej1_rate_per_s": rej_delta[0] / dur,
        "dropped_delta": end_snap["dropped"] - start_snap["dropped"],
        "patterns": patterns,
        "seq_missing": seq_missing,
    }
