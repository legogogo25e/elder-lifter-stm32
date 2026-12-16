#!/usr/bin/env python3
"""Oracle revision (spec Sec.44, user-approved 2026-12-16, Refs #4).

New calibre: spread_final (final-segment traveled axes) <=500 ms,
anchor gates anch_dev_h<=90/t<=60, hold_h<=30/t<=25 (planned segment
windows), delay from V first-moving segment <=500 ms, pause exempt
in planned V crawl/hold segments (seg speed <100 counts/s).
Old fields retained (dual calibre). Known-fail must FAIL, known-pass
must PASS (AGENTS Sec.3 oracle-change self-test).
"""
import json, os, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel_score as ps

TOOLS = os.path.dirname(os.path.abspath(__file__))


def make_capture(path, wps, phase, pos_fn, t_end=12000, fin=None):
    """Synthetic repeat capture: home seg skipped via repeat marker,
    one up leg to wps[-1]. pos_fn(t_ms)->(v,h,t)."""
    lines = []
    up = [0]

    def emit(text):
        up[0] += 10
        lines.append(json.dumps({"text": text, "uptime_ms": up[0],
                                 "type": "rx"}))

    emit("repeat run start")
    emit("set target ver:%d, hor:%d, tilt:%d" % tuple(wps[0]))
    for t in range(0, 1000, 100):
        v, h, tt = pos_fn(0)
        emit("BM,%d,%d,%d,0,0,%d,%d,0,0,%d,%d,0,0"
             % (t, v, wps[0][0], h, wps[0][1], tt, wps[0][2]))
    emit(phase)
    emit("set target ver:%d, hor:%d, tilt:%d" % tuple(wps[-1]))
    for t in range(1000, 1000 + t_end + 1, 100):
        v, h, tt = pos_fn(t - 1000)
        emit("BM,%d,%d,%d,0,0,%d,%d,0,0,%d,%d,0,0"
             % (t, v, wps[-1][0], h, wps[-1][1], tt, wps[-1][2]))
    f = fin or pos_fn(t_end)
    emit("FinishMotion Encoder Data: ver:%d, hor:%d, tilt:%d" % tuple(f))
    emit("repeat finish")
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")


def score(path, wps):
    out = subprocess.run(
        [sys.executable, os.path.join(TOOLS, "panel_score.py"), path,
         "synthetic", json.dumps(wps), "--json"],
        capture_output=True, text=True)
    d = json.loads(out.stdout)
    legs = [s for s in d["segments"] if not s["home"]]
    return d, legs[-1]


PHASE_CHI = ("PHASE plan n=2 t_raw=3000 extend=0 t_phase=3000 leadV=0 "
             "leadH=0 leadT=0 vV=1000 vH=900 vT=0.0 speed=50 "
             "segplan=1 seg_total=9667")
WPS_CHI = [[0, 6000, 200], [0, 0, 200], [3000, 0, 200]]


def chi_pos(h_final_seg1=0):
    def fn(t):
        if t <= 6600:
            h = 6000 - (6000 - h_final_seg1) * t / 6600
            v = 0
        elif t <= 9600:
            h = h_final_seg1 - h_final_seg1 * (t - 6600) / 3000
            v = 3000 * (t - 6600) / 3000
        else:
            h, v = 0, 3000
        return int(round(v)), int(round(h)), 200
    return fn


class TestOracleRevision(unittest.TestCase):
    def test_gate_constants(self):
        self.assertEqual(ps.SPREAD_FINAL_GATE_MS, 500)
        self.assertEqual(ps.ANCH_DEV_H_GATE, 90)
        self.assertEqual(ps.ANCH_DEV_T_GATE, 60)
        self.assertEqual(ps.HOLD_H_GATE, 30)
        self.assertEqual(ps.HOLD_T_GATE, 25)
        self.assertEqual(ps.V_DELAY_REV_GATE_MS, 500)
        self.assertEqual(ps.PAUSE_CRAWL_SPEED_MAX, 100)

    def test_seg_plan_bounds(self):
        plan = ps.seg_plan(WPS_CHI, [3000, 0, 200], 3000, 50)
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan["anchors"]), 2)
        self.assertAlmostEqual(plan["seg_ms"][0], 6666.7, delta=1)
        self.assertAlmostEqual(plan["seg_ms"][1], 3000, delta=1)
        self.assertLess(plan["v_seg_speed"][0], 100)
        self.assertGreater(plan["v_seg_speed"][1], 100)

    def test_known_pass_rev_known_fail_old(self):
        # V holds first segment (anchor semantics): old delay ~6.7 s
        # FAILs the frozen gate, revised delay (first moving segment)
        # PASSes; anchor/hold/spread_final all pass.
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cap.jsonl")
            make_capture(p, WPS_CHI, PHASE_CHI, chi_pos(0))
            d, leg = score(p, WPS_CHI)
        rev = leg["oracle_rev"]
        self.assertGreater(leg["v_start_delay_ms"], 500)
        self.assertFalse(leg["v_start_delay_pass"])
        self.assertLessEqual(rev["v_delay_first_move_seg_ms"], 500)
        self.assertLessEqual(rev["anch_dev_h"], 90)
        self.assertLessEqual(rev["hold_h"], 30)
        self.assertIsNone(rev["spread_final_ms"])  # single traveled
        self.assertTrue(rev["spread_final_vacuous"])
        self.assertTrue(rev["pass"], rev)
        self.assertFalse(leg["oracle_old"]["pass"])

    def test_known_fail_anchor_hold(self):
        # H stops 500 counts short of the intermediate anchor and
        # only reaches it during the hold segment: anch/hold FAIL.
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cap.jsonl")
            make_capture(p, WPS_CHI, PHASE_CHI, chi_pos(500))
            d, leg = score(p, WPS_CHI)
        rev = leg["oracle_rev"]
        self.assertGreater(rev["anch_dev_h"], 90)
        self.assertFalse(rev["gates"]["anch_dev_h"])
        self.assertFalse(rev["pass"])

    def test_known_fail_spread_final(self):
        # Final segment V+H both traveled, H settles ~3 s after V:
        # spread_final FAILs the unchanged 500 ms gate (panel/Small
        # known defect shape, spec Sec.44.2).
        wps = [[0, 0, 200], [3000, 3000, 200]]
        phase = ("PHASE plan n=1 t_raw=3000 extend=0 t_phase=3000 "
                 "leadV=0 leadH=0 leadT=0 vV=1000 vH=900 vT=0.0 "
                 "speed=50 segplan=1 seg_total=3333")

        def fn(t):
            v = min(3000, t)
            h = min(3000, t // 2)
            return v, h, 200

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cap.jsonl")
            make_capture(p, wps, phase, fn, t_end=9000)
            d, leg = score(p, wps)
        rev = leg["oracle_rev"]
        self.assertIsNotNone(rev["spread_final_ms"])
        self.assertGreater(rev["spread_final_ms"], 500)
        self.assertFalse(rev["gates"]["spread_final"])
        self.assertFalse(rev["pass"])

    def test_pause_crawl_exempt(self):
        # V crawl segment (planned speed 15 counts/s): V moves a
        # little then stalls most of the segment. Old pause counts,
        # revised pause exempts it.
        wps = [[0, 6000, 200], [100, 0, 200], [3100, 0, 200]]

        def fn(t):
            if t <= 100:
                v, h = t // 2, 6000 - 6000 * t // 6600
            elif t <= 6600:
                v, h = 50, 6000 - 6000 * t // 6600
            elif t <= 9600:
                v, h = 50 + 3050 * (t - 6600) // 3000, 0
            else:
                v, h = 3100, 0
            return int(v), int(h), 200

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cap.jsonl")
            make_capture(p, wps, PHASE_CHI, fn)
            d, leg = score(p, wps)
        rev = leg["oracle_rev"]
        self.assertGreaterEqual(
            leg["v_seg_smoothness"]["pause_count"], 1)
        self.assertEqual(rev["pause_count_rev"], 0)
        self.assertTrue(rev["gates"]["pause"])

    def test_old_fields_retained(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cap.jsonl")
            make_capture(p, WPS_CHI, PHASE_CHI, chi_pos(0))
            d, leg = score(p, WPS_CHI)
        for k in ("v_start_delay_ms", "settle_spread_traveled_ms",
                  "settle_spread_all_ms",
                  "settle_spread_traveled_first_dwell_ms", "settles",
                  "settles_first_dwell"):
            self.assertIn(k, leg)
        self.assertIn("pause_count", leg["v_seg_smoothness"])
        self.assertIn("pause_intervals_ms", leg["v_seg_smoothness"])


if __name__ == "__main__":
    unittest.main()
