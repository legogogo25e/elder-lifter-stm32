#!/usr/bin/env python3
"""Phase 4 policy: TEMP glitch/freeze fault-injection hooks removed.

The injection hooks (glitch:/freeze: UART commands, arm/disarm
prototypes, read-loop RAW replacement) must be gone with no #ifdef
left behind, while the normal glitch gate logic stays.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(errors="replace")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(errors="replace")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(errors="replace")

HOOK_TOKENS = [
    "TEMP",
    "gl_hook",
    "gl_freeze",
    "Actuator_Glitch_Arm",
    "Actuator_Glitch_Disarm",
    "Actuator_Freeze_Arm",
    "Actuator_Freeze_Disarm",
    "GLITCH ARM",
    "FREEZE ARM",
    "FREEZE RESYNC",
    '"glitch:',
    '"freeze:',
]


class TempHookRemovalPolicy(unittest.TestCase):
    def test_hooks_absent_everywhere(self):
        for name, text in (("Actuator_Control.c", SRC),
                           ("Actuator_Control.h", HDR),
                           ("Debug_Serial.c", DBG)):
            for token in HOOK_TOKENS:
                self.assertNotIn(token, text, f"{token!r} still in {name}")

    def test_normal_glitch_gate_retained(self):
        # Gate state and update path are production logic, not hooks.
        self.assertIn("gl_last_good", SRC)
        self.assertIn("gl_gated", SRC)
        self.assertIn("gl_update(i,aa[i]->current_position", SRC)
        self.assertIn("ReadPositionSensor(aa[i])", SRC)


if __name__ == "__main__":
    unittest.main()
