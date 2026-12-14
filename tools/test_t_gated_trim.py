#!/usr/bin/env python3
"""Gated T reference delay test (spec Sec.33, Refs #4).

tgtrim: runtime ms, default 0=off (tick-equivalent), clamp -800..0.
Added to T eff lead only for long phase geometry
(dv>=8000 counts AND t_raw>=9000 ms); Chi geometry must not hit.
Run: python3 -m unittest tools.test_t_gated_trim -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(dv, t_raw):
    return dv >= 8000.0 and t_raw >= 9000.0


def eff_t(lead, gated_trim, ttrim, tgtrim, dv, t_raw):
    tg = min(0.0, max(-800.0, tgtrim))
    v = lead + gated_trim + ttrim + (tg if gate(dv, t_raw) else 0.0)
    return min(1700.0, max(-1700.0, v))


class TestModel(unittest.TestCase):
    def test_panel_geometry_hits_both_directions(self):
        # panel dv=12080 t_raw~12766 up; down dv same, t_raw H-bound same
        self.assertTrue(gate(12080, 12766))
        self.assertEqual(eff_t(0, 0, 100, -400, 12080, 12766), -300.0)

    def test_chi_geometry_misses(self):
        self.assertFalse(gate(3921, 5079))
        self.assertEqual(eff_t(0, 484, 100, -400, 3921, 5079), 584.0)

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
        self.assertEqual(eff_t(10, 0, 100, 0, 12080, 12766), 110.0)
        # positive (advance) rejected by clamp to 0; below -800 clamped
        self.assertEqual(eff_t(0, 0, 100, 300, 12080, 12766), 100.0)
        self.assertEqual(eff_t(0, 0, 100, -2000, 12080, 12766), -700.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_t_gated_trim_ms = -400.0f", SRC)
        self.assertIn("Actuator_Get_T_Gated_Trim", SRC)
        self.assertIn("Actuator_Set_T_Gated_Trim", SRC)
        self.assertIn("-800.0f", SRC)
        self.assertIn("Actuator_Get_T_Gated_Trim", HDR)
        self.assertIn("Actuator_Set_T_Gated_Trim", HDR)

    def test_gate_and_action_point(self):
        self.assertIn("8000.0f", SRC)
        self.assertIn("9000.0f", SRC)
        self.assertIn("cc_t_gated_trim_ms", SRC.split("eff[2]=")[1][:300])

    def test_debug_command_and_pid_print(self):
        self.assertIn('"tgtrim?"', DBG)
        self.assertIn('"tgtrim:"', DBG)
        self.assertIn("tgtrim=", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
