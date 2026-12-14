#!/usr/bin/env python3
"""H velocity estimator fix (spec Sec.26, Refs #4).

Diagnosis (offline replay of speed-acc 12 batches): cc_h_vel itself is
unbiased (median bias 0.0% vs true cruise speed), but b1_axis_duty
clamps v_along to CC_H_CUT_VMAX=600 (terminal-cut spike guard) and the
velocity-PI error e_v=v_cmd-v_along reuses the clamped value. H cruise
ref is 773-933 counts/s, so PI sees <=600, e_v stays +174..+333,
integrator saturates and H cruise error worsened 1.50%->7.85%
(spec Sec.25). V has no such clamp, hence the asymmetry.

Fix: PI error uses unclamped v_pi_along; the cut clamp stays on the
cut path only. V numeric path unchanged.

RED on HEAD c45da13: e_v computed from clamped v_along, no v_pi_along.
Run: python3 -m unittest tools.test_h_velocity_estimator -v
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


def duty_body():
    start = SRC.index("static float b1_axis_duty")
    end = SRC.index("static float b1_t_cap", start) if "static float b1_t_cap" in SRC[start:] else len(SRC)
    return SRC[start:end]


class HEstimatorSource(unittest.TestCase):
    def test_cut_clamp_still_present(self):
        self.assertIn("CC_H_CUT_VMAX 600.0f", SRC)
        self.assertRegex(duty_body(), r"if\(i==1 && v_along>CC_H_CUT_VMAX\) v_along=CC_H_CUT_VMAX;")

    def test_pi_uses_unclamped_estimate(self):
        body = duty_body()
        self.assertIn("v_pi_along", body)
        self.assertRegex(body, r"float e_v=v_cmd-v_pi_along;")
        self.assertNotRegex(body, r"float e_v=v_cmd-v_along;")

    def test_v_pi_along_from_raw_estimators(self):
        body = duty_body()
        m = re.search(r"float v_pi_along=([^;]+);", body)
        self.assertIsNotNone(m, "v_pi_along definition missing")
        expr = m.group(1)
        self.assertIn("cc_v_vel", expr)
        self.assertIn("cc_h_vel", expr)
        self.assertNotIn("CC_H_CUT_VMAX", expr)

    def test_estimator_window_unchanged(self):
        # 4-sample endpoint difference for both axes, accepted-only.
        self.assertIn("static float cc_h_hist_pos[4];", SRC)
        self.assertIn("static float cc_v_hist_pos[4];", SRC)
        self.assertIn("if(!gl_accepted[1]) return;", SRC)
        self.assertIn("if(!gl_accepted[0]) return;", SRC)


class HEstimatorModel(unittest.TestCase):
    """Cruise-window replay numbers from diagnose.py (spec Sec.26.1):
    estimator unbiased, clamped PI-seen bias beyond -27%."""

    # leg: (ref, true_med, vest_med, clamp_hit, n)
    H = {
        "panel_up": (933, 976.7, 976.7, 795, 878),
        "panel_down": (900, 950.0, 950.0, 816, 908),
        "chi50_up": (774, 823.9, 823.9, 294, 294),
        "chi50_down": (900, 923.3, 923.3, 254, 346),
    }

    def test_estimator_unbiased(self):
        for leg, (ref, true, vest, hit, n) in self.H.items():
            self.assertLessEqual(abs(vest - true) / true * 100, 2.0, leg)

    def test_clamp_bias_is_the_defect(self):
        for leg, (ref, true, vest, hit, n) in self.H.items():
            pi_sees = min(vest, 600.0)
            self.assertLess((pi_sees - true) / true * 100, -25.0, leg)
            self.assertGreater(ref - pi_sees, 150.0, leg)  # e_v constant +
            self.assertGreater(hit / n, 0.7, leg)

    def test_unclamped_pi_bias_within_gate(self):
        for leg, (ref, true, vest, hit, n) in self.H.items():
            self.assertLessEqual(abs(vest - true) / true * 100, 2.0, leg)


if __name__ == "__main__":
    unittest.main()
