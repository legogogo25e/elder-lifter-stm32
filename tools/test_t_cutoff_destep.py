#!/usr/bin/env python3
"""T cutoff staircase-immunity test (spec Sec.32, Refs #4).

tcut: runtime switch default 0=off (tick-equivalent). tcut=1:
T err_along from alpha-beta filtered position (destep extended to T),
cutoff threshold -5 -> -8, phase T cruise feedforward scaled per
direction tff_up/tff_down (defaults 1.000, clamp 0.50-1.10).
Terminal cap/cut/done/stall keep raw gated position.
Run: python3 -m unittest tools.test_t_cutoff_destep -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


class TcutModel:
    """Mirror: alpha-beta (0.4/0.1, dt 0.1) filtered T position,
    err_filt=(ref-x_filt)*dir, cutoff err<-8 when tcut on,
    raw err<-5 when off; cruise duty scaled when tcut on."""

    def __init__(self, tcut=0, tff_up=1.0, tff_down=1.0, destep=1.0):
        self.tcut = min(1.0, max(0.0, tcut))
        self.tff_up = min(1.10, max(0.50, tff_up))
        self.tff_down = min(1.10, max(0.50, tff_down))
        self.destep = destep
        self.x = None
        self.v = 0.0

    def cruise_duty(self, v_t, dir_sign):
        duty = 12.0 + 0.7 * v_t
        if self.tcut > 0:
            duty *= self.tff_up if dir_sign >= 0 else self.tff_down
        return duty

    def step(self, ref, pos_raw, dir_sign, v_t=40.4):
        if self.x is None:
            self.x, self.v = pos_raw, 0.0
        else:
            xp = self.x + self.v * 0.1
            r = pos_raw - xp
            self.x = xp + 0.4 * r
            self.v += 0.1 / 0.1 * r
        pos_used = pos_raw + self.destep * (self.x - pos_raw) \
            if self.tcut > 0 else pos_raw
        err = (ref - pos_used) * dir_sign
        duty = self.cruise_duty(v_t, dir_sign) + max(-10.0, min(10.0, err * 0.05))
        thresh = -8.0 if self.tcut > 0 else -5.0
        if err < thresh:
            duty = 0.0
        return duty, err


class TestModel(unittest.TestCase):
    def test_default_off_equivalent(self):
        m = TcutModel(0, 0.72, 0.64)
        # cruise duty unscaled when off, raw err, -5 threshold
        self.assertAlmostEqual(m.cruise_duty(40.4, 1), 40.28, places=2)
        duty, err = m.step(ref=200.0, pos_raw=206.0, dir_sign=1)
        self.assertEqual(err, -6.0)
        self.assertEqual(duty, 0.0)  # current behaviour: err<-5 cuts

    def test_on_threshold_minus8(self):
        m = TcutModel(1, 0.72, 0.64)
        for _ in range(30):  # settle filter at pos 206 (err -6 sustained)
            duty, err = m.step(ref=200.0, pos_raw=206.0, dir_sign=1)
        self.assertAlmostEqual(err, -6.0, places=1)
        self.assertGreater(duty, 0.0)  # -6 no longer cuts

    def test_protection_sustained_overshoot_cuts_within_2_ticks(self):
        m = TcutModel(1, 0.72, 0.64)
        for _ in range(30):
            m.step(ref=200.0, pos_raw=200.0, dir_sign=1)
        # true sustained overshoot: pos jumps to ref+20 and stays
        duties = [m.step(ref=200.0, pos_raw=220.0, dir_sign=1)[0]
                  for _ in range(4)]
        self.assertIn(0.0, duties[:2])  # cutoff within 2 ticks

    def test_staircase_jump_single_tick_no_cut(self):
        m = TcutModel(1, 0.72, 0.64)
        # ramp pos at 4 counts/tick tracking ref (err ~ -4 baseline),
        # then one staircase jump +9 counts in a single tick
        ref = 100.0
        for k in range(30):
            ref += 4.0
            duty, err = m.step(ref=ref, pos_raw=ref + 4.0, dir_sign=1)
        ref += 4.0
        duty, err = m.step(ref=ref, pos_raw=ref + 4.0 + 9.0, dir_sign=1)
        self.assertGreater(duty, 0.0)  # filtered err stays above -8

    def test_ff_scale_directions(self):
        m = TcutModel(1, 0.72, 0.64)
        self.assertAlmostEqual(m.cruise_duty(40.4, 1), 40.28 * 0.72, places=2)
        self.assertAlmostEqual(m.cruise_duty(27.9, -1),
                               (12 + 0.7 * 27.9) * 0.64, places=2)

    def test_clamps(self):
        m = TcutModel(5, 0.1, 9.9)
        self.assertEqual(m.tcut, 1.0)
        self.assertEqual(m.tff_up, 0.50)
        self.assertEqual(m.tff_down, 1.10)


class TestSource(unittest.TestCase):
    def test_variables_and_defaults(self):
        self.assertRegex(SRC, r"cc_tcut\s*=\s*1\.0f")  # adopted default
        self.assertRegex(SRC, r"cc_tff_up\s*=\s*0\.72f")  # adopted
        self.assertRegex(SRC, r"cc_tff_down\s*=\s*0\.64f")  # adopted
        for name in ("Actuator_Get_Tcut", "Actuator_Set_Tcut",
                     "Actuator_Get_Tff_Up", "Actuator_Set_Tff_Up",
                     "Actuator_Get_Tff_Down", "Actuator_Set_Tff_Down"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_destep_extended_to_t(self):
        self.assertRegex(SRC, r"cc_destep_x\[3\]")
        self.assertRegex(SRC, r"for\(int i=0;i<3;i\+\+\)\{\s*\n\s*if\(!gl_accepted\[i\]\)")

    def test_cutoff_threshold_and_filter_gate(self):
        # T cutoff uses -8 only when tcut on, -5 otherwise
        self.assertRegex(SRC, r"err_along<\(cc_tcut>0\.0f\?-8\.0f:-5\.0f\)")
        # cc_destep_pos: T raw unless tcut on
        self.assertRegex(SRC, r"i==2 && cc_tcut<=0\.0f")

    def test_ff_scale_phase_only(self):
        self.assertRegex(
            SRC,
            r"b1_cruise_duty\[2\]=b1_clamp\(\(CC_T_FF_BASE\+plan\.speed\[2\]\*CC_T_FF_K\)"
            r"\*\(cc_tcut>0\.0f\?\(ph_dir\[2\]>=0\?cc_tff_up:cc_tff_down\):1\.0f\),0,95\)")

    def test_commands_and_pid_print(self):
        for cmd in ('"tcut?"', '"tcut:"', '"tff_up?"', '"tff_up:"',
                    '"tff_down?"', '"tff_down:"'):
            self.assertIn(cmd, DBG)
        self.assertIn("tcut=%.0f", SRC)
        self.assertIn("tff_up=%.3f", SRC)


if __name__ == "__main__":
    unittest.main()
