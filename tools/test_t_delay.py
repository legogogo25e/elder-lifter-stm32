#!/usr/bin/env python3
"""Speed/geometry-gated T reference delay test (spec Sec.39, Refs #4).

tdelay: runtime ms, default 0 (adopted dose burned later), clamp -900..0.
Added to T eff lead AFTER extend (hdelay position, V/H unchanged)
only for V-up AND dv<6000 AND H path>=4000 AND T path>=150 AND pct>50
(Chi100 up); Chi50/30, Chi100 down, panel, Small must miss.
Run: python3 -m unittest tools.test_t_delay -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(up, dv, path_h, path_t, pct):
    return up and dv < 6000.0 and path_h >= 4000.0 and path_t >= 150.0 and pct > 50.0


def eff_t_after_extend(eff, tdelay, up, dv, path_h, path_t, pct):
    td = min(0.0, max(-900.0, tdelay))
    v = eff + (td if gate(up, dv, path_h, path_t, pct) else 0.0)
    return min(1700.0, max(-1700.0, v))


class TestModel(unittest.TestCase):
    def test_chi100_up_hits(self):
        self.assertTrue(gate(True, 3921, 4571, 208, 100))
        # planner recompute chiUp100 leadT=+567; dose -600 -> -33,
        # axisT 3593->4193 ms, vT 57.9->49.6 counts/s (soft cap 50)
        self.assertEqual(eff_t_after_extend(567, -600, True, 3921, 4571, 208, 100), -33.0)

    def test_chi50_chi30_down_panel_small_miss(self):
        self.assertFalse(gate(True, 3921, 4571, 208, 50))    # Chi50
        self.assertFalse(gate(True, 3921, 4571, 208, 30))    # Chi30
        self.assertFalse(gate(False, 3921, 4571, 208, 100))  # Chi100 down
        self.assertFalse(gate(True, 12080, 11489, 312, 100)) # panel100
        self.assertFalse(gate(True, 2500, 2500, 140, 100))   # Small100
        self.assertEqual(eff_t_after_extend(-152, -600, True, 3921, 4571, 208, 50), -152.0)

    def test_boundary_quadrants(self):
        self.assertTrue(gate(True, 5999, 4000, 150, 51))
        self.assertFalse(gate(True, 6000, 4000, 150, 100))
        self.assertFalse(gate(True, 5999, 3999, 150, 100))
        self.assertFalse(gate(True, 5999, 4000, 149, 100))
        self.assertFalse(gate(True, 5999, 4000, 150, 50))
        self.assertFalse(gate(False, 5999, 4000, 150, 100))

    def test_default_zero_equivalent_and_clamp(self):
        self.assertEqual(eff_t_after_extend(567, 0, True, 3921, 4571, 208, 100), 567.0)
        self.assertEqual(eff_t_after_extend(567, 300, True, 3921, 4571, 208, 100), 567.0)
        self.assertEqual(eff_t_after_extend(567, -2000, True, 3921, 4571, 208, 100), -333.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_t_delay_ms = 0.0f", SRC)
        self.assertIn("Actuator_Get_T_Delay", SRC)
        self.assertIn("Actuator_Set_T_Delay", SRC)
        self.assertIn("Actuator_Get_T_Delay", HDR)
        self.assertIn("Actuator_Set_T_Delay", HDR)
        self.assertIn("b1_clamp(v,-900.0f,0.0f)", SRC)

    def test_gate_and_action_point_after_extend(self):
        seg = SRC.split("extend_ms=extend;")[0]
        tail = seg[-1600:]
        self.assertIn("cc_t_delay_ms", tail)
        self.assertIn("term_dir[0]>0", tail)
        self.assertIn("out->dv<6000.0f", tail)
        self.assertIn("out->path[1]>=4000.0f", tail)
        self.assertIn("out->path[2]>=150.0f", tail)
        self.assertIn("pct>50.0f", tail)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"tdelay?"', DBG)
        self.assertIn('"tdelay:"', DBG)
        self.assertIn("tdelay=", SRC)


if __name__ == "__main__":
    unittest.main()
