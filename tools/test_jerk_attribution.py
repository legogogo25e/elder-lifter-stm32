#!/usr/bin/env python3
"""Spec Sec.60 jerk sampling-phase attribution wrapper tests (Refs #4).
Calibre verbatim Sec.54.1.2 via freshness_v2.attribute_jerk; wrapper adds
per-cell same-type determination and run-order attribution cap counting."""
import sys, unittest
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
import jerk_attribution as ja

def leg(arm="B", traj="small", dir="up", jerk=1063, **kw):
    d = {"arm": arm, "traj": traj, "dir": dir, "jerk": jerk,
         "jerk_robust": 329, "cruise_n": 18, "duty_mean": 37.0,
         "duty_sd": 0.4, "duty_step_p95": 0.2, "delay_rev": 296,
         "pause_rev": 0, "cv": 0.091, "reverse": False}
    d.update(kw); return d

def baseline(jerk=230):
    return [leg(arm="A", jerk=jerk) for _ in range(3)]

class TestDecide(unittest.TestCase):
    def test_attributed_when_all_conditions(self):
        out = ja.decide(baseline() + [leg()])
        self.assertEqual(out[-1]["jerk_class"], "attributed_sampling_phase")
        self.assertFalse(out[-1]["new_fail_type"])

    def test_duty_step_not_equivalent_counts_new(self):
        # Sec.59 vd-b2-small up offline shape: step p95 1.1 vs A median 0.2
        out = ja.decide(baseline() + [leg(duty_step_p95=1.1)])
        self.assertEqual(out[-1]["jerk_class"], "new_fail_type")
        self.assertTrue(out[-1]["new_fail_type"])

    def test_same_type_preexisting_no_cap_use(self):
        legs = baseline(jerk=1000) + [leg(), leg(), leg()]
        out = ja.decide(legs)
        for o in out[3:]:
            self.assertEqual(o["jerk_class"], "same_type_preexisting")
            self.assertFalse(o["new_fail_type"])

    def test_cap_two_then_new(self):
        out = ja.decide(baseline() + [leg(), leg(), leg()])
        self.assertEqual([o["jerk_class"] for o in out[3:]],
                         ["attributed_sampling_phase",
                          "attributed_sampling_phase", "new_fail_type"])

    def test_under_gate_and_baseline_listing(self):
        out = ja.decide(baseline(jerk=1000) + [leg(jerk=900)])
        self.assertEqual(out[0]["jerk_class"], "baseline_fail_type")
        self.assertEqual(out[-1]["jerk_class"], "under_gate")
        self.assertFalse(any(o["new_fail_type"] for o in out))

    def test_other_cell_baseline_not_mixed(self):
        legs = baseline() + [leg(traj="chi", jerk=1000, duty_step_p95=9.9)]
        out = ja.decide(legs)  # no A chi baseline -> cannot attribute
        self.assertEqual(out[-1]["jerk_class"], "new_fail_type")

if __name__ == "__main__":
    unittest.main()
