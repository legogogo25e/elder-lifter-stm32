#!/usr/bin/env python3
"""H terminal approach analyzer tests (spec Sec.56)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h_terminal import parse_capture, approaches, summarize

def bm(tick, v, h, t, ov=0.0, oh=0.0, ot=0.0, tv=0, th=0, tt=0):
    return f"BM,{tick},{v},{tv},{ov},0.0,{h},{th},{oh},0.0,{t},{tt},{ot},0.0"

def fr(tick, h_age_us=60000):
    return (f"FR,{tick},{tick//100},100000,10,30000,2,0,"
            f"11,{h_age_us},2,0,12,30000,2,0,-1,4670,5,1,0")

class TestApproaches(unittest.TestCase):
    def capture(self):
        lines = []
        # H neg approach to target 1000 from 1600, duty -20, cut at tick 1000
        for i, h in enumerate([1600, 1500, 1400, 1300, 1200, 1100, 1050]):
            tick = 400 + i * 100
            lines.append((tick / 1000.0, bm(tick, 500, h, 200, oh=-20.0, th=1000)))
            lines.append((tick / 1000.0, fr(tick)))
        lines.append((1.0, "GLITCH CUT H tick=1000 rem_along=50 v_along=300 age=0"))
        for i, h in enumerate([1030, 1010, 1005, 1005, 1005]):
            tick = 1100 + i * 100
            lines.append((tick / 1000.0, bm(tick, 500, h, 200, oh=0.0, th=1000)))
            lines.append((tick / 1000.0, fr(tick)))
        lines.append((1.6, "GLITCH DONE H tick=1600 rem=-5 settled"))
        return lines

    def test_single_approach_fields(self):
        rows = approaches(parse_capture(self.capture()))
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["dir"], -1)
        self.assertEqual(r["target_h"], 1000)
        self.assertEqual(r["cut_rem_along"], 50)
        self.assertEqual(r["cut_v_along"], 300)
        self.assertAlmostEqual(r["age_ms_at_cut"], 60.0)
        self.assertEqual(r["pwm_zero_tick"], 1100)
        self.assertAlmostEqual(r["coast_counts"], 45.0)  # 1050 -> 1005 along -dir
        self.assertAlmostEqual(r["err_h"], 5.0)
        self.assertFalse(r["rescue"])
        self.assertIn("entry_speed_500", r)
        self.assertIsNotNone(r["first_band_tick"])
        self.assertIsNotNone(r["last_band_tick"])

    def test_rescue_and_redrive_reason(self):
        lines = self.capture()
        lines.insert(0, (0.3, "GLITCH REDRIVE H tick=300 rem=600 budget=1 stall"))
        rows = approaches(parse_capture(lines))
        self.assertTrue(rows[0]["rescue"])
        self.assertEqual(rows[0]["redrive_reason"], "stall")

    def test_summarize_groups(self):
        rows = approaches(parse_capture(self.capture()))
        s = summarize(rows)
        self.assertEqual(s["n"], 1)
        self.assertIn("neg_normal", s["groups"])

if __name__ == "__main__":
    unittest.main()
