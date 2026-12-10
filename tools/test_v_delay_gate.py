#!/usr/bin/env python3
"""V start-delay gate 500 ms (2026-12-10, Refs #4).

RED on HEAD 1debb09: the frozen oracle (AGENTS.md section 3) still
says V start delay <=300 ms, and tools/panel_score.py reports
v_start_delay_ms without any gate constant or per-leg verdict.

Gate change (user-approved, re-evaluation
docs/superpowers/measurements/2026-12-10-v-delay-gate-reevaluation.md):
V start delay <=500 ms per leg. Measurand UNCHANGED: position-change
delay (despiked V first moves >=3 counts from segment start, BM
100 ms tick quantum). Calibration basis: the 300 ms gate was set on
OUTPUT delay (calibration firmware's "0"), while the same firmware's
position-change delay was 397/497 ms -- the calibration firmware
itself failed its own gate under the executed measurand. 500 ms is
the smallest round value (5 BM ticks) containing 497 ms, and keeps
discrimination against the >=584 ms tail.

Run: python3 tools/test_v_delay_gate.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import panel_score

AGENTS = os.path.join(REPO, "AGENTS.md")


def synth_log(path, first_move_tick):
    """One traveled V segment; V first moves >=3 counts at
    first_move_tick, then ramps to target and settles. JSON lines
    with uptime_ms, like a real TF log (raw-text lines carry
    up=None and crash panel_score's post-fin check)."""
    import json as _json

    def ev(text, up):
        return _json.dumps({"text": text, "uptime_ms": up})

    lines = [ev("BUILD elder-test", 0)]
    lines.append(ev("set target ver:5000, hor:1000, tilt:200", 0))

    def bm(t, v):
        return ev(f"BM,{t},{v},5000,50.0,{5000 - v}.0,"
                  f"1000,1000,0.0,0.0,200,200,0.0,0.0", t)

    # V frozen at 1000 until first_move_tick, +3 counts exactly there,
    # ramp to 5000 over the next 500 ms, then hold for settle (>=500 ms
    # within +-2 of final).
    t = 0
    while t < first_move_tick:
        lines.append(bm(t, 1000))
        t += 100
    lines.append(bm(first_move_tick, 1003))
    t = first_move_tick + 100
    while t <= first_move_tick + 500:
        frac = (t - first_move_tick) / 500.0
        lines.append(bm(t, int(1003 + (5000 - 1003) * frac)))
        t += 100
    end = first_move_tick + 500
    t = end + 100
    while t <= end + 600:
        lines.append(bm(t, 5000))
        t += 100
    lines.append(ev("FinishMotion Encoder Data: ver:5000, hor:1000, tilt:200",
                    end + 600))
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")


def score_synth(first_move_tick):
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as f:
        path = f.name
    synth_log(path, first_move_tick)
    try:
        out = subprocess.run(
            [sys.executable, os.path.join(HERE, "panel_score.py"),
             path, "gate-test", "[[5000,1000,200]]", "--json"],
            capture_output=True, text=True, check=True, timeout=120)
        return json.loads(out.stdout)
    finally:
        os.unlink(path)


class VDelayGateTest(unittest.TestCase):
    def test_gate_constant_is_500(self):
        self.assertEqual(panel_score.V_START_DELAY_GATE_MS, 500)

    def test_gate_verdict_boundaries(self):
        f = panel_score.v_start_delay_pass
        self.assertTrue(f(400))    # inside the normal cluster
        self.assertTrue(f(500))    # boundary is inclusive (<=500 ms)
        self.assertFalse(f(501))   # 1 ms over the gate fails
        self.assertFalse(f(584))   # Tier 2 tail: Chi100 up leg, 584 ms
        self.assertFalse(f(601))   # Tier 1 sole excursion, epoch 308
        self.assertIsNone(f(None))  # no measurement -> no verdict

    def test_oracle_text_is_500_with_measurand_note(self):
        with open(AGENTS, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("V 启动延迟 ≤500 ms", text)
        self.assertNotIn("V 启动延迟 ≤300 ms", text)
        # Measurand + calibration basis must travel with the number.
        self.assertIn("位置变化延迟", text)
        self.assertIn("397", text)
        self.assertIn("497", text)

    def test_scorer_verdict_at_boundary(self):
        out = score_synth(500)
        seg = [s for s in out["segments"] if s.get("v_start_delay_ms") is not None][0]
        self.assertEqual(seg["v_start_delay_ms"], 500)
        self.assertTrue(seg["v_start_delay_pass"])

    def test_scorer_verdict_over_gate(self):
        out = score_synth(600)
        seg = [s for s in out["segments"] if s.get("v_start_delay_ms") is not None][0]
        self.assertEqual(seg["v_start_delay_ms"], 600)
        self.assertFalse(seg["v_start_delay_pass"])


if __name__ == "__main__":
    unittest.main()
