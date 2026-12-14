#!/usr/bin/env python3
"""T duty slew limit test (spec Sec.28, Refs #4).

tslew: T phase-path duty magnitude fall-rate limit (duty/tick),
default 0=off (tick-equivalent), clamp 0-20, debug commands
tslew:/tslew? + pid:1 print. Rise/reversal/H/seg/cut untouched.
Run: python3 -m unittest tools.test_t_duty_slew -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


class TslewModel:
    """Mirror of the signed-slew block tail for i==2, ph_active."""

    def __init__(self, tslew=0.0):
        self.tslew = min(20.0, max(0.0, tslew))
        self.prev = 0.0

    def step(self, target_signed, dir_sign, cruise=40.4, dt_ms=100.0):
        max_delta = 2.0 * cruise * (dt_ms / 250.0)
        out = target_signed
        if out > self.prev + max_delta:
            out = self.prev + max_delta
        if out < self.prev - max_delta:
            out = self.prev - max_delta
        if self.tslew > 0:
            # fall = magnitude along dir decreases
            if out * dir_sign < self.prev * dir_sign - self.tslew:
                out = self.prev - dir_sign * self.tslew
        self.prev = out
        return out


class TestModel(unittest.TestCase):
    def test_default_off_equivalent(self):
        m = TslewModel(0)
        m.prev = 40.4
        self.assertAlmostEqual(m.step(0.0, 1), 40.4 - 32.32, places=2)

    def test_fall_limited_candidate(self):
        m = TslewModel(8)
        m.prev = 40.4
        seq = [m.step(0.0, 1) for _ in range(3)]
        self.assertEqual([round(x, 1) for x in seq], [32.4, 24.4, 16.4])

    def test_fall_limited_negative_dir(self):
        m = TslewModel(8)
        m.prev = -31.7
        self.assertAlmostEqual(m.step(0.0, -1), -23.7, places=2)

    def test_rise_not_limited_by_tslew(self):
        m = TslewModel(8)
        m.prev = 24.4
        self.assertAlmostEqual(m.step(40.4, 1), 40.4, places=2)

    def test_reversal_uses_existing_slew_only(self):
        m = TslewModel(8)
        m.prev = 40.4
        # dir flipped to -1, target -40.4: existing max_delta caps step
        self.assertAlmostEqual(m.step(-40.4, -1), 40.4 - 32.32, places=2)

    def test_clamp(self):
        self.assertEqual(TslewModel(-5).tslew, 0.0)
        self.assertEqual(TslewModel(99).tslew, 20.0)


class TestSource(unittest.TestCase):
    def test_variable_and_default(self):
        self.assertIn("cc_t_slew", SRC)
        self.assertRegex(SRC, r"cc_t_slew\s*=\s*0\.0f")
        self.assertIn("CC_T_SLEW_MAX", SRC)
        self.assertIn("20.0f", SRC)

    def test_accessors_declared(self):
        for name in ("Actuator_Get_Tslew", "Actuator_Set_Tslew"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_applied_in_signed_slew_block_t_only(self):
        # tslew tightening inside the ph_active i>0 signed slew block,
        # gated i==2, fall direction only
        m = re.search(r"ph_active && i>0\)\{[^}]*cc_t_slew[^}]*\}", SRC, re.S)
        self.assertIsNotNone(m, "cc_t_slew not in signed slew block")
        self.assertIn("i==2", m.group(0))

    def test_commands(self):
        for cmd in ('"tslew?"', '"tslew:"'):
            self.assertIn(cmd, DBG)
        self.assertIn("tslew=%.1f", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
