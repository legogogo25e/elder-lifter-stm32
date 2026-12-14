#!/usr/bin/env python3
"""Velocity-PI form comparison: standard (ISA, candidate B) vs parallel.

Spec: docs/superpowers/specs/2026-12-11-velocity-pid-spec.md Sec.11
(fairness clauses committed before implementation, Refs #4).

Standard form (candidate B, plant-gain normalization):
    e_n = e_v / K_axis        (K_V=34, K_H=21 counts/s per duty)
    u   = Kp_ISA * [e_n + (1/Ti) * integral(e_n dt)]
Parallel form (existing):
    u   = Kp_v * e_v + I_v,   I_v += Ki_v * e_v * dt
Exact mapping (algebraic identity):
    Kp_v = Kp_ISA / K_axis
    Ki_v = Kp_ISA / (K_axis * Ti)      (Ti=0 in firmware: integral off)

RED on HEAD 98581d4: no cc_vel_pi_form, no kpisa:/piti:/piform:
commands, Kp_ISA=1.0 not settable (only the parallel 0-0.5 setter
exists). Model tests encode the specified equivalence; source tests
are the RED.
Run: python3 -m unittest tools.test_velocity_pi_form -v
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


class VelocityPIForm:
    """Executable mirror of cc_vel_pi_output with form switch (spec
    Sec.11.2): effective gains computed per form, then ONE shared
    integrator / conditional-integration / clamp / slew path."""

    DT = 0.1
    INT_MAX = 5.0
    AUTH = (6.0, 10.0, 10.0)
    SLEW = 1.0
    DEADBAND = (5.0, 5.0, 8.0)

    def __init__(self):
        self.form = 0            # 0 parallel (default), 1 standard
        self.kp_v = 0.0
        self.ki_v = 0.0
        self.kp_isa = 0.0
        self.ti = 0.0            # 0 = integral off
        self.en = [0, 1, 0]
        self.int_ = [0.0, 0.0, 0.0]
        self.prev = [0.0, 0.0, 0.0]

    # setters mirror firmware clamps (spec Sec.11.1)
    def set_kp_v(self, v):
        self.kp_v = clamp(v, 0.0, 0.5)

    def set_ki_v(self, v):
        self.ki_v = clamp(v, 0.0, 0.5)

    def set_kp_isa(self, v):
        self.kp_isa = clamp(v, 0.0, 2.0)

    def set_ti(self, v):
        self.ti = clamp(v, 0.0, 60.0)

    def set_form(self, f):
        self.form = 1 if f else 0

    def eff_gains(self, i):
        if self.form == 1:
            kp = self.kp_isa / K_AXIS[i]
            ki = self.kp_isa / (K_AXIS[i] * self.ti) if self.ti > 0 else 0.0
            return kp, ki
        return self.kp_v, self.ki_v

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


# Deterministic error sequence: cruise error, sign flip, deadband,
# saturation-sized error, recovery. Same for both arms.
E_SEQ = ([25.0] * 10 + [100.0] * 5 + [-40.0] * 8 + [3.0] * 4
         + [400.0] * 6 + [-400.0] * 6 + [50.0] * 10)


def run_arm(form, kp_v=None, ki_v=None, kp_isa=None, ti=None, axis=1):
    m = VelocityPIForm()
    m.en = [1, 1, 0]
    m.set_form(form)
    if kp_v is not None:
        m.set_kp_v(kp_v)
    if ki_v is not None:
        m.set_ki_v(ki_v)
    if kp_isa is not None:
        m.set_kp_isa(kp_isa)
    if ti is not None:
        m.set_ti(ti)
    return [m.output(axis, e) for e in E_SEQ]


class TestModelEquivalence(unittest.TestCase):
    def test_h_equivalent_gains_tick_identical_p_only(self):
        # (a) H: parallel Kp_v=0.004 <-> standard Kp_ISA=0.004*21=0.084
        par = run_arm(0, kp_v=0.004, ki_v=0.0)
        std = run_arm(1, kp_isa=0.084, ti=0.0)
        self.assertEqual(len(par), len(std))
        for a, b in zip(par, std):
            self.assertAlmostEqual(a, b, places=12)

    def test_h_equivalent_gains_tick_identical_with_ki(self):
        # (c) Ki mapping: Ki_v=0.012 <-> Ti=Kp_ISA/(K*Ki_v)
        kp_isa, ki_v = 0.084, 0.012
        ti = kp_isa / (21.0 * ki_v)
        par = run_arm(0, kp_v=0.004, ki_v=ki_v)
        std = run_arm(1, kp_isa=kp_isa, ti=ti)
        for a, b in zip(par, std):
            self.assertAlmostEqual(a, b, places=12)

    def test_v_equivalent_gains_tick_identical(self):
        # V: Kp_v=0.002 <-> Kp_ISA=0.002*34=0.068, Ki_v=0.0076
        kp_isa, ki_v = 0.068, 0.0076
        ti = kp_isa / (34.0 * ki_v)
        par = run_arm(0, kp_v=0.002, ki_v=ki_v, axis=0)
        std = run_arm(1, kp_isa=kp_isa, ti=ti, axis=0)
        for a, b in zip(par, std):
            self.assertAlmostEqual(a, b, places=12)

    def test_zero_gain_neutral_both_forms(self):
        self.assertTrue(all(u == 0.0 for u in run_arm(0, kp_v=0.0, ki_v=0.0)))
        self.assertTrue(all(u == 0.0 for u in run_arm(1, kp_isa=0.0, ti=1.0)))

    def test_kp_isa_1_is_real_gain_not_neutral(self):
        # Kp_ISA=1 on H == parallel Kp_v=1/21=0.0476: saturating authority
        std = run_arm(1, kp_isa=1.0, ti=0.0)
        par = run_arm(0, kp_v=1.0 / 21.0, ki_v=0.0)
        for a, b in zip(par, std):
            self.assertAlmostEqual(a, b, places=12)
        self.assertGreater(max(std), 1.0)  # plainly not baseline

    def test_setter_scales(self):
        m = VelocityPIForm()
        m.set_kp_isa(1.0)
        self.assertEqual(m.kp_isa, 1.0)          # 1.0 must be settable
        m.set_kp_isa(99.0)
        self.assertEqual(m.kp_isa, 2.0)          # typo guard
        m.set_kp_isa(-1.0)
        self.assertEqual(m.kp_isa, 0.0)
        m.set_ti(0.333)
        self.assertAlmostEqual(m.ti, 0.333)
        m.set_ti(-5.0)
        self.assertEqual(m.ti, 0.0)              # 0 = integral off
        m.set_kp_v(1.0)
        self.assertEqual(m.kp_v, 0.5)            # parallel scale unchanged

    def test_form_switch_keeps_other_form_gains(self):
        m = VelocityPIForm()
        m.set_kp_v(0.004)
        m.set_kp_isa(0.084)
        m.set_form(1)
        m.set_form(0)
        self.assertEqual(m.kp_v, 0.004)
        self.assertEqual(m.kp_isa, 0.084)

    def test_t_axis_held_zero_both_forms(self):
        m = VelocityPIForm()
        m.en = [1, 1, 1]
        m.set_form(1)
        m.set_kp_isa(1.0)
        self.assertEqual(m.output(2, 100.0), 0.0)


class TestSourceFormSwitch(unittest.TestCase):
    def test_form_state_and_accessors(self):
        self.assertIn("cc_vel_pi_form", SRC)
        self.assertIn("Actuator_Get_Vel_PI_Form", SRC)
        self.assertIn("Actuator_Set_Vel_PI_Form", SRC)
        self.assertIn("Actuator_Get_Vel_PI_Form", HDR)
        self.assertIn("Actuator_Set_Vel_PI_Form", HDR)

    def test_kp_isa_and_ti_accessors(self):
        for name in ("Actuator_Get_Kp_ISA_Axis", "Actuator_Set_Kp_ISA_All",
                     "Actuator_Get_Ti_Axis", "Actuator_Set_Ti_All"):
            self.assertIn(name, SRC)
            self.assertIn(name, HDR)

    def test_kp_isa_clamp_allows_1(self):
        m = re.search(r"#define\s+CC_VEL_PI_KP_ISA_MAX\s+([\d.]+)f", SRC)
        self.assertIsNotNone(m, "CC_VEL_PI_KP_ISA_MAX not defined")
        self.assertGreaterEqual(float(m.group(1)), 1.0)

    def test_plant_gain_constants(self):
        self.assertRegex(SRC, r"CC_VEL_PI_K_V\s+34(\.0)?f")
        self.assertRegex(SRC, r"CC_VEL_PI_K_H\s+21(\.0)?f")

    def test_effective_gain_mapping_in_output(self):
        # cc_vel_pi_output must derive kp/ki from form + K mapping
        body = SRC[SRC.index("static float cc_vel_pi_output"):]
        body = body[:body.index("\n}\n")]
        self.assertIn("cc_vel_pi_form", body)
        # Per-axis since spec Sec.22: axis's own Kp_ISA/Ti.
        self.assertRegex(body, r"cc_kp_isa_axis\[i\]\s*/\s*k_axis")
        self.assertRegex(body, r"cc_kp_isa_axis\[i\]\s*/\s*\(\s*k_axis\s*\*\s*cc_ti_axis\[i\]\s*\)")

    def test_parallel_setter_scale_unchanged(self):
        self.assertRegex(SRC, r"#define\s+CC_VEL_PI_KP_MAX\s+0\.5f")
        self.assertRegex(SRC, r"#define\s+CC_VEL_PI_KI_MAX\s+0\.5f")

    def test_debug_commands(self):
        for cmd in ('"piform?"', '"piform:"',
                    '"kpisa_v:"', '"kpisa_h:"', '"kpisa_t:"', '"kpisa_all:"',
                    '"ti_v:"', '"ti_h:"', '"ti_t:"', '"ti_all:"',
                    '"kpisa_v?"', '"kpisa_all?"', '"ti_v?"', '"ti_all?"'):
            self.assertIn(cmd, DBG)
        # Old shared commands abolished (spec Sec.22 naming revision).
        for cmd in ('"kpisa:"', '"piti:"', '"kpisa?"', '"piti?"'):
            self.assertNotIn(cmd, DBG)

    def test_pid_print_includes_form(self):
        pid = DBG[DBG.index('"pid:"'):]
        self.assertIn("pi_form", pid[:600])

    def test_defaults_parallel_zero_gain(self):
        self.assertRegex(SRC, r"cc_vel_pi_form\s*=\s*0")
        # Per-axis arrays since spec Sec.22, defaults all zero.
        self.assertRegex(SRC, r"cc_kp_isa_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(SRC, r"cc_ti_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")


if __name__ == "__main__":
    unittest.main()
