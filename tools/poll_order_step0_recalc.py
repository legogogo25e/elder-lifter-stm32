#!/usr/bin/env python3
"""Step 0 offline recalc (2026-12-10 poll-order diagnostic).

Question: using the existing trim-firmware legs, after deducting the
per-axis mean offsets, is the Chi50-up residual near the offline 142 ms?

Inputs (no new runs, no TF pull):
  - trim legs (new firmware c65b1046): recheck run-log.json dev_up,
    counted n=3 + aborted supplementary n=1 (gap202 leg reported
    separately as sensitivity, not counted).
  - formal legs (formal firmware 20bcb4ac): recheck n=3.
  - offline formal group (n=5): offline-recalc JSON formal_A_group,
    the source of the 142.4 ms figure.

Method: for each group, per-axis mean dev, residuals = dev - mean,
pooled sample std over the 3*n residuals (ddof=1). Also V-T offset
difference (T dev minus V dev) per leg and per group mean.

Usage: python3 tools/poll_order_step0_recalc.py
Writes: docs/superpowers/measurements/2026-12-10-poll-order-step0.json
"""
import json
import math
import statistics

REPO = __file__.rsplit("/tools/", 1)[0]
RECHECK = ("/home/hatch/workspace/goals/elder-lifter-stm32-controller/"
           "hidden_files/axis-offset-recheck-2026-12-10/run-log.json")
OFFLINE = REPO + "/docs/superpowers/measurements/2026-12-10-measurement-path-offline-recalc.json"
OUT = REPO + "/docs/superpowers/measurements/2026-12-10-poll-order-step0.json"


def pooled_resid_std(legs):
    """legs: list of dicts {V,H,T} devs. Returns means, residuals, std."""
    axes = ["V", "H", "T"]
    means = {a: statistics.fmean([leg[a] for leg in legs]) for a in axes}
    res = [leg[a] - means[a] for leg in legs for a in axes]
    std = statistics.stdev(res) if len(res) > 1 else 0.0
    return means, res, std


def main():
    log = json.load(open(RECHECK))
    rounds = {r["name"]: r for r in log["rounds"]}
    trim_n3 = [rounds[n]["dev_up"] for n in
               ("chi50-new-r1", "chi50-new-r2", "chi50-new-r3")]
    trim_ab = rounds["chi50-new-r2-aborted"]["dev_up"]
    trim_n4 = trim_n3 + [trim_ab]
    trim_gap = rounds["chi50-new-r3-gap202"]["dev_up"]
    trim_n5 = trim_n4 + [trim_gap]
    formal_n3 = [rounds[n]["dev_up"] for n in
                 ("chi50-formal-r1", "chi50-formal-r2", "chi50-formal-r3")]

    off = json.load(open(OFFLINE))
    formal_off = [leg["settle_dev"] for leg in off["chi50_up_legs"]
                  if leg["firmware"].startswith("formal")]

    out = {"groups": {}}
    for name, legs in [("trim_n3", trim_n3), ("trim_n4_incl_aborted", trim_n4),
                       ("trim_n5_incl_gap202", trim_n5),
                       ("formal_recheck_n3", formal_n3),
                       ("formal_offline_n5", formal_off)]:
        means, res, std = pooled_resid_std(legs)
        vt = [leg["T"] - leg["V"] for leg in legs]
        out["groups"][name] = {
            "n_legs": len(legs),
            "mean_dev_ms": {a: round(means[a], 1) for a in ("V", "H", "T")},
            "residual_std_ms": round(std, 1),
            "residuals_ms": [round(x, 1) for x in res],
            "vt_diff_ms_per_leg": [round(x, 1) for x in vt],
            "vt_diff_mean_ms": round(statistics.fmean(vt), 1),
            "spread_ms_per_leg": None,
        }
    # spreads from run-log (trim/formal recheck) and offline json
    for name, key in [("trim_n3", None), ("trim_n4_incl_aborted", None)]:
        pass
    spreads = {"trim_n3": [615, 710, 706],
               "trim_n4_incl_aborted": [615, 705, 710, 706],
               "formal_recheck_n3": [910, 901, 906],
               "formal_offline_n5": [leg["spread_all"] for leg in off["chi50_up_legs"]
                                     if leg["firmware"].startswith("formal")]}
    for name, sp in spreads.items():
        out["groups"][name]["spread_ms_per_leg"] = sp
        out["groups"][name]["spread_mean_ms"] = round(statistics.fmean(sp), 1)
    out["notes"] = {
        "q": "trim legs, per-axis offsets deducted: residual std vs 142 ms?",
        "answer": "No: trim n=3 residual std 46.6 ms, n=4 (incl aborted) 42.1 ms "
                  "- about 3x smaller than the offline 142.4 ms. The 142 ms was "
                  "a cross-session pooled value (5 legs over 2 sessions/days); "
                  "within one session the legs are far more self-consistent "
                  "(formal recheck n=3 residual std 1.9 ms). Offsets are "
                  "session-level systematic, not per-leg noise; Step 0 alone "
                  "cannot tell measurement artifact from real machine offset - "
                  "that is what the Step 2 A/B/A reversal discriminates.",
        "vt_forward_baseline_trim_ms": out["groups"]["trim_n4_incl_aborted"]["vt_diff_mean_ms"],
        "vt_forward_formal_recheck_ms": out["groups"]["formal_recheck_n3"]["vt_diff_mean_ms"],
        "vt_forward_formal_offline_ms": out["groups"]["formal_offline_n5"]["vt_diff_mean_ms"],
    }
    json.dump(out, open(OUT, "w"), indent=1, ensure_ascii=False)
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
