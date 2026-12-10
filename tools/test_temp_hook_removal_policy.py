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

# Active dated TEMP diagnostic allowlist (2026-12-10 poll-order
# diagnostic, Refs #4): a TEMP marker is permitted ONLY when it is
# exactly this dated string. Any other "TEMP" still fails. When the
# diagnostic is reverted, remove its marker from this list as well so
# the lock goes back to zero-tolerance.
ALLOWLISTED_TEMP = ["TEMP diag 2026-12-10"]


class TempHookRemovalPolicy(unittest.TestCase):
    def test_hooks_absent_everywhere(self):
        for name, text in (("Actuator_Control.c", SRC),
                           ("Actuator_Control.h", HDR),
                           ("Debug_Serial.c", DBG)):
            for marker in ALLOWLISTED_TEMP:
                text = text.replace(marker, "")
            for token in HOOK_TOKENS:
                self.assertNotIn(token, text, f"{token!r} still in {name}")

    def test_active_temp_diag_is_dated(self):
        # The only TEMP occurrences in Debug_Serial.c are the dated
        # allowlisted marker; undated TEMP is still forbidden.
        self.assertIn(ALLOWLISTED_TEMP[0], DBG)
        cleaned = DBG
        for marker in ALLOWLISTED_TEMP:
            cleaned = cleaned.replace(marker, "")
        self.assertNotIn("TEMP", cleaned)

    def test_normal_glitch_gate_retained(self):
        # Gate state and update path are production logic, not hooks.
        self.assertIn("gl_last_good", SRC)
        self.assertIn("gl_gated", SRC)
        self.assertIn("gl_update(i,aa[i]->current_position", SRC)
        self.assertIn("ReadPositionSensor(aa[i])", SRC)


if __name__ == "__main__":
    unittest.main()
