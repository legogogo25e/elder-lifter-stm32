#!/usr/bin/env python3
"""Gated H reference delay test (spec Sec.38, Refs #4).

hdelay: runtime ms, default -300 adopted 2026-12-15 (0=off), clamp -600..0.
Added to H eff lead AFTER extend (hadv position, V/T unchanged)
only for dv<6000 AND H path>=4000 AND pct>=50 (Chi class);
Small/panel/Chi30/Siu/Moon must miss.
Run: python3 -m unittest tools.test_h_delay -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(dv, path_h, pct):
    return dv < 6000.0 and path_h >= 4000.0 and pct >= 50.0


def eff_h_after_extend(eff, hdelay, dv, path_h, pct):
    hd = min(0.0, max(-600.0, hdelay))
    v = eff + (hd if gate(dv, path_h, pct) else 0.0)
    return min(5200.0, max(-2000.0, v))


class TestModel(unittest.TestCase):
    def test_chi50_and_chi100_hit_both_directions(self):
        self.assertTrue(gate(3922, 4571, 50))
        self.assertTrue(gate(3922, 4571, 100))
        self.assertEqual(eff_h_after_extend(-834, -300, 3922, 4571, 50), -1134.0)
        self.assertEqual(eff_h_after_extend(3905, -300, 3922, 4571, 50), 3605.0)

    def test_small_panel_chi30_miss(self):
        self.assertFalse(gate(2500, 2500, 50))    # Small
        self.assertFalse(gate(12080, 11489, 50))  # panel
        self.assertFalse(gate(3922, 4571, 30))    # Chi30
        self.assertFalse(gate(7788, 0, 50))       # Siu dv
        self.assertFalse(gate(6224, 0, 50))       # Moon dv
        self.assertEqual(eff_h_after_extend(900, -300, 2500, 2500, 50), 900.0)

    def test_boundary_quadrants(self):
        self.assertTrue(gate(5999, 4000, 50))
        self.assertFalse(gate(6000, 4000, 50))
        self.assertFalse(gate(5999, 3999, 50))
        self.assertFalse(gate(5999, 4000, 49))

    def test_default_zero_equivalent_and_clamp(self):
        self.assertEqual(eff_h_after_extend(-834, 0, 3922, 4571, 50), -834.0)
        self.assertEqual(eff_h_after_extend(-834, 300, 3922, 4571, 50), -834.0)
        self.assertEqual(eff_h_after_extend(-834, -2000, 3922, 4571, 50), -1434.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_h_delay_ms = -300.0f", SRC)
        self.assertIn("Actuator_Get_H_Delay", SRC)
        self.assertIn("Actuator_Set_H_Delay", SRC)
        self.assertIn("Actuator_Get_H_Delay", HDR)
        self.assertIn("Actuator_Set_H_Delay", HDR)
        self.assertIn("b1_clamp(v,-600.0f,0.0f)", SRC)

    def test_gate_and_action_point_after_extend(self):
        seg = SRC.split("extend_ms=extend;")[0]
        tail = seg[-1200:]
        self.assertIn("cc_h_delay_ms", tail)
        self.assertIn("out->dv<6000.0f", tail)
        self.assertIn("out->path[1]>=4000.0f", tail)
        self.assertIn("pct>=50.0f", tail)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"hdelay?"', DBG)
        self.assertIn('"hdelay:"', DBG)
        self.assertIn("hdelay=", SRC)


if __name__ == "__main__":
    unittest.main()
