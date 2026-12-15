#!/usr/bin/env python3
"""Short-dv V-down terminal eligibility + bias test (spec Sec.37, Refs #4).

vdownbias: runtime counts, adopted default 10 (0=off tick-equivalent: Chi down
terminal cap/cut ineligible, V driven to hard bottom), clamp 0..120.
>0 inside the gate (phase active, V axis, dir<0, ph_plan.dv<6000,
rem_along in [-100,2000]) grants terminal eligibility and adds the
bias to the V-down cut threshold v*0.12+35*cc_v_scale+vdownbias.
Panel dv=12080 and V-up are outside the gate.
Run: python3 -m unittest tools.test_v_down_bias -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def clamp_bias(v):
    return min(120.0, max(0.0, v))


def gate(vdownbias, axis, direction, dv, rem_along, ph_active=True):
    return (ph_active and axis == 0 and direction < 0 and dv < 6000.0
            and clamp_bias(vdownbias) > 0.0
            and -100.0 <= rem_along <= 2000.0)


def cut_threshold(vdownbias, axis, direction, dv, rem_along, v_along,
                  scale=1.0):
    bias = 35.0 * scale
    if gate(vdownbias, axis, direction, dv, rem_along):
        bias += clamp_bias(vdownbias)
    return v_along * 0.12 + bias


class TestModel(unittest.TestCase):
    def test_chi_down_gate_grants_and_adds_bias(self):
        # Chi dv=3922 down approach: eligible, threshold +10 at dose 10
        self.assertTrue(gate(10, 0, -1, 3922, 500))
        self.assertEqual(cut_threshold(10, 0, -1, 3922, 500, 450),
                         450 * 0.12 + 35.0 + 10.0)

    def test_panel_outside_gate(self):
        # panel dv=12080: no eligibility grant, no bias, any dose
        self.assertFalse(gate(10, 0, -1, 12080, 500))
        self.assertEqual(cut_threshold(10, 0, -1, 12080, 500, 740),
                         740 * 0.12 + 35.0)

    def test_up_and_other_axes_outside(self):
        self.assertFalse(gate(10, 0, 1, 3922, 500))    # V up untouched
        self.assertFalse(gate(10, 1, -1, 3922, 500))   # H
        self.assertFalse(gate(10, 2, -1, 3922, 500))   # T
        self.assertFalse(gate(10, 0, -1, 3922, 500, ph_active=False))

    def test_default_zero_equivalent(self):
        self.assertFalse(gate(0, 0, -1, 3922, 500))
        for v in (0, 350, 450, 740):
            self.assertEqual(cut_threshold(0, 0, -1, 3922, 500, v),
                             v * 0.12 + 35.0)

    def test_rem_window_and_dv_boundary(self):
        self.assertTrue(gate(10, 0, -1, 5999, 2000))
        self.assertFalse(gate(10, 0, -1, 6000, 500))
        self.assertFalse(gate(10, 0, -1, 3922, 2001))
        self.assertTrue(gate(10, 0, -1, 3922, -100))
        self.assertFalse(gate(10, 0, -1, 3922, -101))

    def test_clamp_0_to_120(self):
        self.assertEqual(clamp_bias(999), 120.0)
        self.assertEqual(clamp_bias(-5), 0.0)
        self.assertFalse(gate(-5, 0, -1, 3922, 500))


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_v_down_bias = 10.0f", SRC)  # adopted default Sec.37
        self.assertIn("Actuator_Get_V_Down_Bias", SRC)
        self.assertIn("Actuator_Set_V_Down_Bias", SRC)
        self.assertIn("b1_clamp(v,0.0f,120.0f)", SRC)
        self.assertIn("Actuator_Get_V_Down_Bias", HDR)
        self.assertIn("Actuator_Set_V_Down_Bias", HDR)

    def test_eligibility_gate_site(self):
        elig = SRC.split("static uint8_t ph_terminal_eligible")[1][:900]
        self.assertIn("cc_v_down_bias>0.0f", elig)
        # Sec.40: gate predicate factored into cc_v_down_gate_open
        # (old dv<6000 cliff retained as vdownmech=0 mode)
        self.assertIn("cc_v_down_gate_open()", elig)
        self.assertIn("ph_plan.dv<6000.0f", SRC)
        self.assertIn("i==0", elig)
        self.assertIn("dir<0", elig)

    def test_bias_action_point(self):
        cut_site = SRC.split("GLITCH CUT %s")[0][-1600:]
        self.assertIn("cc_v_down_bias", cut_site)
        self.assertIn("CC_V_DOWN_BIAS*cc_v_scale()", cut_site)
        self.assertIn("v_along*coast_t+bias", cut_site)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"vdownbias?"', DBG)
        self.assertIn('"vdownbias:"', DBG)
        self.assertIn("vdownbias=", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
