#!/usr/bin/env python3
"""Feedback de-step estimate test (spec Sec.29, Refs #4).

destep: alpha-beta (alpha=0.4, beta=0.1) filtered V/H position blended
into the position-P term only, strength 0-1, adopted default 1.0 (0=off tick-equivalent), debug destep:/destep? + pid:1 print.
Cut/cap/done/stall/T keep raw gated position.
Run: python3 -m unittest tools.test_destep_filter -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

ALPHA, BETA = 0.4, 0.1


class DestepModel:
    """Mirror of cc_destep_update + pos_p blend for one axis."""

    def __init__(self, strength=0.0):
        self.s = min(1.0, max(0.0, strength))
        self.x = None
        self.v = 0.0

    def update(self, raw, dt=0.1):
        if self.x is None or dt > 0.5 or abs(raw - (self.x + self.v * dt)) > 300:
            self.x, self.v = raw, 0.0
            return self.pos_p(raw)
        xp = self.x + self.v * dt
        r = raw - xp
        self.x = xp + ALPHA * r
        self.v = self.v + (BETA / dt) * r
        return self.pos_p(raw)

    def pos_p(self, raw):
        return raw + self.s * (self.x - raw)


class TestModel(unittest.TestCase):
    def test_default_off_equivalent(self):
        m = DestepModel(0)
        for raw in (0, 58, 116, 227, 285, 343, 455):
            self.assertEqual(m.update(raw), raw)

    def test_clamp(self):
        self.assertEqual(DestepModel(-1).s, 0.0)
        self.assertEqual(DestepModel(5).s, 1.0)

    def test_ramp_zero_steady_state_error(self):
        m = DestepModel(1)
        out = None
        for k in range(60):
            out = m.update(k * 80.0)  # 800 counts/s ramp
        self.assertAlmostEqual(out, 59 * 80.0, delta=2.0)
        self.assertAlmostEqual(m.v, 800.0, delta=20.0)

    def test_staircase_attenuated(self):
        # H chi-up pattern: increments -121,-63,-58 (mean -80.7/tick)
        m = DestepModel(1)
        pos, incs = 6000.0, []
        prev = m.update(pos)
        for k in range(30):
            pos += (-121, -63, -58)[k % 3]
            cur = m.update(pos)
            incs.append(cur - prev)
            prev = cur
        tail = incs[-12:]
        self.assertLess(max(tail) - min(tail), 25.0)  # raw spread 63

    def test_jump_reinit(self):
        m = DestepModel(1)
        for k in range(10):
            m.update(k * 80.0)
        out = m.update(5000.0)  # residual >300: re-init, no drag
        self.assertEqual(out, 5000.0)
        self.assertEqual(m.v, 0.0)

    def test_half_strength_blend(self):
        m = DestepModel(0.5)
        m.update(0.0)
        out = m.update(100.0)
        self.assertAlmostEqual(out, 100.0 + 0.5 * (40.0 - 100.0), places=5)


class TestSource(unittest.TestCase):
    def test_variable_and_default(self):
        self.assertIn("cc_destep", SRC)
        self.assertRegex(SRC, r"cc_destep\s*=\s*1\.0f")  # adopted Sec.29
        self.assertIn("CC_DESTEP_ALPHA", SRC)
        self.assertIn("0.4f", SRC)
        self.assertIn("CC_DESTEP_BETA", SRC)
        self.assertIn("0.1f", SRC)

    def test_accessors_declared(self):
        for name in ("Actuator_Get_Destep", "Actuator_Set_Destep"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_applied_vh_position_p_only(self):
        # pos_p helper used at V P term and H/T phase+seg P term;
        # T falls back to raw gated unless tcut on (spec Sec.32
        # extends the filter to T err_along under the tcut switch)
        self.assertIn("cc_destep_pos", SRC)
        m = re.search(r"static float cc_destep_pos\(int i\)\{[^}]*\}", SRC, re.S)
        self.assertIsNotNone(m, "cc_destep_pos helper missing")
        self.assertIn("i==2 && cc_tcut<=0.0f", m.group(0))
        self.assertIn("gl_gated[i]", m.group(0))
        # V P term and phase err_along consume the helper
        self.assertRegex(SRC, r"err=ref-cc_destep_pos\(i\)")
        self.assertRegex(SRC, r"err_along=\(ph_ref\[i\]-cc_destep_pos\(i\)\)\*dir")
        # cut rem still raw gated
        self.assertIn("float rem=x->target_position-gl_gated[i]", SRC)

    def test_filter_update_in_update_loop(self):
        self.assertIn("cc_destep_update", SRC)
        m = re.search(r"cc_v_est_update\(now\); cc_h_est_update\(now\);[^}]*cc_destep_update", SRC)
        self.assertIsNotNone(m, "destep update not after gate feed")

    def test_commands(self):
        for cmd in ('"destep?"', '"destep:"'):
            self.assertIn(cmd, DBG)
        self.assertIn("destep=%.3f", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
