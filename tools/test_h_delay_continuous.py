#!/usr/bin/env python3
"""Continuous hdelay dose test (spec Sec.41, Refs #4).

hdelaycont: runtime selector, default 0 = Sec.38 cliff gate
(dv<6000 AND H path>=4000 AND pct>=50, dose=hdelay), 1 = continuous
dose = clamp(hdelay * scale(dv,dir) * ramp(pathH,2000,3500)
             * (1-ramp(dv,8500,11500)) * ramp(pct,30,50), -1500, 0)
scale = 1 + (slope/300)*max(0,dv-3921), slope up 0.10 / down 0.30.
Chi50/100/panel/revchi/Chi30 dose identical to cliff; Moon/Siu/Small
get continuous dose. Applied after extend (V/T unchanged).
Run: python3 -m unittest tools.test_h_delay_continuous -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


def ramp(x, lo, hi):
    return min(1.0, max(0.0, (x - lo) / (hi - lo)))


def dose(cont, hdelay, dv, path_h, pct, up):
    hd = min(0.0, max(-600.0, hdelay))
    if not cont:
        return hd if (dv < 6000.0 and path_h >= 4000.0 and pct >= 50.0) else 0.0
    slope = 0.10 if up else 0.30
    scale = 1.0 + (slope / 300.0) * max(0.0, dv - 3921.0)
    f = ramp(path_h, 2000, 3500) * (1 - ramp(dv, 8500, 11500)) * ramp(pct, 30, 50)
    return max(-1500.0, min(0.0, hd * scale * f))


class TestModel(unittest.TestCase):
    def test_identical_dose_geometries(self):
        # Chi50/100, revchi both V directions: -300 both modes
        for up in (True, False):
            self.assertEqual(dose(0, -300, 3921, 4571, 50, up), -300.0)
            self.assertAlmostEqual(dose(1, -300, 3921, 4571, 50, up), -300.0)
            self.assertAlmostEqual(dose(1, -300, 3921, 4571, 100, up), -300.0)
        # panel: 0 both modes (long-phase taper)
        for up in (True, False):
            self.assertEqual(dose(0, -300, 12080, 11426, 50, up), 0.0)
            self.assertEqual(dose(1, -300, 12080, 11426, 50, up), 0.0)
        # Chi30: 0 both modes (pct ramp)
        self.assertEqual(dose(1, -300, 3921, 4571, 30, True), 0.0)

    def test_holdout_doses(self):
        self.assertAlmostEqual(dose(1, -300, 6224, 4203, 50, True), -530.3, places=0)
        self.assertAlmostEqual(dose(1, -300, 6224, 4203, 50, False), -990.9, places=0)
        self.assertAlmostEqual(dose(1, -300, 7788, 3499, 50, True), -686.2, places=0)
        self.assertAlmostEqual(dose(1, -300, 7788, 3499, 50, False), -1458.7, places=0)
        self.assertAlmostEqual(dose(1, -300, 2500, 2500, 50, True), -100.0, places=0)
        self.assertAlmostEqual(dose(1, -300, 2500, 2500, 50, False), -100.0, places=0)
        # cliff mode still excludes holdouts
        self.assertEqual(dose(0, -300, 6224, 4203, 50, False), 0.0)
        self.assertEqual(dose(0, -300, 7788, 3499, 50, False), 0.0)

    def test_no_cliff_continuity(self):
        d1 = dose(1, -300, 5999, 4203, 50, False)
        d2 = dose(1, -300, 6001, 4203, 50, False)
        self.assertLess(abs(d1 - d2), 1.0)
        p1 = dose(1, -300, 5000, 3499, 50, False)
        p2 = dose(1, -300, 5000, 3501, 50, False)
        self.assertLess(abs(p1 - p2), 1.0)
        s1 = dose(1, -300, 3921, 4571, 49, True)
        s2 = dose(1, -300, 3921, 4571, 50, True)
        self.assertLess(abs(s1 - s2), 20.0)

    def test_clamp_and_off(self):
        self.assertEqual(dose(1, 0, 7788, 3499, 50, False), 0.0)
        self.assertEqual(dose(0, 0, 3921, 4571, 50, True), 0.0)
        self.assertGreaterEqual(dose(1, -600, 8400, 6000, 50, False), -1500.0)
        self.assertEqual(dose(1, 300, 6224, 4203, 50, True), 0.0)


class TestSource(unittest.TestCase):
    def test_runtime_variable_default_clamp(self):
        self.assertIn("cc_h_delay_cont", SRC)
        self.assertIn("Actuator_Get_H_Delay_Cont", SRC)
        self.assertIn("Actuator_Set_H_Delay_Cont", SRC)
        self.assertIn("Actuator_Get_H_Delay_Cont", HDR)
        self.assertIn("Actuator_Set_H_Delay_Cont", HDR)

    def test_continuous_formula_at_action_point(self):
        seg = SRC.split("extend_ms=extend;")[0]
        tail = seg[-2500:]
        self.assertIn("cc_h_delay_cont", tail)
        self.assertIn("3921", tail)
        self.assertIn("-1500", tail)

    def test_down_slope_multiplier(self):
        self.assertIn("cc_h_delay_dn", SRC)
        self.assertIn("Actuator_Get_H_Delay_Dn", HDR)
        self.assertIn('"hdelaydn?"', DBG)
        self.assertIn('"hdelaydn:"', DBG)
        self.assertIn("hdelaydn=", SRC)

    def test_debug_command_and_pid_print(self):
        self.assertIn('"hdelaycont?"', DBG)
        self.assertIn('"hdelaycont:"', DBG)
        self.assertIn("hdelaycont=", SRC)


if __name__ == "__main__":
    unittest.main()
