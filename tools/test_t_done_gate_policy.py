#!/usr/bin/env python3
"""T done-gate policy test (2026-12-11, Refs #4; spec Sec.19).

RED-first: runtime variable t_done_gate (setter Actuator_Set_T_Done_Gate,
clamp 0..1, default 0 = current firmware behaviour), command tgate:.
Rule: cc_t_done_allowed(terminal_eligible) decides whether the T
stall/still path may latch b1_done. Diagnosis (spec Sec.19.1): on
panel-up, T creeping through the final-target tolerance band
(261+-20) before the terminal leg triggered the 1 s stall window
(progress <=2 counts) and latched done at Tmax 255-280, never
reaching the 375 intermediate anchor (6/10 artifact legs).
  tgate=0: allowed regardless of eligibility (current behaviour).
  tgate=1: allowed only when terminal-eligible (final leg, same
    predicate as terminal cut); otherwise the stall path must fall
    through to the existing REDRIVE branch.
"""
import pathlib, re, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
import importlib.util
spec = importlib.util.spec_from_file_location(
    "tpp", ROOT / "tools/test_phase_policy.py")
tpp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tpp)

MAIN = r'''
int main(void){
  printf("gate0=%.0f allow_nonterm0=%d allow_term0=%d\n",
    Actuator_Get_T_Done_Gate(), cc_t_done_allowed(0), cc_t_done_allowed(1));
  Actuator_Set_T_Done_Gate(1);
  printf("gate1=%.0f allow_nonterm1=%d allow_term1=%d\n",
    Actuator_Get_T_Done_Gate(), cc_t_done_allowed(0), cc_t_done_allowed(1));
  Actuator_Set_T_Done_Gate(99);
  printf("gate_hi=%.0f x=0\n", Actuator_Get_T_Done_Gate());
  Actuator_Set_T_Done_Gate(-99);
  printf("gate_lo=%.0f x=0\n", Actuator_Get_T_Done_Gate());
  printf("allow_nonterm_lo=%d allow_term_lo=%d\n",
    cc_t_done_allowed(0), cc_t_done_allowed(1));
  return 0;
}
'''

def run_harness():
    m = re.search(r"BEGIN PHASE BLOCK.*?/\* END PHASE BLOCK \*/", SRC, re.S)
    assert m, "phase block markers missing"
    block = m.group(0)
    block = block[block.index("#ifndef CC_PH_TMIN_MS"):]
    block = block[:block.index("/* END PHASE BLOCK */")]
    head = tpp.HARNESS.split("__BLOCK__")[0]
    code = head + block + MAIN
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "h.c"; exe = pathlib.Path(td) / "h"
        src.write_text(code)
        subprocess.run(["cc", "-O1", "-o", str(exe), str(src), "-lm"],
                       check=True, capture_output=True, text=True)
        out = subprocess.run([str(exe)], check=True,
                             capture_output=True, text=True).stdout
    vals = {}
    for line in out.splitlines():
        for tok in line.split():
            if "=" in tok:
                k, v = tok.split("=", 1)
                vals[k] = float(v)
    return vals

class TDoneGatePolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = run_harness()

    def test_default_off_current_behaviour(self):
        self.assertEqual(self.v["gate0"], 0)
        self.assertEqual(self.v["allow_nonterm0"], 1)
        self.assertEqual(self.v["allow_term0"], 1)

    def test_gate_on_blocks_nonterminal_done(self):
        self.assertEqual(self.v["gate1"], 1)
        self.assertEqual(self.v["allow_nonterm1"], 0)
        self.assertEqual(self.v["allow_term1"], 1)

    def test_setter_clamp(self):
        self.assertEqual(self.v["gate_hi"], 1)
        self.assertEqual(self.v["gate_lo"], 0)
        self.assertEqual(self.v["allow_nonterm_lo"], 1)
        self.assertEqual(self.v["allow_term_lo"], 1)

if __name__ == "__main__":
    unittest.main()
