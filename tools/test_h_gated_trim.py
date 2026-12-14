#!/usr/bin/env python3
"""Gated H reference delay test (spec Sec.34, Refs #4).

hgtrim: runtime ms, default 0=off (tick-equivalent), clamp -800..0.
Added to H eff lead only for long phase geometry
(dv>=8000 counts AND t_raw>=9000 ms); Chi geometry must not hit.
Joint with tgtrim=-400 (Sec.33) judged in ABAB.
Run: python3 -m unittest tools.test_h_gated_trim -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(dv, t_raw):
    return dv >= 8000.0 and t_raw >= 9000.0


def eff_h(lead, gated_trim, htrim, hgtrim, dv, t_raw):
    hg = min(0.0, max(-800.0, hgtrim))
    v = lead + gated_trim + htrim + (hg if gate(dv, t_raw) else 0.0)
    return min(5200.0, max(-2000.0, v))


class TestModel(unittest.TestCase):
    def test_panel_geometry_hits_both_directions(self):
        self.assertTrue(gate(12080, 12766))
        self.assertEqual(eff_h(0, 0, 450, -400, 12080, 12766), 50.0)

    def test_chi_geometry_misses(self):
        self.assertFalse(gate(3921, 5079))
        self.assertEqual(eff_h(0, -68, 450, -400, 3921, 5079), 382.0)

    def test_other_trajectories_miss(self):
        self.assertFalse(gate(7788, 5563))   # Siu
        self.assertFalse(gate(6224, 6000))   # Moon
        self.assertFalse(gate(2500, 2500))   # Small
        self.assertFalse(gate(12080, 6758))  # panel 100% t_raw short

    def test_boundary_quadrants(self):
        self.assertTrue(gate(8000, 9000))
        self.assertFalse(gate(7999, 9000))
        self.assertFalse(gate(8000, 8999))
        self.assertFalse(gate(7999, 8999))

    def test_default_zero_equivalent_and_clamp(self):
        self.assertEqual(eff_h(10, 0, 450, 0, 12080, 12766), 460.0)
        self.assertEqual(eff_h(0, 0, 450, 300, 12080, 12766), 450.0)
        self.assertEqual(eff_h(0, 0, 450, -2000, 12080, 12766), -350.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_h_gated_trim_ms = -400.0f", SRC)
        self.assertIn("Actuator_Get_H_Gated_Trim", SRC)
        self.assertIn("Actuator_Set_H_Gated_Trim", SRC)
        self.assertIn("Actuator_Get_H_Gated_Trim", HDR)
        self.assertIn("Actuator_Set_H_Gated_Trim", HDR)

    def test_gate_and_action_point(self):
        self.assertIn("cc_h_gated_trim_ms", SRC.split("eff[1]=")[1][:300])

    def test_debug_command_and_pid_print(self):
        self.assertIn('"hgtrim?"', DBG)
        self.assertIn('"hgtrim:"', DBG)
        self.assertIn("hgtrim=", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
