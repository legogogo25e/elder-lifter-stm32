#!/usr/bin/env python3
"""Per-axis velocity-PI enable + terminal-cut prev_out reset (Stage 1, Refs #4).

Scope of THIS task only: split the shared Kp_v/Ki_v pair's effect by
axis (H on, V/T off) and fix the cut-path stale prev_out the task
flagged. NOT gain tuning, NOT T estimator, NOT Stage 2/3, NOT L4/final.

Design (decided after reading the code, spec §2.6):
  - `cc_vel_pi_en[3]`, default {1,1,0} (V on, H on, T off), i.e. mask 3
    (was {0,1,0}/mask 2 until V-gain adoption 2026-12-14)
    (bit0 V, bit1 H, bit2 T). Defaults encode the approved Stage 1
    configuration; with Kp_v=Ki_v=0.0 the enable state is behaviourally
    inert, so the default is safe and survives reboot with no commands.
  - Runtime switch: debug `pien:<mask>` (setter clamps 0-7),
    `pien?` reads `pi_en V=0 H=1 T=0 (mask=2)`, `pid:1` prints it too.
  - Disabled axis: PI output identically 0, integrator held (not
    cleared), prev_out reset to 0 so a later re-enable slews from 0.
  - T stays held at 0 even if its enable bit is set: T has no windowed
    velocity estimate yet (spec §2.1 forbids b1_vel in the loop), so
    the `if(i==2) return 0.0f` guard stays until the Stage 2 estimator.
  - Cut-path fix (task item 2, read from the code): while b1_cut[i]
    is set, b1_axis_duty returns 0 BEFORE reaching the PI call, so
    cc_vel_pi_output() is never invoked during a cut and
    cc_vel_pi_prev[i] keeps its pre-cut value; the first redrive tick
    then slews from that stale value. The frozen flag's cut term
    (pi_frozen) is dead in that path for the same reason. Fix:
    cc_vel_pi_cut_reset(i) (prev_out -> 0, integrator HELD, mirroring
    the frozen branch) called at the top of the cut block and on the
    done-axis redrive fall-through, the two paths where the PI is not
    called while the axis is parked at 0.

RED on HEAD 758dd0b: no cc_vel_pi_en, no pien:/pien? commands, no
cc_vel_pi_cut_reset, cut block and done-redrive path leave prev_out
stale. The model tests below encode the specified behaviour; the
source tests are the RED.
Run: python3 -m unittest tools.test_velocity_pi_enable -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


# ---------------------------------------------------------------- model
class VelocityPIEnabled:
    """Executable mirror of the C velocity-PI law WITH per-axis enable
    and the cut/done-redrive prev_out reset (spec §2.1/§2.2/§2.6)."""

    DT = 0.1
    INT_MAX = 5.0
    AUTH = (6.0, 10.0, 10.0)
    SLEW = 1.0
    DEADBAND = (5.0, 5.0, 8.0)

    def __init__(self):
        self.kp = 0.0
        self.ki = 0.0
        self.en = [True, True, False]  # V on, H on, T off (mask 3)
        self.int = [0.0, 0.0, 0.0]
        self.prev_out = [0.0, 0.0, 0.0]
        self.prev_window = [False, False, False]

    def set_kp(self, v):
        self.kp = min(0.5, max(0.0, v))
        return self.kp

    def set_ki(self, v):
        self.ki = min(0.5, max(0.0, v))
        return self.ki

    def mask(self):
        m = 0
        for i, e in enumerate(self.en):
            if e:
                m |= (1 << i)
        return m

    def set_mask(self, m):
        m = int(m)
        m = min(7, max(0, m))
        self.en = [bool(m & 1), bool(m & 2), bool(m & 4)]
        return m

    def cut_tick(self, axis):
        """Models the FIXED C cut path: PI is not called while cut is
        active; the cut block resets prev_out to 0, integrator held."""
        self.prev_out[axis] = 0.0

    def done_redrive_tick(self, axis):
        """Models the FIXED C done-axis redrive fall-through: same
        prev_out reset, integrator held."""
        self.prev_out[axis] = 0.0

    def reset(self):
        self.int = [0.0, 0.0, 0.0]
        self.prev_out = [0.0, 0.0, 0.0]
        self.prev_window = [False, False, False]

    def step(self, axis, e_v, duty_ff, frozen=False, in_window=False):
        if not self.en[axis]:
            # Disabled: output 0, integrator held, prev_out reset so a
            # later re-enable slews from 0.
            self.prev_out[axis] = 0.0
            return 0.0
        if axis == 2:
            # T: no windowed velocity estimate yet (Stage 2); PI held 0
            # even if the enable bit is set.
            return 0.0
        if in_window:
            self.prev_window[axis] = True
            self.prev_out[axis] = 0.0
            return 0.0
        if self.prev_window[axis]:
            self.int[axis] = 0.0
            self.prev_window[axis] = False
        if frozen:
            self.prev_out[axis] = 0.0
            return 0.0
        if e_v * self.int[axis] < 0:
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
            self.int[axis] = int_before
            u = self.kp * e_v + self.int[axis]
        u = max(-self.AUTH[axis], min(self.AUTH[axis], u))
        u = self.prev_out[axis] + max(-self.SLEW,
                                      min(self.SLEW, u - self.prev_out[axis]))
        self.prev_out[axis] = u
        return u

    def total_duty(self, axis, duty_ff, e_v, frozen=False, in_window=False):
        return duty_ff + self.step(axis, e_v, duty_ff, frozen, in_window)


class ModelTest(unittest.TestCase):
    def test_default_enable_is_v_and_h_mask_3(self):
        m = VelocityPIEnabled()
        self.assertEqual(m.en, [True, True, False])
        self.assertEqual(m.mask(), 3)

    def test_h_enabled_pi_applies(self):
        m = VelocityPIEnabled()
        m.set_kp(0.05)
        self.assertAlmostEqual(m.step(1, 10.0, 55.0), 0.5)
        m2 = VelocityPIEnabled()
        m2.set_kp(0.05)
        self.assertAlmostEqual(m2.step(1, 20.0, 55.0), 1.0)

    def test_v_disabled_output_always_zero_integrator_untouched(self):
        m = VelocityPIEnabled()
        m.en[0] = False  # explicit disable (default on since adoption)
        m.set_kp(0.5)
        m.set_ki(0.5)
        for _ in range(10):
            self.assertEqual(m.step(0, 100.0, 55.0), 0.0)
        self.assertEqual(m.int[0], 0.0)
        self.assertEqual(m.prev_out[0], 0.0)

    def test_t_disabled_output_always_zero(self):
        m = VelocityPIEnabled()
        m.set_kp(0.5)
        m.set_ki(0.5)
        for _ in range(10):
            self.assertEqual(m.step(2, 100.0, 55.0), 0.0)
        self.assertEqual(m.int[2], 0.0)

    def test_t_enabled_bit_still_held_zero_without_estimator(self):
        m = VelocityPIEnabled()
        m.set_mask(7)  # all three bits on, incl. T
        m.set_kp(0.5)
        m.set_ki(0.5)
        for _ in range(10):
            self.assertEqual(m.step(2, 100.0, 55.0), 0.0)

    def test_zero_gains_baseline_unchanged_for_any_mask(self):
        for mask in (0, 1, 2, 3, 4, 5, 6, 7):
            m = VelocityPIEnabled()
            m.set_mask(mask)
            for axis in (0, 1, 2):
                for e_v in (-200.0, -10.0, 0.0, 10.0, 200.0):
                    self.assertEqual(m.total_duty(axis, 55.0, e_v), 55.0)

    def test_disable_mid_run_zeroes_output_and_reenable_slews_from_zero(self):
        m = VelocityPIEnabled()
        m.set_kp(0.5)
        outs = [m.step(1, 100.0, 55.0) for _ in range(3)]
        self.assertEqual(outs, [1.0, 2.0, 3.0])
        m.set_mask(0)  # H off mid-run
        self.assertEqual(m.step(1, 100.0, 55.0), 0.0)
        self.assertEqual(m.prev_out[1], 0.0)
        m.set_mask(2)  # H back on
        self.assertEqual(m.step(1, 100.0, 55.0), 1.0)

    def test_cut_ticks_hold_integrator_reset_prev_resume_slews_from_zero(self):
        m = VelocityPIEnabled()
        m.set_kp(0.05)
        m.set_ki(0.5)
        # Drive H up with an error that does NOT saturate (else
        # conditional integration reverts every tick and int stays 0):
        # e_v=10 -> int grows 0.5/tick, prev_out 1.0/1.5/2.0/2.5.
        for _ in range(4):
            m.step(1, 10.0, 55.0)
        self.assertEqual(m.prev_out[1], 2.5)
        int_before = m.int[1]
        self.assertAlmostEqual(int_before, 2.0)
        # Terminal cut: PI not called for 5 ticks; the cut block resets
        # prev_out to 0 while the integrator is HELD (not cleared).
        for _ in range(5):
            m.cut_tick(1)
        self.assertEqual(m.prev_out[1], 0.0)
        self.assertAlmostEqual(m.int[1], int_before)
        # First redrive tick slews from 0, not from the stale 6.0.
        self.assertEqual(m.step(1, 100.0, 55.0), 1.0)

    def test_done_redrive_resets_prev_holds_integrator(self):
        m = VelocityPIEnabled()
        m.set_kp(0.05)
        m.set_ki(0.5)
        # Same non-saturating drive as the cut test: 4 ticks at e_v=10
        # -> prev_out 2.5, integrator 2.0.
        for _ in range(4):
            m.step(1, 10.0, 55.0)
        self.assertEqual(m.prev_out[1], 2.5)
        int_before = m.int[1]
        self.assertAlmostEqual(int_before, 2.0)
        m.done_redrive_tick(1)
        self.assertEqual(m.prev_out[1], 0.0)
        self.assertAlmostEqual(m.int[1], int_before)
        self.assertEqual(m.step(1, 100.0, 55.0), 1.0)

    def test_mask_setter_clamps_0_to_7(self):
        m = VelocityPIEnabled()
        self.assertEqual(m.set_mask(-1), 0)
        self.assertEqual(m.en, [False, False, False])
        self.assertEqual(m.set_mask(9), 7)
        self.assertEqual(m.en, [True, True, True])
        self.assertEqual(m.set_mask(5), 5)  # V + T


class SourceTest(unittest.TestCase):
    def _pi_fn(self):
        start = SRC.index("static float cc_vel_pi_output")
        return SRC[start:SRC.index("static float b1_axis_duty", start)]

    def _duty_fn(self):
        start = SRC.index("static float b1_axis_duty")
        return SRC[start:SRC.index("void ActuatorSystem_SetTarget", start)]

    def test_enable_array_default_v_and_h(self):
        self.assertRegex(SRC, r"cc_vel_pi_en\[3\]\s*=\s*\{\s*1\s*,\s*1\s*,\s*0\s*\}")

    def test_mask_getter_setter_declared_and_defined(self):
        self.assertIn("Actuator_Get_Vel_PI_En_Mask", HDR)
        self.assertIn("Actuator_Set_Vel_PI_En_Mask", HDR)
        self.assertIn("Actuator_Get_Vel_PI_En_Mask", SRC)
        self.assertIn("Actuator_Set_Vel_PI_En_Mask", SRC)

    def test_pi_output_checks_enable_and_resets_prev_when_off(self):
        fn = self._pi_fn()
        self.assertIn("cc_vel_pi_en[i]", fn)
        self.assertRegex(fn, r"if\s*\(\s*!cc_vel_pi_en\[i\]\s*\)")

    def test_t_axis_still_held_zero(self):
        fn = self._pi_fn()
        self.assertRegex(fn, r"if\s*\(\s*i\s*==\s*2\s*\)\s*return\s*0\.0f")

    def test_cut_reset_helper_defined(self):
        self.assertIn("cc_vel_pi_cut_reset", SRC)
        self.assertRegex(SRC, r"cc_vel_pi_prev\[i\]\s*=\s*0\.0f")

    def test_cut_block_calls_cut_reset(self):
        duty = self._duty_fn()
        cut_start = duty.index("if(b1_cut[i]){")
        cut_end = duty.index("float duty;", cut_start)
        self.assertIn("cc_vel_pi_cut_reset(i)", duty[cut_start:cut_end])

    def test_done_redrive_calls_cut_reset(self):
        duty = self._duty_fn()
        done_start = duty.index("if(b1_done[i]){")
        done_end = duty.index("float rem=x->target_position", done_start)
        self.assertIn("cc_vel_pi_cut_reset(i)", duty[done_start:done_end])

    def test_debug_commands_pien(self):
        self.assertIn('"pien:"', DBG)
        self.assertIn('"pien?"', DBG)
        self.assertIn("Actuator_Set_Vel_PI_En_Mask", DBG)
        self.assertIn("Actuator_Get_Vel_PI_En_Mask", DBG)

    def test_pid_print_shows_enable(self):
        self.assertIn("pi_en", DBG)

    def test_no_dead_code_pid_revival(self):
        fn = self._pi_fn()
        self.assertNotIn("PositionPID", fn)
        self.assertNotIn("IncrementalPID", fn)
        self.assertNotIn("UpdateActuator", fn)


if __name__ == "__main__":
    unittest.main(verbosity=2)
