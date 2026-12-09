#!/usr/bin/env python3
"""Batch 2b RED tests (spec 2026-12-09 section 6.1, step 1).

RED evidence: current per-sub-segment planning pooling CV for
panel/Chi 50% exceeds frozen 0.15 gate; phase planning analytic
CV=0 and Monte Carlo median <=0.08 / p95 <=0.15 at 50%.
D4 proposal pinned here pending user approval: Tmin=2000 ms
degeneration threshold, dv<1000, vV_raw<250.
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import replay_phase as rp


class CurrentPlanningRedTest(unittest.TestCase):
    def test_panel_chi_50_pooling_cv_red(self):
        for name in ("panel", "Chi"):
            for wps in rp.TRAJ[name]:
                cv = rp.current_pooling_cv(wps, 50)
                self.assertGreater(cv, 0.15, f"{name} poolCV={cv}")

    def test_panel_50_window_cv_red(self):
        cv, n = rp.current_window_cv(rp.TRAJ["panel"][0], 50)
        self.assertGreater(cv, 0.15)
        self.assertGreaterEqual(n, 20)

    def test_chi_window_cv_blind_spot_documented(self):
        # Slow T-set sub-segment lies outside phase progress
        # 0.2-0.8; frozen-window analytic CV does not capture it.
        cv, _ = rp.current_window_cv(rp.TRAJ["Chi"][0], 50)
        self.assertLess(cv, 0.15)


class PhasePlanningTest(unittest.TestCase):
    def test_spec_table_values(self):
        p = rp.phase_plan(rp.TRAJ["panel"][0], 50)
        self.assertAlmostEqual(p["t_phase"], 12.70, places=2)
        self.assertAlmostEqual(p["vV"], 952, delta=1)
        self.assertAlmostEqual(p["vH"], 900, delta=1)
        p = rp.phase_plan(rp.TRAJ["Chi"][0], 50)
        self.assertAlmostEqual(p["t_phase"], 5.08, places=2)
        self.assertAlmostEqual(p["vV"], 772, delta=1)

    def test_t_cap_not_scaled(self):
        for pct in (30, 50, 100):
            p = rp.phase_plan(rp.TRAJ["panel"][0], pct)
            self.assertLessEqual(p["vT"], 80.0)

    def test_mc_50_green(self):
        for name in ("panel", "Chi"):
            for wps in rp.TRAJ[name]:
                mc = rp.mc_phase_cv(rp.phase_plan(wps, 50), 50,
                                    runs=200)
                self.assertLessEqual(mc["median"], 0.08, name)
                self.assertLessEqual(mc["p95"], 0.15, name)

    def test_panel_h_retract_v_position(self):
        p = rp.phase_plan(rp.TRAJ["panel"][0], 50)
        v_at_h0 = 1878 + p["vV"] * (6023 / p["vH"])
        self.assertAlmostEqual(v_at_h0, 8246, delta=10)


class LeadAndDegenerationTest(unittest.TestCase):
    def test_lead_h_infeasible_for_h_setter(self):
        p = rp.phase_plan(rp.TRAJ["panel"][0], 50)
        off, lead, spread, slack, extend = rp.lead_model(p, 50)
        self.assertGreater(lead[1], 0)
        self.assertAlmostEqual(slack[1], 0.0, places=6)
        self.assertGreater(extend, 0)

    def test_d4_degeneration_set(self):
        deg = {(name, pct, label)
               for name, pair in rp.TRAJ.items()
               for pct in (30, 50, 100)
               for label, wps in (("up", pair[0]), ("down", pair[1]))
               if rp.phase_plan(wps, pct)["degenerate"]}
        self.assertEqual(deg, {("Small-step", 50, "down"),
                               ("Small-step", 100, "up"),
                               ("Small-step", 100, "down")})


class GlitchInjectionTest(unittest.TestCase):
    def test_cruise_burst_recovers(self):
        r = rp.inject_burst(8000, 952, 1, 5)
        self.assertFalse(r["fault"])
        self.assertEqual(r["age"], 0)

    def test_blind_burst_cuts(self):
        r = rp.inject_burst(1878 + 900, 952, -1, 10,
                            target=1878, pct=50)
        self.assertIsNotNone(r["cut_tick"])

    def test_burst15_faults(self):
        r = rp.inject_burst(8000, 952, 1, 15)
        self.assertTrue(r["fault"])


if __name__ == "__main__":
    unittest.main()
