#!/usr/bin/env python3
"""Static policy test for the I5 blind-zone cut (spec 2026-12-08).

RED replay tools/replay_i5_blind.py (commit 849f80d): old logic
cannot cut inside the I5 burst (age<=2 gate), landing -126;
candidate fires age=3 only on I5, never on I1-I4 cruise bursts.
After the fix: V-only age>2 blind predictive cut with zone gate,
clamped velocity and settle freeze; H/T paths, N_FAULT/NO_SYNC
and terminal WARN degraded retained.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")


class I5BlindPolicyTest(unittest.TestCase):
    def test_blind_cut_v_only_age_zone_clamp(self):
        self.assertTrue("GLITCH BLIND CUT V" in SRC)
        self.assertTrue(
            "i==0 && !b1_cut[i] && ph_terminal_eligible(i,dir,rem_along) && gl_age[i]>2 && rem_along<=CC_V_BLIND_ZONE" in SRC,
            "blind cut must be V-only, age>2, zone-gated, final-leg in phase (Batch 2b; blind params unchanged)",
        )
        self.assertTrue("CC_V_BLIND_VMAX*cc_v_scale()" in SRC,
                        "blind velocity must be clamped by tier")
        self.assertTrue("cc_v_last_good_tick" in SRC,
                        "blind elapsed must use last accepted tick")

    def test_settle_freeze_v_only(self):
        self.assertTrue("if(i==0 && gl_age[i]>2) return 0;" in SRC,
                        "V settle must freeze while age>2")

    def test_normal_cut_freshness_retained(self):
        # Sec.36: threshold factored into cut_thresh (formula is the
        # default; gated fixed-rem T cut may replace it). The age<=2
        # freshness gate on the normal cut must remain.
        self.assertTrue("float cut_thresh=v_along*coast_t+bias;" in SRC,
                        "normal cut formula threshold must remain")
        self.assertTrue("(seg_hold ? (fabsf(rem)<=x->target_tolerance) : (rem_along<=cut_thresh)) && gl_age[i]<=2" in SRC,
                        "normal cut age<=2 gate must remain")

    def test_ht_and_fault_paths_retained(self):
        self.assertTrue("CC_H_POS_LOW" in SRC, "H landing params removed")
        self.assertTrue("CC_T_MAX_POS_SPEED" in SRC, "T sync-chase removed")
        self.assertTrue("TERMINAL WARN" in SRC)
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"NO_SYNC"', SRC))
        self.assertTrue(re.search(r'gl_enter_fault\([^;]*"N_FAULT"', SRC))
        self.assertFalse(re.search(r'gl_enter_fault\([^;]*"(?:overshoot|retry-exhausted)"', SRC))


if __name__ == "__main__":
    unittest.main(verbosity=2)
