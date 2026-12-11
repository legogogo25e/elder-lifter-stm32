#!/usr/bin/env python3
"""Voltage-scale variable test (spec 2026-12-11 §2.5, Refs #4).

Scope of THIS task only: add the `voltage_scale` variable (default 1.0,
clamped 0.85-1.20, settable via debug `vscale:`) plus the startup-window
scaling logic. NOT the full velocity PI (Stage 1): inside the startup
window the PI output is 0 and its integrator is frozen; on window exit
the integrator starts from 0 and no feedforward compensation is
preloaded. Tuning changes only the variable value, never the formula.

Fixed formula under test (Python mirror of the C code, same numbers):
  - effective scale = voltage_scale while inside the startup window
    (segment/leg elapsed <= 600 ms AND gated displacement along plan
    < 3 counts AND gate fresh, gl_age <= 2), else 1.0;
  - H axis scaling stays closed (effective scale always 1.0, spec §6.2);
  - inside the window: duty_ff x effective scale, a4 floor x same scale;
  - cruise duty_ff is never scaled (window exit -> scale back to 1.0);
  - PI output is 0 inside the window, integrator frozen at 0.

RED on HEAD 482e3c2: no voltage_scale variable, no vscale: command,
no window predicate, no PI freeze point in the C sources.
Run: python3 -m unittest tools.test_voltage_scale -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")


# ---------------------------------------------------------------- model
class VoltageScale:
    """Executable mirror of the C voltage_scale policy (spec §2.5)."""

    MIN = 0.85
    MAX = 1.20
    DEFAULT = 1.0
    WINDOW_MS = 600
    MOVE_COUNTS = 3.0

    def __init__(self):
        self.value = self.DEFAULT
        self.pi_int = [0.0, 0.0, 0.0]  # velocity-PI integrator, per axis

    def set(self, v):
        self.value = min(self.MAX, max(self.MIN, v))
        return self.value

    def window_active(self, axis, elapsed_ms, disp_counts, gl_age):
        if axis == 1:  # H axis scaling closed (spec §6.2)
            return False
        return (elapsed_ms <= self.WINDOW_MS
                and disp_counts < self.MOVE_COUNTS and gl_age <= 2)

    def effective(self, axis, elapsed_ms, disp_counts, gl_age):
        return self.value if self.window_active(
            axis, elapsed_ms, disp_counts, gl_age) else 1.0

    def startup_duty(self, axis, duty_ff, elapsed_ms, disp_counts, gl_age,
                     a4_floor=None):
        """duty_ff x scale; a4 floor x same scale (V only)."""
        s = self.effective(axis, elapsed_ms, disp_counts, gl_age)
        duty = duty_ff * s
        if a4_floor is not None:
            duty = max(duty, a4_floor * s)
        return duty

    def cruise_duty(self, duty_ff):
        """Cruise duty_ff is never scaled, whatever the variable is."""
        return duty_ff

    def pi_output(self, axis, in_window):
        """0 inside the window (frozen); PI not implemented yet, so 0
        outside too. Integrator is never written while frozen."""
        if in_window:
            return 0.0
        return 0.0


IN_WINDOW = dict(elapsed_ms=100, disp_counts=0.0, gl_age=0)
EXITED_TIME = dict(elapsed_ms=601, disp_counts=0.0, gl_age=0)
EXITED_MOVE = dict(elapsed_ms=100, disp_counts=3.0, gl_age=0)


class ModelTest(unittest.TestCase):
    def test_default_1_0_behaves_like_current(self):
        m = VoltageScale()
        self.assertEqual(m.value, 1.0)
        # V startup duty and a4 floor unchanged at default.
        self.assertAlmostEqual(
            m.startup_duty(0, 12.0, a4_floor=22.0, **IN_WINDOW), 22.0)
        self.assertAlmostEqual(
            m.startup_duty(0, 30.0, a4_floor=22.0, **IN_WINDOW), 30.0)

    def test_scale_085_and_120_multiply_startup_duty(self):
        m = VoltageScale()
        m.set(0.85)
        self.assertAlmostEqual(
            m.startup_duty(0, 12.0, a4_floor=22.0, **IN_WINDOW), 18.7)
        self.assertAlmostEqual(
            m.startup_duty(0, 30.0, a4_floor=22.0, **IN_WINDOW), 25.5)
        m.set(1.20)
        self.assertAlmostEqual(
            m.startup_duty(0, 12.0, a4_floor=22.0, **IN_WINDOW), 26.4)
        self.assertAlmostEqual(
            m.startup_duty(0, 30.0, a4_floor=34.0, **IN_WINDOW), 40.8)

    def test_window_exit_scale_is_always_1_0(self):
        m = VoltageScale()
        m.set(1.20)
        for kw in (EXITED_TIME, EXITED_MOVE):
            self.assertEqual(m.effective(0, **kw), 1.0)
            self.assertEqual(m.effective(2, **kw), 1.0)
            self.assertAlmostEqual(
                m.startup_duty(0, 30.0, a4_floor=22.0, **kw), 30.0)

    def test_h_axis_scaling_closed(self):
        m = VoltageScale()
        m.set(1.20)
        self.assertEqual(m.effective(1, **IN_WINDOW), 1.0)
        self.assertFalse(m.window_active(1, **IN_WINDOW))

    def test_pi_output_zero_in_window_integrator_frozen(self):
        m = VoltageScale()
        m.set(1.20)
        self.assertEqual(m.pi_output(0, in_window=True), 0.0)
        self.assertEqual(m.pi_output(2, in_window=True), 0.0)
        self.assertEqual(m.pi_int, [0.0, 0.0, 0.0])

    def test_same_voltage_toggle_scale_cruise_unchanged(self):
        m = VoltageScale()
        m.set(0.85)
        cruise_low = m.cruise_duty(55.0)
        m.set(1.20)
        cruise_high = m.cruise_duty(55.0)
        self.assertEqual(cruise_low, cruise_high)
        self.assertEqual(cruise_low, 55.0)

    def test_setter_clamps_085_to_120(self):
        m = VoltageScale()
        self.assertEqual(m.set(0.5), 0.85)
        self.assertEqual(m.set(2.0), 1.20)
        self.assertEqual(m.set(1.10), 1.10)


class SourceTest(unittest.TestCase):
    def test_variable_default_1_0(self):
        self.assertRegex(SRC, r"cc_voltage_scale\s*=\s*1\.0f")

    def test_clamp_bounds_085_120(self):
        self.assertIn("0.85", SRC)
        self.assertIn("1.20", SRC)
        self.assertRegex(SRC, r"CC_VOLTAGE_SCALE_MIN|0\.85f")
        self.assertRegex(SRC, r"CC_VOLTAGE_SCALE_MAX|1\.20f")

    def test_getter_setter_declared(self):
        self.assertIn("Actuator_Get_Voltage_Scale", HDR)
        self.assertIn("Actuator_Set_Voltage_Scale", HDR)
        self.assertIn("Actuator_Get_Voltage_Scale", SRC)
        self.assertIn("Actuator_Set_Voltage_Scale", SRC)

    def test_debug_command_vscale(self):
        self.assertIn('"vscale:"', DBG)
        self.assertIn("Actuator_Set_Voltage_Scale", DBG)
        # Query form prints the current value without changing it.
        self.assertIn('"vscale?"', DBG)
        self.assertIn("Actuator_Get_Voltage_Scale", DBG)

    def test_window_predicate_and_h_closed(self):
        self.assertIn("cc_startup_window_active", SRC)
        # V/T window: 600 ms + 3 counts + fresh gate; H closed.
        self.assertRegex(SRC, r"CC_A4_WINDOW_MS.*CC_A4_MOVE_COUNTS|"
                              r"CC_A4_MOVE_COUNTS.*CC_A4_WINDOW_MS")
        self.assertRegex(SRC, r"if\s*\(\s*i\s*==\s*1\s*\)\s*return\s*0")

    def test_v_a4_floor_scaled_by_variable(self):
        duty_fn = SRC[SRC.index("static float b1_axis_duty"):]
        self.assertIn("cc_voltage_scale", duty_fn)
        self.assertRegex(duty_fn, r"floor_duty[\s\S]*?cc_voltage_scale|"
                                  r"cc_voltage_scale[\s\S]*?floor_duty")

    def test_t_axis_scaled_h_not(self):
        duty_fn = SRC[SRC.index("static float b1_axis_duty"):]
        self.assertRegex(duty_fn,
                         r"if\s*\(\s*i\s*==\s*2\s*&&\s*cc_startup_window_active\s*\(\s*2\s*\)")

    def test_pi_freeze_point(self):
        self.assertIn("cc_vel_pi_output", SRC)
        self.assertIn("cc_vel_pi_int", SRC)
        # Integrator reset at plan start, frozen (never written) in window.
        self.assertIn("cc_vel_pi_reset", SRC)

    def test_no_live_bms_sampling_wired(self):
        # Spec §3: BMS float取值 needs separate user approval; the
        # variable is set explicitly until then. No BMS call may appear
        # in the scaling path.
        duty_fn = SRC[SRC.index("static float b1_axis_duty"):]
        self.assertNotIn("BMS_Read_Voltage", duty_fn)
        self.assertNotIn("bms.voltage", duty_fn)


if __name__ == "__main__":
    unittest.main(verbosity=2)
