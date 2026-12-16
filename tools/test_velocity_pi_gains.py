#!/usr/bin/env python3
"""Velocity-PI gains test (spec 2026-12-11 §2.1/§2.2/§2.6, Refs #4).

Scope of THIS task only: land the velocity-PI gains `Kp_v` / `Ki_v` as
tunable variables (default 0.0; per-axis arrays since spec Sec.22,
2026-12-14, settable via debug `kp_v:`/`kp_h:`/`kp_t:` or broadcast
`kp_all:` (ki likewise), readable via `kp_v?` / `kp_all?` / `pid:1`; old
`kpv:`/`kiv:` abolished 2026-12-14) plus the fixed PI law.
NOT gain tuning, NOT Stage 1/2/3 rollout, NOT L4/final, NOT loaded test.

Units (RAW, not normalized -- this is the point of the task):
  Kp_v in duty/(counts/s), Ki_v in duty/(counts/s*s). Plant DC gain K is
  about 13-16 counts/s per duty, so the modulus-optimum Kp_v is about
  0.05. Kp=1.0 is ~20x that: a 10 counts/s error would already demand
  10 duty and saturate the authority cap -- it is NOT a neutral value.
  The true neutral value is 0.0 (PI output identically 0, pure
  feedforward baseline). 1.0 is only a small starting value under a
  NORMALIZED error law (error / v_ref, dimensionless), which this spec
  does NOT use.

Fixed formula under test (Python mirror of the C code, same numbers):
  e_v = v_cmd - v_est_along (counts/s); v_cmd = ph_plan.speed (phase) or
  |dist|/T_seg (seg); v_est = cc_v_vel (V) / cc_h_vel (H) windowed diff.
  T has no windowed velocity estimate yet, so its PI output is held at 0
  until the Stage 2 estimator lands (spec §2.1 forbids the single-tick
  b1_vel diff from entering the velocity loop).
  u = Kp_v*e_v + I_v; I_v is conditional integration, dt = 0.1 s tick.
  - startup window: output 0, integrator untouched; on window exit the
    integrator starts from 0 (no feedforward compensation preloaded);
  - frozen (cut active / stale gate / reversal window / terminal
    tolerance band / stall): output 0, integrator held;
  - error reversal (sign of e_v opposite the accumulated integral):
    integrator cleared;
  - integral deadband |e_v| < 5 (V/H) / 8 (T) counts/s: integration
    frozen, P term still applies;
  - integral clamp +/-5 duty; authority cap V +/-6, H/T +/-10 duty;
  - output slew +/-1 duty/tick;
  - duty saturation (duty_ff at 95 asking for more, or at 0 asking for
    less): that tick's integration is reverted (conditional integration);
  - terminal cap/cut/coast stay downstream of the PI sum, only reduce.

RED on HEAD 081610a: no Kp_v/Ki_v variables, no kpv:/kiv: commands,
cc_vel_pi_output() still forces 0 (Stage 1 stub).
Run: python3 -m unittest tools.test_velocity_pi_gains -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


# ---------------------------------------------------------------- model
class VelocityPI:
    """Executable mirror of the C velocity-PI law (spec §2.1/§2.2)."""

    DT = 0.1            # 10 Hz control tick (gl_dt_ms = 100)
    KP_MIN, KP_MAX = 0.0, 0.5   # setter clamp; 0.5 is ~10x MO Kp, typo guard
    KI_MIN, KI_MAX = 0.0, 0.5   # setter clamp; T IMC Ki 0.18 fits inside
    INT_MAX = 5.0       # integral term clamp, +/- duty (spec §2.2)
    AUTH = (6.0, 10.0, 10.0)   # PI output authority cap V/H/T, duty
    SLEW = 1.0          # output slew limit, duty/tick
    DEADBAND = (5.0, 5.0, 8.0)  # integral freeze |e_v|, counts/s

    def __init__(self):
        self.kp = 0.0
        self.ki = 0.0
        self.int = [0.0, 0.0, 0.0]
        self.prev_out = [0.0, 0.0, 0.0]
        self.prev_window = [False, False, False]

    def set_kp(self, v):
        self.kp = min(self.KP_MAX, max(self.KP_MIN, v))
        return self.kp

    def set_ki(self, v):
        self.ki = min(self.KI_MAX, max(self.KI_MIN, v))
        return self.ki

    def reset(self):
        self.int = [0.0, 0.0, 0.0]
        self.prev_out = [0.0, 0.0, 0.0]
        self.prev_window = [False, False, False]

    def step(self, axis, e_v, duty_ff, frozen=False, in_window=False):
        """One 10 Hz tick. Returns the PI duty trim for this axis."""
        if axis == 2:
            # T: no windowed velocity estimate yet (Stage 2); PI held 0.
            return 0.0
        if in_window:
            # Frozen in the startup window: output 0, integrator untouched.
            self.prev_window[axis] = True
            self.prev_out[axis] = 0.0
            return 0.0
        if self.prev_window[axis]:
            # Window exit: integrator starts from 0, nothing preloaded.
            self.int[axis] = 0.0
            self.prev_window[axis] = False
        if frozen:
            # cut / stale gate / reversal / tolerance band / stall:
            # output 0, integrator held, output state reset to 0 so a
            # later resume slews from 0 instead of a stale value.
            self.prev_out[axis] = 0.0
            return 0.0
        if e_v * self.int[axis] < 0:
            # Error reversed against the accumulated integral: clear it.
            self.int[axis] = 0.0
        int_before = self.int[axis]
        if abs(e_v) >= self.DEADBAND[axis]:
            self.int[axis] += self.ki * e_v * self.DT
            self.int[axis] = max(-self.INT_MAX,
                                 min(self.INT_MAX, self.int[axis]))
        u = self.kp * e_v + self.int[axis]
        saturated = ((abs(u) > self.AUTH[axis] and u * e_v > 0)
                     or (duty_ff >= 95.0 and e_v > 0)
                     or (duty_ff <= 0.0 and e_v < 0))
        if saturated:
            # Saturated in the direction the error pushes, or the duty
            # itself is already saturated: revert this tick's
            # integration (conditional integration), recompute.
            self.int[axis] = int_before
            u = self.kp * e_v + self.int[axis]
        u = max(-self.AUTH[axis], min(self.AUTH[axis], u))
        # Output slew limit, +/-1 duty/tick.
        u = self.prev_out[axis] + max(-self.SLEW,
                                      min(self.SLEW, u - self.prev_out[axis]))
        self.prev_out[axis] = u
        return u

    def total_duty(self, axis, duty_ff, e_v, frozen=False, in_window=False):
        """Whole-machine duty at zero gains must equal pure feedforward."""
        return duty_ff + self.step(axis, e_v, duty_ff, frozen, in_window)


class ModelTest(unittest.TestCase):
    def test_zero_gains_output_always_zero_pure_feedforward(self):
        m = VelocityPI()
        self.assertEqual(m.kp, 0.0)
        self.assertEqual(m.ki, 0.0)
        for axis in (0, 1, 2):
            for e_v in (-200.0, -10.0, 0.0, 10.0, 200.0):
                for _ in range(5):
                    self.assertEqual(m.step(axis, e_v, 55.0), 0.0)
            self.assertEqual(m.int[axis], 0.0)
            self.assertEqual(m.total_duty(axis, 55.0, 100.0), 55.0)

    def test_small_gain_correction_proportional_to_error(self):
        m = VelocityPI()
        m.set_kp(0.05)
        m.set_ki(0.0)
        # P term only: u = 0.05 * e_v, slew (1/tick) does not bind here.
        self.assertAlmostEqual(m.step(0, 10.0, 55.0), 0.5)
        m2 = VelocityPI()
        m2.set_kp(0.05)
        self.assertAlmostEqual(m2.step(0, 20.0, 55.0), 1.0)
        # Doubling the error doubles the correction.
        self.assertAlmostEqual(m2.prev_out[0], 2 * m.prev_out[0])

    def test_integral_accumulates_linearly_then_clamps(self):
        m = VelocityPI()
        m.set_kp(0.0)
        m.set_ki(0.1)
        # e_v = 10 counts/s: int grows 0.1 * 10 * 0.1 = 0.1 duty/tick.
        for _ in range(3):
            m.step(1, 10.0, 55.0)
        self.assertAlmostEqual(m.int[1], 0.3)
        # Large sustained error: integral clamps at +/-5 duty.
        m.set_ki(0.5)
        for _ in range(50):
            m.step(1, 100.0, 55.0)
        self.assertAlmostEqual(m.int[1], 5.0)
        self.assertLessEqual(abs(m.prev_out[1]), 10.0)

    def test_authority_cap_and_slew(self):
        m = VelocityPI()
        m.set_kp(0.5)
        m.set_ki(0.0)
        # Kp*e = 50 duty >> cap: V slews 1/tick up to the +/-6 cap.
        outs = [m.step(0, 100.0, 55.0) for _ in range(8)]
        self.assertEqual(outs, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 6.0, 6.0])
        # H cap is +/-10.
        m2 = VelocityPI()
        m2.set_kp(0.5)
        outs = [m2.step(1, -100.0, 55.0) for _ in range(12)]
        self.assertEqual(outs[-1], -10.0)
        self.assertTrue(all(abs(b - a) <= 1.0
                            for a, b in zip(outs, outs[1:])))

    def test_saturation_reverts_integration(self):
        m = VelocityPI()
        m.set_kp(0.5)
        m.set_ki(0.5)
        # P alone already saturates the V cap; the integrator must not
        # accumulate behind the saturated output.
        for _ in range(20):
            m.step(0, 100.0, 55.0)
        self.assertEqual(m.int[0], 0.0)
        self.assertEqual(m.prev_out[0], 6.0)

    def test_duty_saturation_reverts_integration(self):
        m = VelocityPI()
        m.set_kp(0.0)
        m.set_ki(0.5)
        # Duty already at 95 asking for more: no integration.
        for _ in range(10):
            m.step(1, 10.0, 95.0)
        self.assertEqual(m.int[1], 0.0)
        # Duty at 0 asking for less: no integration either.
        for _ in range(10):
            m.step(1, -10.0, 0.0)
        self.assertEqual(m.int[1], 0.0)
        # Same error at mid duty integrates normally: 0.5/tick.
        for _ in range(3):
            m.step(1, 10.0, 55.0)
        self.assertAlmostEqual(m.int[1], 1.5)

    def test_freeze_resume_output_slews_from_zero(self):
        m = VelocityPI()
        m.set_kp(0.5)
        m.set_ki(0.0)
        self.assertEqual(m.step(0, 100.0, 55.0), 1.0)
        self.assertEqual(m.step(0, 100.0, 55.0, frozen=True), 0.0)
        # Resume after freeze: output slews from 0, not from the stale
        # pre-freeze value.
        self.assertEqual(m.step(0, 100.0, 55.0), 1.0)

    def test_startup_window_output_zero_integrator_frozen(self):
        m = VelocityPI()
        m.set_kp(0.05)
        m.set_ki(0.5)
        for _ in range(10):
            self.assertEqual(m.step(0, 100.0, 55.0, in_window=True), 0.0)
            self.assertEqual(m.step(1, 100.0, 55.0, in_window=True), 0.0)
        self.assertEqual(m.int, [0.0, 0.0, 0.0])

    def test_window_exit_integrator_starts_from_zero(self):
        m = VelocityPI()
        m.set_kp(0.0)
        m.set_ki(0.1)
        for _ in range(6):
            m.step(0, 100.0, 55.0, in_window=True)
        # First tick after exit: integral is exactly one step's worth.
        m.step(0, 10.0, 55.0, in_window=False)
        self.assertAlmostEqual(m.int[0], 0.1)
        self.assertAlmostEqual(m.prev_out[0], 0.1)

    def test_frozen_cut_or_stale_output_zero_integrator_held(self):
        m = VelocityPI()
        m.set_kp(0.0)
        m.set_ki(0.1)
        m.step(1, 10.0, 55.0)   # int = 0.1
        self.assertAlmostEqual(m.int[1], 0.1)
        for _ in range(5):
            self.assertEqual(m.step(1, 100.0, 55.0, frozen=True), 0.0)
        self.assertAlmostEqual(m.int[1], 0.1)

    def test_deadband_freezes_integration_not_proportional(self):
        m = VelocityPI()
        m.set_kp(0.05)
        m.set_ki(0.5)
        # |e_v| = 4 < 5 deadband: no integration, P term still applies.
        self.assertAlmostEqual(m.step(0, 4.0, 55.0), 0.2)
        self.assertEqual(m.int[0], 0.0)

    def test_error_reversal_clears_integrator(self):
        m = VelocityPI()
        m.set_kp(0.0)
        m.set_ki(0.1)
        for _ in range(5):
            m.step(0, 10.0, 55.0)
        self.assertAlmostEqual(m.int[0], 0.5)
        m.step(0, -10.0, 55.0)
        self.assertAlmostEqual(m.int[0], -0.1)

    def test_t_axis_held_zero_without_windowed_estimate(self):
        m = VelocityPI()
        m.set_kp(0.5)
        m.set_ki(0.5)
        for _ in range(10):
            self.assertEqual(m.step(2, 100.0, 55.0), 0.0)
        self.assertEqual(m.int[2], 0.0)

    def test_setter_clamps_0_to_05(self):
        m = VelocityPI()
        self.assertEqual(m.set_kp(-0.1), 0.0)
        self.assertEqual(m.set_kp(2.0), 0.5)
        self.assertEqual(m.set_ki(-1.0), 0.0)
        self.assertEqual(m.set_ki(0.05), 0.05)


class SourceTest(unittest.TestCase):
    def _pi_fn(self):
        start = SRC.index("static float cc_vel_pi_output")
        return SRC[start:SRC.index("static float b1_axis_duty", start)]

    def test_gain_variables_default_adopted_v(self):
        # Per-axis since spec Sec.22; V adopted 2026-12-14, H/T 0.
        self.assertRegex(SRC, r"cc_kp_axis\[3\]\s*=\s*\{0\.0028f,\s*0\.0f,\s*0\.0f\}")
        self.assertRegex(SRC, r"cc_ki_axis\[3\]\s*=\s*\{0\.0074f,\s*0\.0f,\s*0\.0f\}")

    def test_getter_setter_declared(self):
        # Per-axis API + broadcast setters since spec Sec.22 naming
        # revision (2026-12-14): kp_v/kp_h/kp_t, kp_all; old kpv:
        # abolished.
        for name in ("Actuator_Get_Kp_Axis", "Actuator_Set_Kp_Axis",
                     "Actuator_Get_Ki_Axis", "Actuator_Set_Ki_Axis",
                     "Actuator_Set_Kp_All", "Actuator_Set_Ki_All"):
            self.assertIn(name, HDR)
            self.assertIn(name, SRC)

    def test_setter_clamps_0_to_05(self):
        self.assertRegex(SRC, r"CC_VEL_PI_KP_MAX|0\.5f")
        self.assertIn("0.5f", SRC)

    def test_debug_commands_kp_ki_per_axis(self):
        for cmd in ('"kp_v:"', '"kp_h:"', '"kp_t:"', '"kp_all:"',
                    '"ki_v:"', '"ki_h:"', '"ki_t:"', '"ki_all:"',
                    '"kp_v?"', '"kp_all?"', '"ki_v?"', '"ki_all?"'):
            self.assertIn(cmd, DBG)
        # Old shared-pair commands abolished (kp_v now = V-axis Kp).
        for cmd in ('"kpv:"', '"kiv:"', '"kpv?"', '"kiv?"'):
            self.assertNotIn(cmd, DBG)
        self.assertIn("Actuator_Set_Kp_All", DBG)
        self.assertIn("Actuator_Set_Ki_All", DBG)
        self.assertIn("Actuator_Get_Kp_Axis", DBG)
        self.assertIn("Actuator_Get_Ki_Axis", DBG)

    def test_pid_print_shows_gains(self):
        # Per-axis print since spec Sec.22: kp_v=.. ki_v=.. kp_h=.. (%.4f
        # so 0.0014-scale gains stay readable on readback).
        self.assertRegex(SRC, r"kp_v=%\.4f ki_v=%\.4f kp_h=%\.4f ki_h=%\.4f kp_t=%\.4f ki_t=%\.4f")

    def test_pi_law_proportional_plus_integral(self):
        fn = self._pi_fn()
        self.assertIn("cc_kp_axis[i]", fn)
        self.assertIn("cc_ki_axis[i]", fn)
        self.assertIn("cc_vel_pi_int", fn)
        self.assertRegex(fn, r"e_v")

    def test_window_freeze_and_exit_from_zero(self):
        fn = self._pi_fn()
        self.assertIn("cc_startup_window_active", fn)
        self.assertRegex(fn, r"prev_window|window.*exit|exit.*window",
                         "window-exit integrator reset")

    def test_integral_clamp_and_authority_cap(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"CC_VEL_PI_INT_MAX|5\.0f")  # integral clamp +/-5 duty
        self.assertRegex(fn, r"6\.0f|AUTH.*6")  # V authority cap +/-6
        self.assertRegex(fn, r"10\.0f|AUTH.*10")  # H/T authority cap +/-10

    def test_output_slew_limit(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"SLEW|1\.0f")

    def test_t_axis_held_zero(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"if\s*\(\s*i\s*==\s*2\s*\)\s*return\s*0\.0f")

    def test_no_dead_code_pid_revival(self):
        fn = self._pi_fn()
        self.assertNotIn("PositionPID", fn)
        self.assertNotIn("IncrementalPID", fn)
        self.assertNotIn("UpdateActuator", fn)

    def test_call_site_error_and_downstream_terminal(self):
        duty_fn = SRC[SRC.index("static float b1_axis_duty"):]
        # v_cmd from phase speed or |dist|/T_seg; e_v = v_cmd - v_pi_along
        # (unclamped estimator, spec Sec.26; cut clamp stays on v_along).
        self.assertIn("cc_vel_pi_output", duty_fn)
        self.assertRegex(duty_fn, r"v_cmd|vplan")
        self.assertRegex(duty_fn, r"e_v\s*=\s*v_cmd\s*-\s*v_pi_along")
        # PI sum stays upstream of terminal cap/cut: the cap block
        # (V cap first) follows the PI call. (ph_terminal_eligible is
        # also called earlier as the cut-eligibility gate; cut returns
        # 0 before the PI is ever reached, which is the freeze.)
        pi_pos = duty_fn.index("cc_vel_pi_output(i")
        self.assertLess(pi_pos, duty_fn.index(
            "if(i==0 && !seg_hold && ph_terminal_eligible", pi_pos))  # Sec.43 hold guard

    def test_voltage_scale_untouched_default_1_0(self):
        self.assertRegex(SRC, r"cc_voltage_scale\s*=\s*1\.0f")


if __name__ == "__main__":
    unittest.main(verbosity=2)
