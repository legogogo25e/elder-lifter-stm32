#!/usr/bin/env python3
"""Static policy test for the T landing fix (spec 2026-12-08).

RED on HEAD 837f7b4: T shares the H approach cap (rem<700 zone that
always binds on the 312-count T span) and the per-tick still detector
misclassifies T slow motion as stall. After the fix: T has its own
terminal cap, T stall uses window net progress, V/H stall behaviour
is unchanged, terminal WARN degraded and NO_SYNC/N_FAULT are retained.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


class TiltLandingPolicyTest(unittest.TestCase):
    def test_t_cap_not_shared_h_700_zone(self):
        self.assertFalse(
            re.search(r"low=\(i==1\)\?18:28;\s*float cap=low\+rem_along\*0\.03f;\s*if\(rem_along<700", SRC),
            "T still shares H 700-count approach cap",
        )
        self.assertTrue("CC_T_" in SRC, "missing T-specific cap parameters")

    def test_t_stall_uses_window_net_progress(self):
        self.assertTrue(
            re.search(r"CC_T_STALL|b1_t_stall|t_stall_win", SRC),
            "missing T window net-progress stall detection",
        )

    def test_t_planning_not_speed_pct_scaled(self):
        # User correction 2026-12-08 17:57: T chases sync at its
        # calibrated safe maximum, independent of overall speed%.
        self.assertFalse(
            "b1_t_cruise(b1_speed_pct)" in SRC,
            "T planning still scales with speed%",
        )
        self.assertTrue("CC_T_MAX_POS_SPEED" in SRC, "missing T pos safe max")
        self.assertTrue("CC_T_MAX_NEG_SPEED" in SRC, "missing T neg safe max")
        self.assertTrue("CC_T_FF_" in SRC, "missing T duty feedforward params")

    def test_vh_still_detector_retained(self):
        self.assertTrue("b1_still[i]>=3" in SRC, "V/H still detector removed")

    def test_terminal_warn_and_position_unknown_faults_retained(self):
        self.assertTrue("TERMINAL WARN" in SRC)
        self.assertFalse(re.search(r'gl_enter_fault\([^;]*"(?:overshoot|retry-exhausted)"', SRC))
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"NO_SYNC"', SRC))
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"N_FAULT"', SRC))


if __name__ == "__main__":
    unittest.main(verbosity=2)
