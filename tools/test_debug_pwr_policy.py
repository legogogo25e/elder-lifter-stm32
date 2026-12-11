#!/usr/bin/env python3
"""Debug pwr: command restore policy test (2026-12-11, Refs #4).

Spec docs/superpowers/specs/2026-12-11-debug-pwr-command-spec.md:
  - `pwr:` (bare, or `pwr:1`, value ignored) immediately triggers
    GPIO_Trigger_Power_Switch() (PA15 pulse 100 ms);
  - only when still (ActuatorSystem_GetState() != SYSTEM_MOVING) AND
    all four motor outputs are 0; otherwise refuse and print the reason;
  - prints `trigger power switch` and `Lifter power off` BEFORE triggering;
  - inside the Debug_Enable gate; auto-off 3600 s / panel opcode 11 /
    frozen oracle / trim / V-delay gate untouched.

Source assertions only: the refusal branches are not exercised live
(motion + power-off command must never be combined on the real rig).

Run: python3 tools/test_debug_pwr_policy.py
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

DBG_C = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
MOTOR_H = (ROOT / "Core/Inc/Motor.h").read_text(encoding="utf-8")
MOTOR_C = (ROOT / "Core/Src/Motor.c").read_text(encoding="utf-8")
GPIO_C = (ROOT / "Core/Src/GPIO.c").read_text(encoding="utf-8")


def active_lines(text):
    """Lines that are not //-commented out (leading whitespace allowed)."""
    return [ln for ln in text.splitlines()
            if not ln.lstrip().startswith("//")]


class PwrParseTest(unittest.TestCase):
    def test_pwr_parse_is_active_not_commented(self):
        act = active_lines(DBG_C)
        hits = [ln for ln in act if '"pwr:"' in ln or "'pwr:'" in ln
                or "pwr:" in ln and "strncmp" in ln]
        self.assertTrue(hits, "no active (uncommented) pwr: handling found")

    def test_bare_pwr_accepted_not_only_extract_keyword(self):
        # Extract_Keyword requires a digit after ':'; bare `pwr:` would be
        # silently dropped. Active handling must prefix-match "pwr:".
        act = "\n".join(active_lines(DBG_C))
        self.assertRegex(act, r'strncmp\s*\(\s*\(char\s*\*\)\s*rx_data\s*,\s*"pwr:"\s*,\s*4\s*\)'
                         r'|memcmp\s*\(\s*rx_data\s*,\s*"pwr:"\s*,\s*4\s*\)')

    def test_pwr_inside_debug_enable_gate(self):
        dbg_text = "\n".join(active_lines(DBG_C))
        self.assertIn('"pwr:"', dbg_text)
        self.assertLess(dbg_text.index("if(Debug_Enable!=0)"),
                        dbg_text.index('"pwr:"'))

    def test_prints_before_trigger(self):
        act = "\n".join(active_lines(DBG_C))
        self.assertIn("trigger power switch", act)
        self.assertIn("Lifter power off", act)
        self.assertIn("GPIO_Trigger_Power_Switch();", act)
        i_trig = act.index("trigger power switch")
        i_off = act.index("Lifter power off")
        i_call = act.index("GPIO_Trigger_Power_Switch();", i_trig)
        self.assertLess(i_trig, i_call)
        self.assertLess(i_off, i_call)


class PwrSafetyGateTest(unittest.TestCase):
    def test_moving_refused(self):
        act = "\n".join(active_lines(DBG_C))
        self.assertIn("ActuatorSystem_GetState()", act)
        self.assertIn("SYSTEM_MOVING", act)
        self.assertIn("pwr refused: moving", act)

    def test_nonzero_output_refused(self):
        act = "\n".join(active_lines(DBG_C))
        self.assertIn("Motor_Get_Output", act)
        self.assertIn("pwr refused: output nonzero", act)

    def test_all_four_motors_checked(self):
        act = "\n".join(active_lines(DBG_C))
        for motor in ("VER_MOTOR", "HOR_MOTOR", "TILT_MOTOR", "LATCH_MOTOR"):
            self.assertIn("Motor_Get_Output(%s)" % motor, act)


class MotorGetterTest(unittest.TestCase):
    def test_getter_declared(self):
        self.assertIn("Motor_Get_Output", MOTOR_H)

    def test_getter_returns_pwm_fields(self):
        self.assertIn("Motor_Get_Output", MOTOR_C)
        for field in ("motor.pwm1", "motor.pwm2", "motor.pwm3", "motor.pwm4"):
            self.assertIn(field, MOTOR_C)


class UntouchedPathsTest(unittest.TestCase):
    def test_trigger_body_unchanged(self):
        # PA15 set, 100 ms delay, reset -- the shared trigger, not modified.
        self.assertIn("HAL_GPIO_WritePin(PWR_SW_PORT, PWR_SW_PIN, GPIO_PIN_SET)",
                      GPIO_C)
        self.assertIn("HAL_Delay(100)", GPIO_C)
        self.assertIn("HAL_GPIO_WritePin(PWR_SW_PORT, PWR_SW_PIN, GPIO_PIN_RESET)",
                      GPIO_C)

    def test_no_other_command_removed(self):
        # Spot-check that neighbouring debug commands are still active.
        act = "\n".join(active_lines(DBG_C))
        for kw in ('"stop:"', '"seg:"', '"run:"', '"home:"', '"encoder:"'):
            self.assertIn(kw, act)


if __name__ == "__main__":
    unittest.main(verbosity=2)
