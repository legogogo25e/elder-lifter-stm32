#!/usr/bin/env python3
"""Adopt V-axis PI gains as firmware defaults (Refs #4).

User ruling 2026-12-14 12:51 HKT: per-axis Kp/Ki are independent,
one axis worsening must not block another; adopt V first, keep
optimising H. Late in the project each optimisation is small but
positive-return, so the adoption threshold drops to "measured
improvement adopts" (relative-improvement gate removed, absolute
target recorded only; safety gates unchanged).

Evidence: speed-accuracy calibration 2026-12-14 (53.46-53.87 V,
empty load): V cruise |err| median 11.82 -> 7.64% at
kp_v=0.0028/ki_v=0.0074; H worsened (estimator bias), kp_h/ki_h
stay 0 until the H velocity estimator is fixed. T PI forced 0.

Defaults after adoption: cc_kp_axis={0.0028,0,0},
cc_ki_axis={0.0074,0,0}, enable mask {1,1,0}=3 (bit0 V added so
the adopted V gains actually act; bit1 H kept as before, inert
while H gains are 0; bit2 T off and forced 0 regardless).
Standard-form gains stay 0, form 0.

RED on HEAD 8de480d: defaults all zero, mask {0,1,0}=2 (V off),
no adoption rule in AGENTS.md.
Run: python3 -m unittest tools.test_adopt_v_pi_gains -v
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
AGENTS = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

KP_DEF = (0.0028, 0.0, 0.0)
KI_DEF = (0.0074, 0.0, 0.0)
EN_DEF = (1, 1, 0)
AUTH = (6.0, 10.0, 10.0)
DEADBAND = (5.0, 5.0, 8.0)


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class DefaultPI:
    """Mirror of cc_vel_pi_output at adopted defaults (form 0)."""

    DT = 0.1
    INT_MAX = 5.0
    SLEW = 1.0

    def __init__(self):
        self.kp = list(KP_DEF)
        self.ki = list(KI_DEF)
        self.en = list(EN_DEF)
        self.int_ = [0.0, 0.0, 0.0]
        self.prev = [0.0, 0.0, 0.0]

    def output(self, i, e_v, duty_ff=50.0, frozen=False):
        if not self.en[i] or i == 2 or frozen:
            self.prev[i] = 0.0
            return 0.0
        kp, ki = self.kp[i], self.ki[i]
        if e_v * self.int_[i] < 0.0:
            self.int_[i] = 0.0
        int_before = self.int_[i]
        if abs(e_v) >= DEADBAND[i]:
            self.int_[i] = clamp(self.int_[i] + ki * e_v * self.DT,
                                 -self.INT_MAX, self.INT_MAX)
        u = kp * e_v + self.int_[i]
        saturated = ((abs(u) > AUTH[i] and u * e_v > 0.0)
                     or (duty_ff >= 95.0 and e_v > 0.0)
                     or (duty_ff <= 0.0 and e_v < 0.0))
        if saturated:
            self.int_[i] = int_before
            u = kp * e_v + self.int_[i]
        u = clamp(u, -AUTH[i], AUTH[i])
        u = self.prev[i] + clamp(u - self.prev[i], -self.SLEW, self.SLEW)
        self.prev[i] = u
        return u


E_SEQ = [25.0] * 10 + [-40.0] * 8 + [100.0] * 5


class TestModelAdoptedDefaults(unittest.TestCase):
    def test_v_pi_active_at_defaults(self):
        m = DefaultPI()
        outs = [m.output(0, e) for e in E_SEQ]
        self.assertTrue(any(u != 0.0 for u in outs))
        # authority cap V +/-6 duty respected
        self.assertTrue(all(abs(u) <= 6.0 for u in outs))

    def test_h_t_zero_at_defaults(self):
        m = DefaultPI()
        for axis in (1, 2):
            for e in E_SEQ:
                self.assertEqual(m.output(axis, e), 0.0)
        self.assertEqual(m.int_[1:], [0.0, 0.0])

    def test_mask_includes_v(self):
        mask = sum(b << i for i, b in enumerate(EN_DEF))
        self.assertEqual(mask & 1, 1)   # V enabled: gains act
        self.assertEqual(mask & 4, 0)   # T off


class TestSourceAdoptedDefaults(unittest.TestCase):
    def test_kp_ki_defaults_v_only(self):
        self.assertRegex(
            SRC, r"cc_kp_axis\[3\]\s*=\s*\{0\.0028f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(
            SRC, r"cc_ki_axis\[3\]\s*=\s*\{0\.0074f,\s*0\.0f,\s*0\.0f\}")

    def test_enable_mask_default_v_and_h(self):
        self.assertRegex(SRC, r"cc_vel_pi_en\[3\]\s*=\s*\{\s*1\s*,\s*1\s*,\s*0\s*\}")

    def test_standard_form_defaults_still_zero(self):
        self.assertRegex(SRC, r"cc_vel_pi_form\s*=\s*0")
        self.assertRegex(
            SRC, r"cc_kp_isa_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(
            SRC, r"cc_ti_axis\[3\]\s*=\s*\{0\.0f,\s*0\.0f,\s*0\.0f\}")

    def test_t_forced_zero_retained(self):
        start = SRC.index("static float cc_vel_pi_output")
        fn = SRC[start:SRC.index("static float b1_axis_duty", start)]
        self.assertRegex(fn, r"if\s*\(\s*i\s*==\s*2\s*\)\s*return\s*0\.0f")


class TestAdoptionRuleInAgents(unittest.TestCase):
    def test_adoption_rule_section(self):
        self.assertIn("採納規則", AGENTS)
        self.assertIn("逐軸獨立", AGENTS)
        self.assertIn("有實測改善即採納", AGENTS)
        self.assertIn("安全門不變", AGENTS)


if __name__ == "__main__":
    unittest.main()
