#!/usr/bin/env python3
"""Static policy checks for TEMP freeze hook (L2 I10/I11)."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text()
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text()
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text()


class FreezeHookPolicy(unittest.TestCase):
    def test_temp_and_removal_marked(self):
        self.assertIn("TEMP (L2 I10/I11", SRC)
        self.assertIn("REMOVAL (Phase 4)", SRC)
        self.assertIn("TEMP (L2 I10/I11", DBG)

    def test_capture_and_overlay(self):
        self.assertIn("FREEZE CAPTURE", SRC)
        self.assertIn("gl_freeze.value=aa[i]->current_position", SRC)
        self.assertIn("aa[i]->current_position=1671.0f", SRC)
        self.assertIn("aa[i]->current_position=gl_freeze.value", SRC)

    def test_resync_only_after_freeze(self):
        self.assertIn("FREEZE RESYNC", SRC)
        self.assertIn("gl_freeze.resync_pending=1", SRC)
        self.assertIn("gl_age[i]=0", SRC)

    def test_uart_and_prototypes(self):
        self.assertIn("Actuator_Freeze_Arm", HDR)
        self.assertIn("Actuator_Freeze_Disarm", HDR)
        self.assertIn('"freeze:off"', DBG)
        self.assertIn('Extract_Ints("freeze:"', DBG)


if __name__ == "__main__":
    unittest.main()
