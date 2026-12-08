#!/usr/bin/env python3
"""Static policy test for terminal-error handling in Actuator_Control.c.

User decision 2026-12-08: terminal overshoot / retry-exhausted must not
latch the whole machine. They become a one-shot warning, the axis is
done/degraded for that segment, and the trajectory may continue.
Position-unknown NO_SYNC / N_FAULT remain whole-machine FAULTs.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


class TerminalDegradedPolicyTest(unittest.TestCase):
    def test_terminal_errors_do_not_enter_fault(self):
        self.assertFalse(re.search(r'gl_enter_fault\([^;]*"(?:overshoot|retry-exhausted)"', SRC), "terminal error still enters FAULT")

    def test_position_unknown_faults_are_retained(self):
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"NO_SYNC"', SRC), "NO_SYNC FAULT removed")
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"N_FAULT"', SRC), "N_FAULT FAULT removed")

    def test_degraded_state_is_one_shot_and_reset_per_plan(self):
        self.assertTrue("b1_degraded[3]" in SRC, "missing b1_degraded[3] state")
        self.assertTrue(re.search(r"b1_degraded\[i\]=0", SRC), "degraded state not reset")
        self.assertTrue(re.search(r"if\(!b1_degraded\[i\]\)", SRC), "warning is not one-shot")
        self.assertTrue("TERMINAL WARN" in SRC, "missing TERMINAL WARN log")

    def test_segment_can_finish_with_degraded_axis(self):
        body = re.search(
            r"static bool IsTargetReached\(void\) \{(.*?)\n\}",
            SRC,
            flags=re.S,
        )
        self.assertIsNotNone(body)
        self.assertTrue("b1_degraded[i]" in body.group(1), "IsTargetReached ignores degraded axes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
