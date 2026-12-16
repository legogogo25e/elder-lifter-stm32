"""Host check: the C gated-position layer vs the Python oracle (logic_new).

Extracts the BEGIN/END GATE BLOCK region from Core/Src/Actuator_Control.c
verbatim, compiles it on host with gcc, feeds it the exact Gate.update()
call sequence the Python Replica drives on the three round-6 logs
(run 1/2/3, TF 1233/1235/1236), and compares (gated, accepted, age, fault)
per call. Any mismatch is a bug in one of the two implementations and must
be resolved before flashing (plan Phase 2 step 2 verification).

Run:  python3 tools/check_c_gate.py
Needs: gcc on host, /tmp/score8_run{1,2,3}.log present.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import replay_gated as rg

C_SRC = os.path.join(REPO, "Core", "Src", "Actuator_Control.c")
LOGS = {"run1": "/tmp/score8_run1.log",
        "run2": "/tmp/score8_run2.log",
        "run3": "/tmp/score8_run3.log"}

MAIN = r'''
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <math.h>
int main(void){
  /* stdin lines: axis raw tick dt v_plan dir duty_prev expected */
  int ax; float raw, dt_s, v_plan, duty_prev, expected; uint32_t tick; int dir;
  while (scanf("%d %f %u %f %f %d %f %f",
               &ax, &raw, &tick, &dt_s, &v_plan, &dir,
               &duty_prev, &expected) == 8) {
    float g = gl_update(ax, raw, tick, dt_s, v_plan, dir, duty_prev, expected);
    printf("%.1f %d %d %d\n", g, (int)gl_accepted[ax], (int)gl_age[ax],
           (int)gl_gate_fault[ax]);
    fflush(stdout);
  }
  return 0;
}
'''


def extract_gate_block():
    src = open(C_SRC).read()
    begin = src.index("BEGIN GATE BLOCK")
    end = src.index("END GATE BLOCK")
    # the #defines follow the BEGIN marker comment; take from the first
    # #define through the end of gl_update().
    start = src.index("#define GL_N_FAULT", begin)
    stop = src.index("/* END GATE BLOCK */")
    block = src[start:stop]
    assert "static float gl_update(" in block, "gl_update not in block"
    assert "static float gl_d0(" in block, "gl_d0 not in block"
    return block


def build_gate_binary(workdir):
    block = extract_gate_block()
    test_c = os.path.join(workdir, "gate_test.c")
    with open(test_c, "w") as f:
        f.write("#include <stdio.h>\n#include <stdint.h>\n"
                "#include <stdlib.h>\n#include <math.h>\n")
        f.write(block)
        f.write(MAIN)
    exe = os.path.join(workdir, "gate_test")
    r = subprocess.run(["gcc", "-O1", "-std=gnu11", "-Wall", "-o", exe, test_c],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit("host compile of the C gate block failed")
    if r.stderr.strip():
        print("host compile warnings:\n%s" % r.stderr)
    return exe


def record_calls(log):
    """Run Replica(log,'new') while recording every Gate.update() call."""
    calls = []
    orig = rg.Gate.update

    def rec(self, raw, tick, dt_s, v_plan, dir_plan, duty_prev,
            expected_motion):
        calls.append((self.axis, raw, tick, dt_s, v_plan, dir_plan,
                      duty_prev, expected_motion))
        out = orig(self, raw, tick, dt_s, v_plan, dir_plan, duty_prev,
                   expected_motion)
        # state after the call, for age/fault comparison
        calls[-1] = calls[-1] + (self.age, self.fault)
        return out

    rg.Gate.update = rec
    try:
        rep = rg.Replica(log, "new").run()
    finally:
        rg.Gate.update = orig
    return rep, calls


def main():
    workdir = tempfile.mkdtemp(prefix="check_c_gate_")
    exe = build_gate_binary(workdir)
    total = 0
    mismatches = []
    for name, path in LOGS.items():
        log = rg.LogData(path)
        rep, calls = record_calls(log)
        inp = "".join(
            "%d %.1f %d %.6f %.6f %d %.6f %.6f\n" % c[:8] for c in calls)
        r = subprocess.run([exe], input=inp, capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stdout)
            print(r.stderr)
            raise SystemExit("C gate binary failed on %s" % name)
        # spec Sec.46: gate block may print GLITCH KBRESYNC evidence lines
        lines = [ln for ln in r.stdout.strip().split("\n")
                 if not ln.startswith("GLITCH")]
        assert len(lines) == len(calls), (name, len(lines), len(calls))
        for k, (line, call) in enumerate(zip(lines, calls)):
            cg, ca, cage, cf = line.split()
            c_gated = float(cg)
            c_acc = int(ca)
            c_age = int(cage)
            c_fault = int(cf)
            _g, ok, _why = rep.sample_verdicts[k // 3][call[0]]
            # expected gated: the replica's gated value, or the raw sample
            # during INIT (the replica reports gated=None there and the
            # C layer falls back to the raw sample).
            if _g is None:
                exp_gated = float(log.rows[k // 3].pos[call[0]])
            else:
                exp_gated = float(_g)
            exp_acc = 1 if ok else 0
            exp_age, exp_fault = call[8], (1 if call[9] else 0)
            total += 1
            if (c_gated != exp_gated or c_acc != exp_acc
                    or c_age != exp_age or c_fault != exp_fault):
                mismatches.append({
                    "log": name, "call": k, "axis": call[0],
                    "tick": call[2], "raw": call[1],
                    "c": (c_gated, c_acc, c_age, c_fault),
                    "python": (exp_gated, exp_acc, exp_age, exp_fault),
                })
        print("%s: %d gate calls compared" % (name, len(calls)))
    print("total %d gate calls, %d mismatches" % (total, len(mismatches)))
    if mismatches:
        print(json.dumps(mismatches[:10], indent=2))
        return 1
    print("C gate == logic_new on all three round-6 logs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
