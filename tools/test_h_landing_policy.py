#!/usr/bin/env python3
"""Static policy test for the H landing fix (spec 2026-12-08).

RED on HEAD 8af0a46: H approach cap is the shared rem<700 formula
(cap=18+rem*0.03), H cut uses raw single-tick velocity with the
v<=220 gate and coast_t=0.70/bias=20, replayed H+ landing errs
+23..+81 (6/8 outside +/-30). After the fix: H has direction-
specific terminal cap + gated velocity estimator + predictive-stop
cut with no v gate for H; V/T paths, terminal WARN degraded and
NO_SYNC/N_FAULT are retained.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


class HLandingPolicyTest(unittest.TestCase):
    def test_h_cap_direction_specific_not_shared_formula(self):
        self.assertFalse(
            "float cap=18+rem_along*0.03f; if(rem_along<700" in SRC,
            "H still uses shared rem<700 approach cap formula",
        )
        for macro in ("CC_H_POS_LOW", "CC_H_POS_K", "CC_H_POS_ZONE",
                      "CC_H_NEG_LOW", "CC_H_NEG_K", "CC_H_NEG_ZONE"):
            self.assertTrue(macro in SRC, f"missing {macro}")

    def test_h_cut_gated_estimator_no_v_gate(self):
        self.assertTrue("cc_h_vel" in SRC, "missing H gated velocity estimator")
        self.assertTrue("CC_H_POS_COAST_T" in SRC)
        self.assertTrue("CC_H_NEG_COAST_T" in SRC)
        self.assertFalse(
            "(i==0 || v_along<=220)" in SRC,
            "v<=220 gate still applies to H",
        )
        self.assertTrue(
            "(i!=2 || v_along<=220)" in SRC,
            "v gate must remain for T only",
        )

    def test_vt_paths_retained(self):
        self.assertTrue("CC_V_DOWN_LOW" in SRC, "V cut/coast params removed")
        self.assertTrue("CC_T_MAX_POS_SPEED" in SRC, "T sync-chase removed")
        self.assertTrue("b1_t_cap" in SRC, "T terminal cap removed")

    def test_terminal_warn_and_position_unknown_faults_retained(self):
        self.assertTrue("TERMINAL WARN" in SRC)
        self.assertFalse(re.search(r'gl_enter_fault\([^;]*"(?:overshoot|retry-exhausted)"', SRC))
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"NO_SYNC"', SRC))
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"N_FAULT"', SRC))


if __name__ == "__main__":
    unittest.main(verbosity=2)
