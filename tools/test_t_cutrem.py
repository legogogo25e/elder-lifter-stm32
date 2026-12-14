#!/usr/bin/env python3
"""Geometry-gated fixed-rem T terminal cut test (spec Sec.36, Refs #4).

tcutrem: runtime counts, adopted default 4 (0=off, tick-equivalent
to the rem<=v*0.15+3 formula), clamp 0..8. Inside the long-phase gate
(dv>=8000 AND t_raw>=9000, same as tgtrim/hgtrim) the T terminal
cut threshold becomes fixed rem_along<=tcutrem; outside the gate
(Chi/Small/seg) the formula is unchanged.
Run: python3 -m unittest tools.test_t_cutrem -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(dv, t_raw):
    return dv >= 8000.0 and t_raw >= 9000.0


def t_cut_threshold(tcutrem, dv, t_raw, v_along):
    """Mirror of the firmware threshold selection for the T axis."""
    tcr = min(8.0, max(0.0, tcutrem))
    if tcr > 0.0 and gate(dv, t_raw):
        return tcr
    return v_along * 0.15 + 3.0


class TestModel(unittest.TestCase):
    def test_panel_gate_fixed_rem_regardless_of_v(self):
        # panel dv=12080 t_raw~12766: threshold pinned at 4 even when
        # the single-tick v lottery would give 6..10.5
        for v in (20, 30, 40, 50):
            self.assertEqual(t_cut_threshold(4, 12080, 12766, v), 4.0)

    def test_chi_gate_outside_formula_unchanged(self):
        # Chi dv=3921 t_raw~5079: old formula for every v
        for v in (20, 30, 40, 50):
            self.assertEqual(t_cut_threshold(4, 3921, 5079, v),
                             v * 0.15 + 3.0)

    def test_other_geometries_miss(self):
        self.assertFalse(gate(7788, 5563))   # Siu
        self.assertFalse(gate(6224, 6000))   # Moon
        self.assertFalse(gate(2500, 2500))   # Small
        self.assertFalse(gate(12080, 6758))  # panel 100% t_raw short
        self.assertEqual(t_cut_threshold(4, 12080, 6758, 40), 9.0)

    def test_boundary_quadrants(self):
        self.assertEqual(t_cut_threshold(4, 8000, 9000, 40), 4.0)
        self.assertEqual(t_cut_threshold(4, 7999, 9000, 40), 9.0)
        self.assertEqual(t_cut_threshold(4, 8000, 8999, 40), 9.0)
        self.assertEqual(t_cut_threshold(4, 7999, 8999, 40), 9.0)

    def test_default_zero_equivalent(self):
        # tcutrem=0: formula everywhere, incl. inside the gate
        for v in (0, 20, 40, 50, 220):
            self.assertEqual(t_cut_threshold(0, 12080, 12766, v),
                             v * 0.15 + 3.0)

    def test_clamp_0_to_8(self):
        self.assertEqual(t_cut_threshold(99, 12080, 12766, 20), 8.0)
        self.assertEqual(t_cut_threshold(8, 12080, 12766, 20), 8.0)
        # negative clamps to 0 = off = formula
        self.assertEqual(t_cut_threshold(-3, 12080, 12766, 40), 9.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_t_cut_rem = 4.0f", SRC)
        self.assertIn("Actuator_Get_T_Cut_Rem", SRC)
        self.assertIn("Actuator_Set_T_Cut_Rem", SRC)
        self.assertIn("b1_clamp(v,0.0f,8.0f)", SRC)
        self.assertIn("Actuator_Get_T_Cut_Rem", HDR)
        self.assertIn("Actuator_Set_T_Cut_Rem", HDR)

    def test_gate_and_action_point(self):
        # threshold selection sits at the cut site in b1_axis_duty,
        # gated on the stored phase plan geometry, T axis only
        cut_site = SRC.split("GLITCH CUT %s")[0][-1200:]
        self.assertIn("cc_t_cut_rem", cut_site)
        self.assertIn("ph_plan.dv>=8000.0f", cut_site)
        self.assertIn("ph_plan.t_raw_ms>=9000.0f", cut_site)
        self.assertIn("i==2", cut_site)
        # old formula retained as the fallback threshold
        self.assertIn("v_along*coast_t+bias", cut_site)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"tcutrem?"', DBG)
        self.assertIn('"tcutrem:"', DBG)
        self.assertIn("tcutrem=", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
