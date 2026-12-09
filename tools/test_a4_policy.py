#!/usr/bin/env python3
"""Static policy test for a4 start boost (spec 2026-12-09).

RED on HEAD 57f79f0: no start boost; baseline panel static-start
V delay up to 501 ms (gate <=300). After the fix: V-only bounded
duty floor while unmoved/in-window/gate-fresh, terminal cap still
applied after boost; H/T paths and V terminal params unchanged.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


class A4PolicyTest(unittest.TestCase):
    def test_boost_macros_present(self):
        for macro in ("CC_A4_POS_DUTY", "CC_A4_NEG_DUTY",
                      "CC_A4_WINDOW_MS", "CC_A4_MOVE_COUNTS"):
            self.assertTrue(macro in SRC, f"missing {macro}")

    def test_boost_bounded_conditions(self):
        # V only, elapsed window, unmoved displacement, fresh gate.
        self.assertTrue(re.search(
            r"CC_A4_WINDOW_MS.*CC_A4_MOVE_COUNTS|"
            r"CC_A4_MOVE_COUNTS.*CC_A4_WINDOW_MS", SRC, re.S),
            "boost window/move conditions not together")
        self.assertTrue("gl_age[0]<=2" in SRC)

    def test_terminal_cap_after_boost(self):
        boost = SRC.find("CC_A4_POS_DUTY", SRC.find("b1_axis_duty"))
        cap = SRC.find("cc_v_cap(dir,rem_along", SRC.find("b1_axis_duty"))
        self.assertTrue(0 < boost < cap,
                        "boost must precede terminal cap in duty path")

    def test_ht_and_terminal_params_retained(self):
        for token in ("CC_V_DOWN_LOW 14.0f", "CC_V_UP_LOW 24.0f",
                      "CC_H_POS_LOW 13.0f", "CC_T_POS_LOW 30.0f",
                      "b1_t_cap", "cc_h_cap"):
            self.assertTrue(token in SRC, f"retained token missing {token}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
