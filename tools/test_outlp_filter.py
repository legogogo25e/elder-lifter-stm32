#!/usr/bin/env python3
"""V/H output low-pass test (spec Sec.30, Refs #4).

outlp: first-order low-pass y=a*y+(1-a)*x on the final signed V/H duty
in b1_axis_duty (after feedforward/position-P/PI/boost/terminal cap/
min-duty/H slew), runtime coefficient default 0=off tick-equivalent,
clamp 0-0.9, candidate 0.5, debug outlp:/outlp? + pid:1 print.
T excluded (tslew/err<-5 hard-end cutoff stay unsmoothed).
Cut/done instant zero, no tail: x=0 -> y=0 same tick; previous output
0 / reversal / segment start resets state.
Run: python3 -m unittest tools.test_outlp_filter -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


class OutlpModel:
    """Mirror of cc_outlp_apply for one axis (V or H)."""

    def __init__(self, a=0.0):
        self.a = min(0.9, max(0.0, a))
        self.y = 0.0
        self.prev_out = 0.0

    def apply(self, x):
        if self.a <= 0.0:
            self.y = x
            self.prev_out = x
            return x
        if x == 0.0:  # cut/done zero command: instant zero, no tail
            self.y = 0.0
            self.prev_out = 0.0
            return 0.0
        if self.prev_out == 0.0 or self.y * x < 0:  # restart / reversal
            self.y = 0.0
        self.y = self.a * self.y + (1.0 - self.a) * x
        self.prev_out = self.y
        return self.y


class TestModel(unittest.TestCase):
    def test_default_off_equivalent(self):
        m = OutlpModel(0)
        for x in (0.0, 26.9, 27.6, -43.5, -44.2, 0.0, 40.0):
            self.assertEqual(m.apply(x), x)

    def test_clamp(self):
        self.assertEqual(OutlpModel(-1).a, 0.0)
        self.assertEqual(OutlpModel(5).a, 0.9)

    def test_step_response_half(self):
        m = OutlpModel(0.5)
        self.assertAlmostEqual(m.apply(40.0), 20.0)
        self.assertAlmostEqual(m.apply(40.0), 30.0)
        self.assertAlmostEqual(m.apply(40.0), 35.0)
        for _ in range(10):
            out = m.apply(40.0)
        self.assertAlmostEqual(out, 40.0, delta=0.1)  # DC gain 1

    def test_ripple_attenuation(self):
        # 3-tick sawtooth around 44 (H residual shape): amp must shrink
        seq = [43.0, 44.0, 45.0] * 20
        m = OutlpModel(0.5)
        outs = [m.apply(x) for x in seq][10:]
        self.assertLess(max(outs) - min(outs), 1.0)  # raw amp 2.0

    def test_cut_zero_no_tail(self):
        m = OutlpModel(0.5)
        for _ in range(10):
            m.apply(40.0)
        self.assertEqual(m.apply(0.0), 0.0)  # same tick, not a*40
        self.assertEqual(m.apply(0.0), 0.0)
        # redrive after cut starts from zero state
        self.assertAlmostEqual(m.apply(40.0), 20.0)

    def test_reversal_resets_state(self):
        m = OutlpModel(0.5)
        for _ in range(10):
            m.apply(40.0)
        # reversal: state cleared, first output is (1-a)*x, no old-sign drag
        self.assertAlmostEqual(m.apply(-40.0), -20.0)


class TestSource(unittest.TestCase):
    def test_runtime_var_default_off_clamp(self):
        self.assertRegex(SRC, r"static float cc_outlp = 0\.0f")
        self.assertIn("Actuator_Get_Outlp", SRC)
        self.assertIn("Actuator_Set_Outlp", SRC)
        self.assertRegex(SRC, r"if\(v>0\.9f\) v=0\.9f")
        self.assertIn("Actuator_Get_Outlp", HDR)
        self.assertIn("Actuator_Set_Outlp", HDR)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"outlp?"', DBG)
        self.assertIn('"outlp:"', DBG)
        self.assertIn("Actuator_Set_Outlp", DBG)
        self.assertRegex(SRC, r'printf\("outlp=')

    def test_apply_point_vh_only(self):
        # low-pass applied in b1_axis_duty tail, guarded i<2 (T untouched)
        m = re.search(r"cc_outlp_apply\(i,signed_duty\)", SRC)
        self.assertIsNotNone(m)
        body = SRC[SRC.index("static float cc_outlp_apply"):SRC.index("static float b1_axis_duty")]
        self.assertIn("i>1", body)  # T returns x unchanged

    def test_zero_no_tail_in_source(self):
        body = SRC[SRC.index("static float cc_outlp_apply"):SRC.index("static float b1_axis_duty")]
        self.assertRegex(body, r"x==0\.0f")          # zero command -> zero out
        self.assertIn("gl_prev_duty[i]==0", body)    # restart after cut/done
        self.assertRegex(body, r"cc_outlp_state\[i\]\*x<0")  # reversal reset

    def test_segment_start_reset(self):
        # state cleared where ph_prev_signed is cleared (plan init)
        self.assertRegex(SRC, r"ph_prev_signed\[i\]=0;\s*cc_outlp_state\[i\]=0;")


if __name__ == "__main__":
    unittest.main()
