#!/usr/bin/env python3
"""vdownbias mechanism gate test (spec Sec.40, Refs #4).

vdownmech: runtime gate selector, default 1 = mechanism gate (adopted Sec.40); 0 = old dv<6000 gate
(tick-equivalent to adopted Sec.37 behaviour), 1 = mechanism gate
(V-down approach AND V final-leg delta >= -100 counts, i.e. reversed /
zero / sub-tolerance final leg where normal terminal eligibility is
absent during approach). Dose vdownbias=10 unchanged.
Run: python3 -m unittest tools.test_v_down_mech_gate -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def gate(mech, axis, direction, dv, final_leg_delta, rem_along,
         vdownbias=10, ph_active=True):
    if not (ph_active and axis == 0 and direction < 0 and vdownbias > 0
            and -100.0 <= rem_along <= 2000.0):
        return False
    if mech >= 0.5:
        return final_leg_delta >= -100.0
    return dv < 6000.0


class TestModel(unittest.TestCase):
    def test_mechanism_gate_covers_holdout(self):
        # Moon dv=6224 delta=0, Siu dv=7788 delta=0: old gate misses,
        # mechanism gate grants
        self.assertFalse(gate(0, 0, -1, 6224, 0, 500))
        self.assertTrue(gate(1, 0, -1, 6224, 0, 500))
        self.assertFalse(gate(0, 0, -1, 7788, 0, 500))
        self.assertTrue(gate(1, 0, -1, 7788, 0, 500))

    def test_mechanism_gate_keeps_chi(self):
        # Chi/revchi delta=+1 dv=3921: both gates grant
        self.assertTrue(gate(0, 0, -1, 3921, 1, 500))
        self.assertTrue(gate(1, 0, -1, 3921, 1, 500))

    def test_panel_and_small_outside_mechanism(self):
        # panel delta=-164, small delta=-1000: normal eligibility covers
        self.assertFalse(gate(1, 0, -1, 12080, -164, 500))
        self.assertFalse(gate(1, 0, -1, 2500, -1000, 500))
        # small was inside old gate (dropped by design, spec 40.1)
        self.assertTrue(gate(0, 0, -1, 2500, -1000, 500))

    def test_delta_boundary(self):
        self.assertTrue(gate(1, 0, -1, 9000, -100, 500))
        self.assertFalse(gate(1, 0, -1, 9000, -101, 500))
        self.assertTrue(gate(1, 0, -1, 9000, 50, 500))

    def test_up_other_axes_rem_window(self):
        self.assertFalse(gate(1, 0, 1, 6224, 0, 500))
        self.assertFalse(gate(1, 1, -1, 6224, 0, 500))
        self.assertFalse(gate(1, 2, -1, 6224, 0, 500))
        self.assertFalse(gate(1, 0, -1, 6224, 0, 2001))
        self.assertFalse(gate(1, 0, -1, 6224, 0, -101))
        self.assertTrue(gate(1, 0, -1, 6224, 0, 2000))
        self.assertFalse(gate(1, 0, -1, 6224, 0, 500, ph_active=False))
        self.assertFalse(gate(1, 0, -1, 6224, 0, 500, vdownbias=0))


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_v_down_mech = 1.0f", SRC)  # adopted default Sec.40
        self.assertIn("Actuator_Get_V_Down_Mech", SRC)
        self.assertIn("Actuator_Set_V_Down_Mech", SRC)
        self.assertIn("Actuator_Get_V_Down_Mech", HDR)
        self.assertIn("Actuator_Set_V_Down_Mech", HDR)

    def test_gate_predicate_sites(self):
        # shared predicate used by eligibility and bias sites
        self.assertIn("cc_v_down_gate_open", SRC)
        self.assertIn("ph_final_leg_start[0]", SRC)
        self.assertIn("ph_plan.dv<6000.0f", SRC)  # old gate retained
        elig = SRC.split("static uint8_t ph_terminal_eligible")[1][:700]
        self.assertIn("cc_v_down_gate_open", elig)
        cut_site = SRC.split("GLITCH CUT %s")[0][-1600:]
        self.assertIn("cc_v_down_gate_open", cut_site)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"vdownmech?"', DBG)
        self.assertIn('"vdownmech:"', DBG)
        self.assertIn("vdownmech=", SRC)


if __name__ == "__main__":
    unittest.main()
