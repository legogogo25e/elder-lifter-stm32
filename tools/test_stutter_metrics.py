#!/usr/bin/env python3
"""Stutter metrics in host scoring test (spec Sec.31, Refs #4).

axis_stutter_metrics: per-axis zero-increment %, 300 ms velocity
ripple % ((p95-p5)/median, index percentile), duty-valley %
(|duty| < 50% of median |duty|), by axis-progress phase
(start [0,.25), cruise [.25,.75), terminal [.75,1.01)), duty!=0
ticks only, travel <150 counts -> None, phase n<8 -> None.
Record-only: no pass/fail gate fields.
Run: python3 -m unittest tools.test_stutter_metrics -v
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import panel_score as ps

ROOT = pathlib.Path(__file__).resolve().parents[1]


def make_rows(pos, duty, ax=0):
    rows = []
    for k, (p, d) in enumerate(zip(pos, duty)):
        full_pos = [0.0, 0.0, 0.0]
        full_out = [0.0, 0.0, 0.0]
        full_pos[ax] = float(p)
        full_out[ax] = float(d)
        rows.append({"tick": k * 100, "up": k * 100, "line": k,
                     "pos": full_pos, "tgt": [0, 0, 0],
                     "out": full_out, "err": [0, 0, 0]})
    return rows


class StutterMetricsTest(unittest.TestCase):
    def cruise_case(self):
        # pos[k]=100k, k=0..41; start=median(0,100,200)=100, eff=4100,
        # dist=4000. Cruise prog [.25,.75) <=> k=11..30 (n=20).
        # Plateaus at k=15,25 (pos held, next tick +200 catch-up):
        # zero increments 2/20 = 10%. 300ms velocities: 667 x2,
        # 1000 x16, 1333 x2 -> p5 idx1=667, p95 idx19=1333,
        # median 1000 -> ripple 66.67%. Duty 8 on 4 cruise ticks,
        # 40 elsewhere -> median 40, valley (<20) 4/20 = 20%.
        pos = [100 * k for k in range(42)]
        pos[15] = pos[14]
        pos[25] = pos[24]
        duty = [40] * 42
        for k in (12, 17, 22, 27):
            duty[k] = 8
        rows = make_rows(pos, duty)
        return ps.axis_stutter_metrics(rows, 0, 41, 0, 4100, anchor=4100)

    def test_cruise_known_values(self):
        m = self.cruise_case()
        c = m["cruise"]
        self.assertEqual(c["n_ticks"], 20)
        self.assertEqual(c["zero_inc_pct"], 10.0)
        self.assertAlmostEqual(c["ripple300_pct"], 66.67, places=2)
        self.assertEqual(c["duty_low_pct"], 20.0)
        self.assertEqual(c["duty_med"], 40.0)
        self.assertEqual(c["vel300_med"], 1000.0)
        self.assertEqual(c["n_vel300"], 20)

    def test_start_and_terminal_phases(self):
        m = self.cruise_case()
        # start k=1..10, terminal k=31..41; constant increments/duty
        self.assertEqual(m["start"]["n_ticks"], 10)
        self.assertEqual(m["start"]["zero_inc_pct"], 0.0)
        self.assertEqual(m["start"]["duty_low_pct"], 0.0)
        self.assertEqual(m["terminal"]["n_ticks"], 11)
        self.assertEqual(m["terminal"]["zero_inc_pct"], 0.0)

    def test_negative_direction_axis(self):
        # pos[k]=4100-100k, eff=0, start=4000, dist=-4000;
        # cruise k=11..30, duty -40 constant.
        pos = [4100 - 100 * k for k in range(42)]
        rows = make_rows(pos, [-40] * 42)
        m = ps.axis_stutter_metrics(rows, 0, 41, 0, 0, anchor=0)
        c = m["cruise"]
        self.assertEqual(c["n_ticks"], 20)
        self.assertEqual(c["zero_inc_pct"], 0.0)
        self.assertEqual(c["ripple300_pct"], 0.0)
        self.assertEqual(c["duty_low_pct"], 0.0)
        self.assertEqual(c["duty_med"], 40.0)

    def test_short_travel_is_none(self):
        pos = [100 + k for k in range(42)]
        rows = make_rows(pos, [40] * 42)
        m = ps.axis_stutter_metrics(rows, 0, 41, 2, 200, anchor=141)
        for phase in ("start", "cruise", "terminal"):
            self.assertEqual(m[phase]["n_ticks"], 0)
            self.assertIsNone(m[phase]["zero_inc_pct"])
            self.assertIsNone(m[phase]["ripple300_pct"])
            self.assertIsNone(m[phase]["duty_low_pct"])

    def test_insufficient_samples_is_none(self):
        # 6 ticks only: cruise n<8 -> percentages None, n recorded
        pos = [0, 500, 1000, 1500, 2000, 2500]
        rows = make_rows(pos, [40] * 6)
        m = ps.axis_stutter_metrics(rows, 0, 5, 0, 4000, anchor=2500)
        self.assertLess(m["cruise"]["n_ticks"], 8)
        self.assertIsNone(m["cruise"]["zero_inc_pct"])
        self.assertIsNone(m["cruise"]["ripple300_pct"])
        self.assertIsNone(m["cruise"]["duty_low_pct"])

    def test_zero_duty_ticks_excluded(self):
        pos = [100 * k for k in range(42)]
        duty = [40] * 42
        for k in range(11, 16):  # 5 cruise ticks duty=0
            duty[k] = 0
        rows = make_rows(pos, duty)
        m = ps.axis_stutter_metrics(rows, 0, 41, 0, 4100, anchor=4100)
        self.assertEqual(m["cruise"]["n_ticks"], 15)
        self.assertEqual(m["cruise"]["duty_low_pct"], 0.0)

    def test_record_only_no_gate_fields(self):
        m = self.cruise_case()
        for phase in m.values():
            for key in phase:
                self.assertNotIn("pass", key)
                self.assertNotIn("gate", key)
                self.assertNotIn("fail", key)

    def test_panel_score_wiring(self):
        src = (ROOT / "tools/panel_score.py").read_text(encoding="utf-8")
        self.assertIn('rep["stutter"]', src)
        self.assertIn("record-only", src)


if __name__ == "__main__":
    unittest.main()
