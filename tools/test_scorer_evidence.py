#!/usr/bin/env python3
"""Scorer three-state evidence gates (spec Sec.52, Refs #4).

FAIL = proven violation (retained under truncation), INCONCLUSIVE =
missing evidence, PASS = every gate evidenced, VACUOUS explicit.
Regression set frozen in Sec.52.3. A false PASS or a downgraded known
FAIL stops the line.
"""
import json, os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel_score as ps
TOOLS = os.path.dirname(os.path.abspath(__file__))

def profile(x, a=0.08):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    if x < a: return x * x / (2 * a * (1 - a))
    if x > 1 - a: return 1 - (1 - x) ** 2 / (2 * a * (1 - a))
    return (x - a / 2) / (1 - a)

def ramp(start, eff, t_move=8000):
    def fn(t):
        s = profile(t / t_move)
        return tuple(int(round(start[i] + (eff[i] - start[i]) * s))
                     for i in range(3))
    return fn

class Capture:
    def __init__(self):
        self.lines = []; self.up = 0
    def emit(self, text):
        self.up += 10
        self.lines.append(json.dumps({"text": text,
                                      "uptime_ms": self.up, "type": "rx"}))
    def bm(self, tick, pos, tgt, out=(0, 0, 0)):
        self.emit("BM,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d" % (
            tick, pos[0], tgt[0], out[0], tgt[0] - pos[0],
            pos[1], tgt[1], out[1], tgt[1] - pos[1],
            pos[2], tgt[2], out[2], tgt[2] - pos[2]))
    def leg(self, wps, phase, pos_fn, t_end=11000, fin_t=8200,
            fin_pos=None, tick0=0):
        if phase: self.emit(phase)
        self.emit("set target ver:%d, hor:%d, tilt:%d" % tuple(wps[-1]))
        fin_done = False
        for t in range(0, t_end + 1, 100):
            if fin_t is not None and not fin_done and t > fin_t:
                f = fin_pos or pos_fn(fin_t)
                self.emit("FinishMotion Encoder Data: ver:%d, hor:%d, "
                          "tilt:%d" % tuple(f))
                fin_done = True
            out = (50, 40, 30) if (fin_t is None or t <= fin_t) else (0, 0, 0)
            self.bm(tick0 + t, pos_fn(t), wps[-1], out)
        if fin_t is not None and not fin_done:
            f = fin_pos or pos_fn(fin_t)
            self.emit("FinishMotion Encoder Data: ver:%d, hor:%d, "
                      "tilt:%d" % tuple(f))
    def score(self, wps):
        with tempfile.NamedTemporaryFile("w", suffix=".log",
                                         delete=False) as fh:
            fh.write("\n".join(self.lines) + "\n"); path = fh.name
        out = subprocess.run([sys.executable,
                              os.path.join(TOOLS, "panel_score.py"), path,
                              "synthetic", json.dumps(wps), "--json"],
                             capture_output=True, text=True)
        return json.loads(out.stdout)

WPS = [[0, 0, 200], [8000, 4000, 300]]
PHASE = ("PHASE plan n=1 t_raw=8000 extend=0 t_phase=8000 leadV=0 "
         "leadH=0 leadT=0 vV=1000 vH=500 vT=12.5 speed=50 "
         "segplan=1 seg_total=8000")

def up_leg(cap):
    return [s for s in cap["segments"] if not s["home"]][-1]

class TestScorerEvidence(unittest.TestCase):
    def test_complete_pass(self):
        c = Capture(); c.leg(WPS, PHASE, ramp(WPS[0], WPS[-1]))
        d = c.score(WPS); leg = up_leg(d)
        self.assertEqual(d["scorer_version"],
                         "panel-score-2026-12-16-evidence-v1")
        self.assertEqual(leg["verdict"], "PASS", leg["gate_evidence"])
        self.assertEqual(d["run_verdict"], "PASS")
        self.assertEqual(leg["gate_evidence"]["anch_dev_h"], "VACUOUS")
        self.assertTrue(leg["oracle_rev"]["pass"])  # dual output kept

    def test_known_fail_landing(self):
        c = Capture()
        c.leg(WPS, PHASE, ramp(WPS[0], [8200, 4000, 300]))
        leg = up_leg(c.score(WPS))
        self.assertEqual(leg["verdict"], "FAIL")
        self.assertEqual(leg["gate_evidence"]["landing"], "FAIL")

    def test_truncation_only_inconclusive(self):
        c = Capture()
        c.leg(WPS, PHASE, ramp(WPS[0], WPS[-1]), t_end=4000, fin_t=None)
        d = c.score(WPS); leg = up_leg(d)
        self.assertEqual(leg["verdict"], "INCONCLUSIVE")
        self.assertEqual(leg["gate_evidence"]["reverse"], "INCONCLUSIVE")
        self.assertEqual(d["run_verdict"], "INCONCLUSIVE")

    def test_hard_violation_then_truncation_stays_fail(self):
        base = ramp(WPS[0], WPS[-1], t_move=6000)
        def fn(t):
            return base(max(0, t - 2000))  # V delay 2000 ms proven
        c = Capture(); c.leg(WPS, PHASE, fn, t_end=5000, fin_t=None)
        leg = up_leg(c.score(WPS))
        self.assertEqual(leg["gate_evidence"]["delay"], "FAIL")
        self.assertEqual(leg["gate_evidence"]["reverse"], "INCONCLUSIVE")
        self.assertEqual(leg["verdict"], "FAIL")  # not downgraded

    def test_missing_third_axis_settle(self):
        base = ramp(WPS[0], WPS[-1])
        def fn(t):
            v, h, tt = base(t)
            if t > 8000: tt = 300 + (t - 8000) // 100  # T creeps, no settle
            return v, h, tt
        c = Capture(); c.leg(WPS, PHASE, fn, fin_pos=(8000, 4000, 300))
        leg = up_leg(c.score(WPS))
        self.assertEqual(leg["gate_evidence"]["landing"], "INCONCLUSIVE")
        self.assertEqual(leg["gate_evidence"]["spread_final"],
                         "INCONCLUSIVE")  # missing settle != vacuous
        self.assertEqual(leg["verdict"], "INCONCLUSIVE")

    def test_true_single_axis_vacuous_pass(self):
        wps = [[0, 2000, 200], [8000, 2000, 200]]
        c = Capture(); c.leg(wps, PHASE, ramp(wps[0], wps[-1]))
        leg = up_leg(c.score(wps))
        self.assertEqual(leg["gate_evidence"]["spread_final"], "VACUOUS")
        self.assertEqual(leg["verdict"], "PASS", leg["gate_evidence"])

    def test_cv_sample_boundary_19_20(self):
        self.assertEqual(ps.smoothness_gate_state(19, 0.05, 0.15, True),
                         "INCONCLUSIVE")
        self.assertEqual(ps.smoothness_gate_state(20, 0.05, 0.15, True),
                         "PASS")
        self.assertEqual(ps.smoothness_gate_state(20, 0.20, 0.15, True),
                         "FAIL")
        self.assertEqual(ps.smoothness_gate_state(0, None, 0.15, False),
                         "VACUOUS")

    def test_cross_window_pause(self):
        wps = [[0, 0, 200], [4000, 2000, 250], [8000, 4000, 300]]
        def fn(t):
            if t <= 3500: v = 4000 * profile(t / 3500)
            elif t <= 4500: v = 4000              # pause spans bound 4000
            elif t <= 8500: v = 4000 + 4000 * profile((t - 4500) / 4000)
            else: v = 8000
            s = profile(t / 8000)
            return int(round(v)), int(round(4000 * s)), int(round(200 + 100 * s))
        c = Capture(); c.leg(wps, PHASE, fn, fin_t=8700)
        leg = up_leg(c.score(wps))
        self.assertEqual(leg["gate_evidence"]["pause"], "FAIL")
        self.assertEqual(leg["verdict"], "FAIL")

    def test_hold_segment_missing_samples(self):
        wps = [[0, 6000, 200], [0, 0, 200], [3000, 0, 200]]
        phase = ("PHASE plan n=2 t_raw=3000 extend=0 t_phase=3000 leadV=0 "
                 "leadH=0 leadT=0 vV=1000 vH=900 vT=0.0 speed=50 "
                 "segplan=1 seg_total=9667")
        def fn(t):  # H moving in seg1, truncated before hold window
            return 0, int(round(6000 - 6000 * profile(t / 6600))), 200
        c = Capture(); c.leg(wps, phase, fn, t_end=3000, fin_t=None)
        leg = up_leg(c.score(wps))
        self.assertEqual(leg["gate_evidence"]["hold_h"], "INCONCLUSIVE")
        self.assertEqual(leg["verdict"], "INCONCLUSIVE")

    def test_home_stuck_up_never_starts(self):
        c = Capture()
        c.emit("repeat run start")
        c.emit("set target ver:%d, hor:%d, tilt:%d" % tuple(WPS[0]))
        fn = ramp([4000, 2000, 250], WPS[0])
        for t in range(0, 3001, 100):
            c.bm(t, fn(t), WPS[0], (50, 40, 30))
        d = c.score(WPS)
        self.assertEqual(d["home_result"], "INCONCLUSIVE")
        self.assertEqual(d["run_verdict"], "INCONCLUSIVE")

    def test_home_result_independent_pass(self):
        c = Capture()
        c.emit("repeat run start")
        c.emit("set target ver:%d, hor:%d, tilt:%d" % tuple(WPS[0]))
        for t in range(0, 2001, 100):
            if t == 1100:
                c.emit("FinishMotion Encoder Data: ver:0, hor:0, tilt:200")
            c.bm(t, tuple(WPS[0]), WPS[0])
        c.leg(WPS, PHASE, ramp(WPS[0], WPS[-1]), tick0=10000)
        d = c.score(WPS)
        self.assertEqual(d["home_result"], "PASS")
        self.assertEqual(d["run_verdict"], "PASS")

if __name__ == "__main__":
    unittest.main()
