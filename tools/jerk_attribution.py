#!/usr/bin/env python3
"""Jerk sampling-phase attribution (spec Sec.60, Refs #4).

Calibre verbatim Sec.54.1.2: primary jerk gate 950 unchanged, attribution
never rewrites the primary leg verdict; it only decides whether a B-arm
jerk exceedance counts as a new V-smooth FAIL type. Baseline is the A arm
same traj-dir cell (3 legs; same bin runtime, A=happ0+vdec0 is the control,
equivalent of Sec.54 A+B-off). Conditions (freshness_v2.attribute_jerk):
baseline clean, cruise<=25, duty equivalence (mean diff<=1.0, sd<=A median
+1.0, step p95<=A median+0.5), robust 300ms-lag jerk<=950, same-leg
delay<=500/pause=0/CV<=0.15/no reverse, whole-batch cap 2 legs.
If the A cell already has a jerk exceedance the type is pre-existing
(Sec.59.3 same-type) and B legs in that cell are not new, cap unused.

CLI: jerk_attribution.py <batch_dir> <label:traj:arm> [...]
  reads <label>-summary.json, <label>-hostscore.json,
  captures/<label>.jsonl in batch_dir; prints per-leg JSON lines.
"""
import json, sys
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
import freshness_v2 as fv
import panel_score as ps

JERK_GATE = fv.JERK_GATE
CAP = fv.ATTRIBUTION_CAP


def decide(legs):
    """legs in run order; each dict needs arm/traj/dir/jerk + attribution
    fields. Returns copies with jerk_class/new_fail_type/attribution_why."""
    out = [dict(l) for l in legs]
    attributed = 0
    for o in out:
        o["attribution_why"] = []
        if o["jerk"] is None or o["jerk"] <= JERK_GATE:
            o["jerk_class"] = "under_gate"
            o["new_fail_type"] = False
            continue
        if o["arm"] != "B":
            o["jerk_class"] = "baseline_fail_type"
            o["new_fail_type"] = False
            continue
        base = [l for l in legs if l["arm"] == "A"
                and l["traj"] == o["traj"] and l["dir"] == o["dir"]]
        if any(b["jerk"] is not None and b["jerk"] > JERK_GATE for b in base):
            o["jerk_class"] = "same_type_preexisting"
            o["new_fail_type"] = False
            continue
        if len(base) != 3:
            o["jerk_class"] = "new_fail_type"
            o["new_fail_type"] = True
            o["attribution_why"] = [f"baseline legs {len(base)} != 3"]
            continue
        ok, why = fv.attribute_jerk(o, base, attributed)
        o["attribution_why"] = why
        if ok:
            attributed += 1
            o["jerk_class"] = "attributed_sampling_phase"
            o["new_fail_type"] = False
        else:
            o["jerk_class"] = "new_fail_type"
            o["new_fail_type"] = True
    return out


def collect(batch_dir, specs):
    legs = []
    for spec in specs:
        label, traj, arm = spec.split(":")
        summary = json.load(open(f"{batch_dir}/{label}-summary.json"))
        host = json.load(open(f"{batch_dir}/{label}-hostscore.json"))
        rows, _ev, _sc, _bad, _b = ps.load(f"{batch_dir}/captures/{label}.jsonl")
        segs = [s for s in host["segments"] if not s["home"]][-2:]
        for sleg, seg in zip(summary["legs"], segs):
            m = fv.leg_metrics(rows, seg["i0"], seg["i1"], seg["eff"][0])
            legs.append({
                "label": label, "arm": arm, "traj": traj, "dir": sleg["dir"],
                "jerk": sleg["jerk"], "jerk_robust": m["jerk_robust"],
                "cruise_n": seg["v_seg_smoothness"]["cruise_samples"],
                "duty_mean": m["duty_mean"], "duty_sd": m["duty_sd"],
                "duty_step_p95": m["duty_step_p95"],
                "delay_rev": sleg["delay_rev"], "pause_rev": sleg["pause_rev"],
                "cv": sleg["cv"],
                "reverse": not (seg.get("oracle_rev") or {})
                           .get("gates", {}).get("reverse", True),
            })
    return legs


def main():
    legs = decide(collect(sys.argv[1], sys.argv[2:]))
    for l in legs:
        print(json.dumps(l))
    new = [l for l in legs if l["new_fail_type"]]
    print(json.dumps({"new_fail_type_legs": len(new),
                      "attributed": sum(1 for l in legs
                                        if l["jerk_class"] ==
                                        "attributed_sampling_phase")}))


if __name__ == "__main__":
    main()
