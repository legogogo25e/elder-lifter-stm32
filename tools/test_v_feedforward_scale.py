#!/usr/bin/env python3
"""V feedforward scale variables test (spec Sec.27, Refs #4).

vff_up/vff_down: per-direction scale on V cruise feedforward duty
(8+0.03*v_cmd), defaults 1.000 (tick-equivalent), clamp 0.70-1.10,
debug commands vff_up:/vff_down: + ? reads, pid:1 print.
Applied at both b1_cruise_duty[0] assignments (phase + seg paths).
Run: python3 -m unittest tools.test_v_feedforward_scale -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


class VffModel:
    MIN, MAX, DEFAULT = 0.70, 1.10, 1.0

    def __init__(self):
        self.up = self.down = self.DEFAULT

    def set(self, which, v):
        v = min(self.MAX, max(self.MIN, v))
        setattr(self, which, v)
        return v

    def cruise_duty(self, v_cmd, direction):
        scale = self.up if direction >= 0 else self.down
        return min(95.0, max(12.0, (8 + v_cmd * 0.03) * scale))


class TestModel(unittest.TestCase):
    def test_default_equivalent(self):
        m = VffModel()
        self.assertAlmostEqual(m.cruise_duty(790, 1), 8 + 790 * 0.03)
        self.assertAlmostEqual(m.cruise_duty(439, -1), 8 + 439 * 0.03)

    def test_candidate_and_clamp(self):
        m = VffModel()
        m.set("up", 0.960); m.set("down", 0.935)
        self.assertAlmostEqual(m.cruise_duty(790, 1), 31.7 * 0.960, places=3)
        self.assertAlmostEqual(m.cruise_duty(439, -1), 21.17 * 0.935, places=3)
        self.assertEqual(m.set("up", 0.1), 0.70)
        self.assertEqual(m.set("down", 5.0), 1.10)


class TestSource(unittest.TestCase):
    def test_variables_and_defaults(self):
        self.assertIn("cc_vff_up", SRC)
        self.assertIn("cc_vff_down", SRC)
        self.assertRegex(SRC, r"cc_vff_up\s*=\s*0\.945f")
        self.assertRegex(SRC, r"cc_vff_down\s*=\s*0\.915f")
        self.assertIn("CC_VFF_MIN", SRC)
        self.assertIn("0.70f", SRC)
        self.assertIn("1.10f", SRC)

    def test_accessors_declared(self):
        for name in ("Actuator_Get_Vff_Up", "Actuator_Set_Vff_Up",
                     "Actuator_Get_Vff_Down", "Actuator_Set_Vff_Down"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_applied_both_paths(self):
        hits = re.findall(r"b1_cruise_duty\[0\]=b1_clamp\(\(8\+[^;]*cc_vff", SRC)
        self.assertEqual(len(hits), 2, hits)

    def test_commands(self):
        for cmd in ('"vff_up?"', '"vff_up:"', '"vff_down?"', '"vff_down:"'):
            self.assertIn(cmd, DBG)
        self.assertIn("vff_up=%.3f", SRC)  # pid:1 print


if __name__ == "__main__":
    unittest.main()
