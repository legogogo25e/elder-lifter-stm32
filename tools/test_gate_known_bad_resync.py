#!/usr/bin/env python3
"""Gate known-bad constant-value exit (spec Sec.46, Refs #4).

Genuine V coast landing inside 1671+-10 with last_good >100 away was
rejected tick-by-tick by the known-bad rule; a constant candidate never
resyncs (zero step), so age hit N_FAULT=15 and the whole machine
faulted (b01a-panel TF3038).  Exit: reason=1 rejections only, duty=0,
constant within +-2 of run start, slew-plausible
(|raw-last_good| <= allowance), for GL_KB_CONST_N=10 ticks re-anchor
last_good.  Motion / far-jump / short-burst behaviour unchanged.

Synthetic sequences drive BOTH the C gate block (extracted verbatim,
host-compiled, same method as check_c_gate.py) and the Python mirror
(replay_gated.Gate); per-tick (gated, accepted, age, fault) must match.
"""
import pathlib, subprocess, sys, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import replay_gated as rg

SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

MAIN = r'''
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <math.h>
int main(void){
  /* stdin lines: axis raw tick dt v_plan dir duty_prev expected;
     axis=-1 clears fault latch state of axis in raw field (stop:1). */
  int ax; float raw, dt_s, v_plan, duty_prev, expected; uint32_t tick; int dir;
  while (scanf("%d %f %u %f %f %d %f %f",
               &ax, &raw, &tick, &dt_s, &v_plan, &dir,
               &duty_prev, &expected) == 8) {
    if (ax < 0) {
      int i = (int)raw;
      gl_gate_fault[i]=0; gl_gate_fault_tick[i]=0; gl_age[i]=0;
      gl_cand_valid[i]=0; gl_cand_run[i]=0;
      printf("%.1f %d %d %d\n", gl_gated[i], 0, (int)gl_age[i],
             (int)gl_gate_fault[i]);
      fflush(stdout);
      continue;
    }
    float g = gl_update(ax, raw, tick, dt_s, v_plan, dir, duty_prev, expected);
    printf("%.1f %d %d %d\n", g, (int)gl_accepted[ax], (int)gl_age[ax],
           (int)gl_gate_fault[ax]);
    fflush(stdout);
  }
  return 0;
}
'''


def build_gate_binary(workdir):
    begin = SRC.index("BEGIN GATE BLOCK")
    start = SRC.index("#define GL_N_FAULT", begin)
    stop = SRC.index("/* END GATE BLOCK */")
    block = SRC[start:stop]
    c = pathlib.Path(workdir) / "gate_test.c"
    c.write_text("#include <stdio.h>\n#include <stdint.h>\n"
                 "#include <stdlib.h>\n#include <math.h>\n" + block + MAIN)
    exe = pathlib.Path(workdir) / "gate_test"
    subprocess.run(["cc", "-O1", "-std=gnu11", "-Wall", "-o", str(exe),
                    str(c), "-lm"], check=True, capture_output=True, text=True)
    return exe


class GateCase:
    """One synthetic sequence; steps are (raw, duty) or ("clear",)."""
    def __init__(self, axis, init_val, steps, v_plan=742.0, dir_plan=-1):
        self.axis = axis
        self.steps = [(init_val, 0.0)] * 5 + steps
        self.v_plan = v_plan
        self.dir_plan = dir_plan


def run_python(case):
    gate = rg.Gate(case.axis)
    out = []
    tick = 0
    for step in case.steps:
        tick += 100
        if step[0] == "clear":
            gate.fault = False
            gate.fault_tick = None
            gate.age = 0
            gate.cand = None
            gate.cand_prev = None
            gate.cand_run = 0
            if hasattr(gate, "kb_run"):
                gate.kb_run = 0
            out.append((gate.last_good, 0, gate.age, int(gate.fault)))
            continue
        raw, duty = step
        gated, accepted, _reason = gate.update(
            raw, tick, 0.1, case.v_plan, case.dir_plan, duty,
            case.v_plan * 0.1)
        if gated is None:            # INIT: C layer falls back to raw
            gated = raw
        out.append((float(gated), int(accepted), gate.age, int(gate.fault)))
    return out


def run_c(exe, case):
    lines = []
    tick = 0
    for step in case.steps:
        tick += 100
        if step[0] == "clear":
            lines.append("-1 %d %d 0.1 0 0 0 0" % (case.axis, tick))
        else:
            raw, duty = step
            lines.append("%d %.1f %d 0.1 %.1f %d %.1f %.1f" % (
                case.axis, raw, tick, case.v_plan, case.dir_plan, duty,
                case.v_plan * 0.1))
    r = subprocess.run([str(exe)], input="\n".join(lines) + "\n",
                       capture_output=True, text=True, check=True)
    out = []
    for line in r.stdout.strip().split("\n"):
        if line.startswith("GLITCH"):
            continue
        g, a, age, f = line.split()
        out.append((float(g), int(a), int(age), int(f)))
    return out


class TestKnownBadResync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.exe = build_gate_binary(cls._td.name)

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def run_case(self, case):
        py = run_python(case)
        c = run_c(self.exe, case)
        self.assertEqual(len(py), len(c), "tick count C vs Python")
        for k, (p, q) in enumerate(zip(py, c)):
            self.assertEqual(p, q, "tick %d C/Python parity" % k)
        return py

    def test_source_contract(self):
        self.assertIn("#define GL_KB_CONST_N 10", SRC)
        self.assertIn("GLITCH KBRESYNC", SRC)
        # gl_clear_fault must reset the exit run counter
        i = SRC.index("static uint8_t gl_clear_fault(void){")
        self.assertIn("gl_kb_run[i]=0", SRC[i:i + 400])

    def test_genuine_landing_1671_static(self):
        # b01a-panel shape: last_good 1802, genuine 1672 then constant
        # 1671 at duty 0 (coast cut), then drive away upward.
        steps = [(1672, 0.0)] + [(1671, 0.0)] * 15 + \
                [(1750, 20.0), (1850, 20.0), (1950, 20.0),
                 (2050, 20.0), (2184, 20.0)]
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertTrue(all(f == 0 for *_x, f in out), "no FAULT")
        gated = [g for g, _a, _age, _f in out]
        # re-anchored to 1671 within the constant run (<=10 zone ticks)
        self.assertIn(1671.0, gated[5:16])
        self.assertEqual(gated[-1], 2184.0)
        # after re-anchor, constant samples are accepted, age 0
        self.assertEqual(out[5 + 12][1:], (1, 0, 0))

    def test_garbage_far_jump_still_faults(self):
        steps = [(1671, 0.0)] * 20
        out = self.run_case(GateCase(0, 8000, steps))
        self.assertEqual(out[-1][3], 1, "far constant 1671 must FAULT")
        self.assertTrue(all(g == 8000.0 for g, _a, _age, _f in out[5:]))

    def test_short_burst_rejected_no_fault(self):
        steps = [(1671, 0.0)] * 3 + [(1800, 0.0)] * 3
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertTrue(all(f == 0 for *_x, f in out))
        self.assertEqual([g for g, _a, _age, _f in out[5:8]],
                         [1802.0] * 3, "burst held at last_good")
        self.assertEqual(out[-1][0], 1800.0)

    def test_motion_constant_still_faults(self):
        steps = [(1671, -20.0)] * 20
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertEqual(out[-1][3], 1, "duty!=0 constant must FAULT")
        self.assertTrue(all(g == 1802.0 for g, _a, _age, _f in out[5:]))

    def test_clear_fault_then_static_reanchors(self):
        steps = [(1671, -20.0)] * 16 + [("clear",)] + [(1671, 0.0)] * 15
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertEqual(out[5 + 15][3], 1, "faulted under duty first")
        self.assertTrue(all(f == 0 for *_x, f in out[5 + 17:]),
                        "no re-fault after clear at duty 0")
        self.assertEqual(out[-1][0], 1671.0)
        self.assertEqual(out[-1][1:], (1, 0, 0))

    def test_clear_fault_then_motion_refaults(self):
        steps = [(1671, -20.0)] * 16 + [("clear",)] + [(1671, -20.0)] * 16
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertEqual(out[-1][3], 1, "clear + duty!=0 must re-FAULT")

    def test_h_axis_through_1671_unaffected(self):
        steps = [(1750, -30.0), (1700, -30.0), (1671, -30.0),
                 (1650, -30.0), (1600, -30.0)]
        out = self.run_case(GateCase(1, 1802, steps, v_plan=900.0))
        self.assertTrue(all(f == 0 for *_x, f in out))
        self.assertEqual(out[-1][0], 1600.0)
        self.assertTrue(all(a == 1 for _g, a, _age, _f in out[5:]))

    def test_slew_boundary_beyond_cap_no_reanchor(self):
        # diff 729 > D0=580 (100 ms tick): never slew-plausible;
        # persistence must not manufacture plausibility via age
        steps = [(1671, 0.0)] * 20
        out = self.run_case(GateCase(0, 2400, steps))
        self.assertEqual(out[-1][3], 1)
        self.assertTrue(all(g == 2400.0 for g, _a, _age, _f in out[5:]))

    def test_within_d0_jump_reanchors(self):
        # diff 500 <= D0=580: stale-gap landing jump, duty 0, constant
        steps = [(1671, 0.0)] * 15
        out = self.run_case(GateCase(0, 2171, steps))
        self.assertTrue(all(f == 0 for *_x, f in out))
        self.assertEqual(out[-1][0], 1671.0)

    def test_coast_drift_then_settle_reanchors(self):
        steps = [(1680, 0.0), (1676, 0.0), (1672, 0.0)] + \
                [(1671, 0.0)] * 15
        out = self.run_case(GateCase(0, 1802, steps))
        self.assertTrue(all(f == 0 for *_x, f in out))
        self.assertEqual(out[-1][0], 1671.0)


if __name__ == "__main__":
    unittest.main()
