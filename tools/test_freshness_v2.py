#!/usr/bin/env python3
"""Freshness v2 host tests (spec Sec.54, Refs #4): motion-window hist,
robust jerk, duty equivalence, sampling-phase attribution, bounds lock,
bin ceiling. RED before tools/freshness_v2.py exists."""
import sys, unittest
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
import freshness_v2 as fv

def leg(**kw):
    d = {"jerk": 380.0, "jerk_robust": 240.0, "cruise_n": 16,
         "duty_mean": -30.8, "duty_sd": 2.0, "duty_step_p95": 2.5,
         "delay_rev": 300, "pause_rev": 0, "cv": 0.07, "reverse": False}
    d.update(kw); return d

BASE = [leg(), leg(jerk=399, duty_mean=-31.6, duty_sd=2.7),
        leg(jerk=375, duty_mean=-30.6), leg(jerk=380)]  # A x3 + B-off

class TestHist(unittest.TestCase):
    def test_p95_bucket(self):
        # 100 frames: 90 in <=250 bucket, 10 in <=500 -> p95 bucket 500
        self.assertEqual(fv.hist_p95_bucket([0,0,0,0,0,90,10,0]), 500)
        self.assertEqual(fv.hist_p95_bucket([0,0,0,0,96,4,0,0]), 150)
        self.assertIsNone(fv.hist_p95_bucket([0]*8))

class TestRobustJerk(unittest.TestCase):
    def _rows(self, steps):
        rows, pos = [], 3000.0
        for i, s in enumerate(steps):
            rows.append({"tick": i*100, "pos": [pos, 0, 0],
                         "out": [-30.0, 0, 0], "tgt": [500, 0, 0],
                         "err": [0, 0, 0], "up": i*100, "line": i})
            pos += s
        return rows
    def test_double_step_phase_robust_low(self):
        # single/double-step alternation (encoder ~300ms rhythm)
        steps = [-70, -70, -140] * 12
        r = fv.leg_metrics(self._rows(steps), 0, len(steps)-1, 500)
        self.assertIsNotNone(r["jerk_robust"])
        self.assertLess(r["jerk_robust"], 950)
    def test_true_oscillation_robust_high(self):
        steps = [-20, -160] * 18  # real velocity oscillation 300ms scale
        r = fv.leg_metrics(self._rows(steps), 0, len(steps)-1, 500)
        self.assertGreater(r["jerk_robust"], 950)

class TestAttribution(unittest.TestCase):
    def test_attributed_when_all_conditions(self):
        ok, why = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416), BASE, 0)
        self.assertTrue(ok, why)
    def test_no_attribution_baseline_dirty(self):
        bad = [leg(jerk=1000)] + BASE[1:]
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416), bad, 0)
        self.assertFalse(ok)
    def test_no_attribution_long_cruise(self):
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416, cruise_n=40), BASE, 0)
        self.assertFalse(ok)
    def test_no_attribution_duty_jitter(self):
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416, duty_sd=5.0), BASE, 0)
        self.assertFalse(ok)
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416, duty_mean=-28.0), BASE, 0)
        self.assertFalse(ok)
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416, duty_step_p95=4.0), BASE, 0)
        self.assertFalse(ok)
    def test_no_attribution_robust_high(self):
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=1200), BASE, 0)
        self.assertFalse(ok)
    def test_no_attribution_other_gate_fail(self):
        for kw in ({"pause_rev": 1}, {"cv": 0.2}, {"delay_rev": 600},
                   {"reverse": True}):
            ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416, **kw), BASE, 0)
            self.assertFalse(ok, kw)
    def test_attribution_cap_two(self):
        ok, _ = fv.attribute_jerk(leg(jerk=1110, jerk_robust=416), BASE, 2)
        self.assertFalse(ok)
    def test_no_attribution_needed_under_gate(self):
        ok, why = fv.attribute_jerk(leg(jerk=900), BASE, 0)
        self.assertFalse(ok)  # not an exceedance; nothing to attribute

class TestBoundsAndBin(unittest.TestCase):
    def test_lock_bounds_formula(self):
        a = [{"tick_p95": 101, "tick_max": 163, "bm_gap_max": 163,
              "frame_p95": [175.0, 200.0, 173.0],
              "age_p95": [293, 268, 167]}] * 3
        b = fv.lock_bounds(a)
        self.assertEqual(b["tick_p95_bound"], 106)      # +max(5, range)
        self.assertEqual(b["tick_max_bound"], 183)      # +max(20, range)
        self.assertEqual(b["frame_p95_bound"], [185.0, 210.0, 183.0])
        self.assertEqual(b["age_p95_bound"], [303, 278, 177])
        self.assertEqual(b["bm_gap_bound"], 213)        # A max + 50
    def test_bin_ceiling(self):
        self.assertTrue(fv.bin_ok(129752))
        self.assertFalse(fv.bin_ok(130048))
        self.assertFalse(fv.bin_ok(131000))

if __name__ == "__main__":
    unittest.main()
