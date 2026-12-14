#!/usr/bin/env python3
"""Velocity-PI per-axis independent Kp/Ki (spec Sec.22, Refs #4).

User-approved 2026-12-14 09:29 HKT. Parallel gains cc_kp_axis[3]/
cc_ki_axis[3] and standard gains cc_kp_isa_axis[3]/cc_ti_axis[3], index
0=V, 1=H, 2=T. Defaults: all 0 until 2026-12-14 adoption
(kp_v=0.0028/ki_v=0.0074, mask 3; see test_adopt_v_pi_gains). User naming (2026-12-14 09:31 HKT): per-axis commands kp_v:/
kp_h:/kp_t:, ki_v:/ki_h:/ki_t:, kpisa_v:/kpisa_h:/kpisa_t:,
ti_v:/ti_h:/ti_t: write one axis; kp_all:/ki_all:/kpisa_all:/
ti_all: broadcast writes all three. Old kpv:/kiv:/kpisa:/piti:
abolished (kp_v now means V-axis Kp, not velocity).
Core acceptance (pre-adoption): defaults all 0 => PI output
identically 0 on every axis in both forms, and a
non-zero gain on one axis never affects another axis output.
T gains are stored/readable but PI output stays forced 0 (no
windowed velocity estimate).

RED on HEAD e3f5ca5 (pre-registration): gains are one shared pair,
no per-axis arrays/accessors/commands. Model tests encode the
specified semantics; source tests are the RED.
Run: python3 -m unittest tools.test_velocity_pi_per_axis_gains -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

K_AXIS = (34.0, 21.0, 0.0)  # V, H, T (T PI held 0, K undefined)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class VelocityPIPerAxis:
    """Executable mirror of cc_vel_pi_output with per-axis gains
    (spec Sec.22): effective gains from the axis's own stored
    values, then ONE shared integrator/clamp/slew path."""

    DT = 0.1
    INT_MAX = 5.0
    AUTH = (6.0, 10.0, 10.0)
    SLEW = 1.0
    DEADBAND = (5.0, 5.0, 8.0)

    def __init__(self):
        self.form = 0
        self.kp_v = [0.0028, 0.0, 0.0]  # adopted V default 2026-12-14
        self.ki_v = [0.0074, 0.0, 0.0]
        self.kp_isa = [0.0, 0.0, 0.0]
        self.ti = [0.0, 0.0, 0.0]
        self.en = [1, 1, 0]  # mask 3 since V adoption
        self.int_ = [0.0, 0.0, 0.0]
        self.prev = [0.0, 0.0, 0.0]

    # per-axis setters mirror firmware clamps (spec Sec.22.1)
    def set_kp_v_axis(self, axis, v):
        self.kp_v[clamp(axis, 0, 2)] = clamp(v, 0.0, 0.5)

    def set_ki_v_axis(self, axis, v):
        self.ki_v[clamp(axis, 0, 2)] = clamp(v, 0.0, 0.5)

    def set_kp_isa_axis(self, axis, v):
        self.kp_isa[clamp(axis, 0, 2)] = clamp(v, 0.0, 2.0)

    def set_ti_axis(self, axis, v):
        self.ti[clamp(axis, 0, 2)] = clamp(v, 0.0, 60.0)

    # broadcast setters write all three axes (backward compatible)
    def set_kp_v(self, v):
        for a in range(3):
            self.set_kp_v_axis(a, v)

    def set_ki_v(self, v):
        for a in range(3):
            self.set_ki_v_axis(a, v)

    def set_kp_isa(self, v):
        for a in range(3):
            self.set_kp_isa_axis(a, v)

    def set_ti(self, v):
        for a in range(3):
            self.set_ti_axis(a, v)

    def eff_gains(self, i):
        if self.form == 1:
            kp = self.kp_isa[i] / K_AXIS[i]
            ki = (self.kp_isa[i] / (K_AXIS[i] * self.ti[i])
                  if self.ti[i] > 0 else 0.0)
            return kp, ki
        return self.kp_v[i], self.ki_v[i]

    def output(self, i, e_v, duty_ff=50.0, frozen=False):
        if not self.en[i]:
            self.prev[i] = 0.0
            return 0.0
        if i == 2:
            return 0.0
        if frozen:
            self.prev[i] = 0.0
            return 0.0
        kp, ki = self.eff_gains(i)
        if e_v * self.int_[i] < 0.0:
            self.int_[i] = 0.0
        int_before = self.int_[i]
        if abs(e_v) >= self.DEADBAND[i]:
            self.int_[i] = clamp(self.int_[i] + ki * e_v * self.DT,
                                 -self.INT_MAX, self.INT_MAX)
        u = kp * e_v + self.int_[i]
        auth = self.AUTH[i]
        saturated = ((abs(u) > auth and u * e_v > 0.0)
                     or (duty_ff >= 95.0 and e_v > 0.0)
                     or (duty_ff <= 0.0 and e_v < 0.0))
        if saturated:
            self.int_[i] = int_before
            u = kp * e_v + self.int_[i]
        u = clamp(u, -auth, auth)
        u = self.prev[i] + clamp(u - self.prev[i], -self.SLEW, self.SLEW)
        self.prev[i] = u
        return u


E_SEQ = ([25.0] * 10 + [100.0] * 5 + [-40.0] * 8 + [3.0] * 4
         + [400.0] * 6 + [-400.0] * 6 + [50.0] * 10)


class TestModelPerAxis(unittest.TestCase):
    def test_defaults_v_active_h_t_zero(self):
        # Adopted defaults 2026-12-14: V PI acts, H/T identically 0
        # in parallel form; standard form gains 0 => all zero.
        m = VelocityPIPerAxis()
        self.assertTrue(any(m.output(0, e) != 0.0 for e in E_SEQ))
        for axis in (1, 2):
            for e in E_SEQ:
                self.assertEqual(m.output(axis, e), 0.0)
        m = VelocityPIPerAxis()
        m.form = 1
        m.en = [1, 1, 1]
        for axis in range(3):
            for e in E_SEQ:
                self.assertEqual(m.output(axis, e), 0.0)
        self.assertEqual(m.int_, [0.0, 0.0, 0.0])

    def test_single_axis_gain_does_not_affect_other_axis(self):
        m = VelocityPIPerAxis()
        m.en = [1, 1, 1]
        m.set_kp_v_axis(0, 0.004)
        m.set_ki_v_axis(0, 0.0074)
        for e in E_SEQ:
            self.assertEqual(m.output(1, e), 0.0)
            self.assertEqual(m.output(2, e), 0.0)
        # V itself does respond
        m2 = VelocityPIPerAxis()
        m2.en = [1, 1, 1]
        m2.set_kp_v_axis(0, 0.004)
        self.assertNotEqual(m2.output(0, 100.0), 0.0)

    def test_per_axis_setter_clamps(self):
        m = VelocityPIPerAxis()
        m.set_kp_v_axis(1, 2.0)
        m.set_ki_v_axis(1, -1.0)
        m.set_kp_isa_axis(0, 5.0)
        m.set_ti_axis(0, 999.0)
        self.assertEqual(m.kp_v, [0.0028, 0.5, 0.0])  # V adopted default
        self.assertEqual(m.ki_v, [0.0074, 0.0, 0.0])
        self.assertEqual(m.kp_isa, [2.0, 0.0, 0.0])
        self.assertEqual(m.ti, [60.0, 0.0, 0.0])

    def test_broadcast_writes_all_three(self):
        m = VelocityPIPerAxis()
        m.set_kp_v(0.004)
        m.set_ki_v(0.012)
        m.set_kp_isa(0.084)
        m.set_ti(0.333)
        self.assertEqual(m.kp_v, [0.004] * 3)
        self.assertEqual(m.ki_v, [0.012] * 3)
        self.assertEqual(m.kp_isa, [0.084] * 3)
        self.assertEqual(m.ti, [0.333] * 3)

    def test_standard_form_per_axis_equivalence(self):
        # Each axis: standard gains map to that axis's parallel gains
        # only; corresponding gains are tick-identical per axis.
        for axis in (0, 1):
            kp_isa, ti = 0.084, 0.333
            par = VelocityPIPerAxis()
            par.en = [1, 1, 1]
            par.set_kp_v_axis(axis, kp_isa / K_AXIS[axis])
            par.set_ki_v_axis(axis, kp_isa / (K_AXIS[axis] * ti))
            std = VelocityPIPerAxis()
            std.en = [1, 1, 1]
            std.form = 1
            std.set_kp_isa_axis(axis, kp_isa)
            std.set_ti_axis(axis, ti)
            for e in E_SEQ:
                self.assertAlmostEqual(par.output(axis, e),
                                       std.output(axis, e), places=12)

    def test_t_gains_stored_but_output_forced_zero(self):
        m = VelocityPIPerAxis()
        m.en = [1, 1, 1]
        m.set_kp_v_axis(2, 0.5)
        m.set_ki_v_axis(2, 0.5)
        self.assertEqual(m.kp_v[2], 0.5)
        for e in E_SEQ:
            self.assertEqual(m.output(2, e), 0.0)


class TestSourcePerAxis(unittest.TestCase):
    def _pi_fn(self):
        start = SRC.index("static float cc_vel_pi_output")
        return SRC[start:SRC.index("static float b1_axis_duty", start)]

    def test_gain_arrays_default_adopted_v(self):
        # V adopted 2026-12-14; H/T stay 0 (test_adopt_v_pi_gains).
        self.assertRegex(SRC, r"cc_kp_axis\[3\]\s*=\s*\{0\.0028f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(SRC, r"cc_ki_axis\[3\]\s*=\s*\{0\.0074f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(SRC, r"cc_kp_isa_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(SRC, r"cc_ti_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")
        # no shared scalar pair / old names remain
        for old_name in ("cc_kp_v", "cc_ki_v", "cc_pi_ti"):
            self.assertNotIn(old_name, SRC)
        self.assertNotRegex(SRC, r"static float cc_kp_isa\s*=")

    def test_per_axis_accessors_declared(self):
        for name in ("Actuator_Get_Kp_Axis", "Actuator_Set_Kp_Axis",
                     "Actuator_Get_Ki_Axis", "Actuator_Set_Ki_Axis",
                     "Actuator_Get_Kp_ISA_Axis", "Actuator_Set_Kp_ISA_Axis",
                     "Actuator_Get_Ti_Axis", "Actuator_Set_Ti_Axis"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_broadcast_setters_and_axis_constants(self):
        for name in ("Actuator_Set_Kp_All", "Actuator_Set_Ki_All",
                     "Actuator_Set_Kp_ISA_All", "Actuator_Set_Ti_All"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)
        self.assertRegex(HDR, r"#define\s+AXIS_V\s+0")
        self.assertRegex(HDR, r"#define\s+AXIS_H\s+1")
        self.assertRegex(HDR, r"#define\s+AXIS_T\s+2")

    def test_calculation_uses_own_axis_gains(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"kp_eff\s*=\s*cc_kp_axis\[i\]")
        self.assertRegex(fn, r"ki_eff\s*=\s*cc_ki_axis\[i\]")
        self.assertRegex(fn, r"cc_kp_isa_axis\[i\]\s*/\s*k_axis")
        self.assertRegex(fn, r"cc_kp_isa_axis\[i\]\s*/\s*\(\s*k_axis\s*\*\s*cc_ti_axis\[i\]\s*\)")
        self.assertRegex(fn, r"cc_ti_axis\[i\]\s*>\s*0\.0f")

    def test_t_forced_zero_retained(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"if\s*\(\s*i\s*==\s*2\s*\)\s*return\s*0\.0f")

    def test_enable_mask_default_v_and_h(self):
        self.assertRegex(SRC, r"cc_vel_pi_en\[3\]\s*=\s*\{1,1,0\}")

    def test_per_axis_write_commands(self):
        for cmd in ('"kp_v:"', '"kp_h:"', '"kp_t:"',
                    '"ki_v:"', '"ki_h:"', '"ki_t:"',
                    '"kpisa_v:"', '"kpisa_h:"', '"kpisa_t:"',
                    '"ti_v:"', '"ti_h:"', '"ti_t:"'):
            self.assertIn(cmd, DBG)

    def test_per_axis_read_commands(self):
        for cmd in ('"kp_v?"', '"kp_h?"', '"kp_t?"',
                    '"ki_v?"', '"ki_h?"', '"ki_t?"',
                    '"kpisa_v?"', '"kpisa_h?"', '"kpisa_t?"',
                    '"ti_v?"', '"ti_h?"', '"ti_t?"'):
            self.assertIn(cmd, DBG)

    def test_broadcast_commands(self):
        for cmd in ('"kp_all:"', '"ki_all:"', '"kpisa_all:"', '"ti_all:"',
                    '"kp_all?"', '"ki_all?"', '"kpisa_all?"', '"ti_all?"'):
            self.assertIn(cmd, DBG)

    def test_old_commands_abolished(self):
        # kp_v now means V-axis Kp (was velocity); old shared-pair
        # commands must not be recognised at all, so a stale script
        # sending kpv:0.004 changes no gain.
        for cmd in ('"kpv:"', '"kiv:"', '"kpisa:"', '"piti:"',
                    '"kpv?"', '"kiv?"', '"kpisa?"', '"piti?"',
                    '"kpv0:"', '"kiv1:"', '"kpisa2:"', '"piti0:"'):
            self.assertNotIn(cmd, DBG)

    def test_read_strncmp_lengths_exact(self):
        # Regression (board smoke 2026-12-14): after renaming, read
        # handlers kept old strncmp lengths (kpisa_t? compared 7 of
        # 8 chars), so kpisa_t:0.333 was eaten by the read handler
        # and the gain never set. Every ?-read must compare the
        # full string including '?'.
        for cmd, n in re.findall(
                r'strncmp\(\(char\*\)rx_data,"([a-z_]+\?)",(\d+)\)', DBG):
            self.assertEqual(len(cmd), int(n),
                             "%s compared with length %s" % (cmd, n))

    def test_kp_v_writes_only_v_axis(self):
        # kp_v: handler sets AXIS_V only; kp_all: broadcasts.
        start = DBG.index('"kp_v:"')
        seg = DBG[start:DBG.index("return len;", start)]
        self.assertIn("Actuator_Set_Kp_Axis(AXIS_V,", seg)
        self.assertNotIn("AXIS_H", seg)
        self.assertNotIn("AXIS_T", seg)
        seg = DBG[DBG.index('"kp_all:"'):DBG.index('"kp_all:"') + 400]
        self.assertIn("Actuator_Set_Kp_All(", seg)

    def test_broadcast_read_prints_three_axes(self):
        seg = DBG[DBG.index('"kp_all?"'):DBG.index('"kp_all?"') + 500]
        self.assertIn("kp_v=%.4f kp_h=%.4f kp_t=%.4f", seg)
        self.assertIn("Actuator_Get_Kp_Axis(AXIS_V)", seg)
        self.assertIn("Actuator_Get_Kp_Axis(AXIS_H)", seg)
        self.assertIn("Actuator_Get_Kp_Axis(AXIS_T)", seg)

    def test_pid_print_per_axis(self):
        # pid:1 = Show_PID() (Kp_v/Ki_v per axis, Actuator_Control.c)
        # + pi_en/pi_form/Kp_ISA/Ti per axis (Debug_Serial.c).
        pid = DBG[DBG.index('"pid:"'):]
        seg = pid[:1500]
        self.assertIn("Show_PID()", seg)
        self.assertIn("pi_form", seg)
        self.assertIn("pi_en", seg)
        for getter in ("Actuator_Get_Kp_ISA_Axis", "Actuator_Get_Ti_Axis"):
            self.assertIn(getter, seg)
        show = SRC[SRC.index("void Show_PID(void)"):]
        show = show[:show.index("\n}", 10) + 2]
        self.assertIn("kp_v=%.4f ki_v=%.4f kp_h=%.4f ki_h=%.4f "
                      "kp_t=%.4f ki_t=%.4f", show)
        for getter in ("Actuator_Get_Kp_Axis(AXIS_V)", "Actuator_Get_Ki_Axis(AXIS_V)",
                       "Actuator_Get_Kp_Axis(AXIS_H)", "Actuator_Get_Ki_Axis(AXIS_H)",
                       "Actuator_Get_Kp_Axis(AXIS_T)", "Actuator_Get_Ki_Axis(AXIS_T)"):
            self.assertIn(getter, show)


if __name__ == "__main__":
    unittest.main()
