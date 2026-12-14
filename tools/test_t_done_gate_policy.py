#!/usr/bin/env python3
"""T done-gate policy test (2026-12-11, Refs #4; spec Sec.19).

RED-first: runtime variable t_done_gate (setter Actuator_Set_T_Done_Gate,
clamp 0..1, default 1 adopted 2026-12-14 spec Sec.35),
command tgate:.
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

Revision (2026-12-11 22:44 HKT, user-approved, spec Sec.21): the
first tgate version fell through to REDRIVE on non-terminal stall,
burning budget=2 and escalating boost to ~69 duty at T=286, then
wedging T at the 381 hard limit (landing err +119, kill). Revised
policy cc_t_stall_action(terminal_eligible, within_tol):
  DONE=0 latch done; HOLD=1 non-terminal hold (keep driving, no
  budget, no boost, no retry-exhausted); REDRIVE=2 existing path.
  tgate=0: within_tol->DONE else REDRIVE (current, any eligibility).
  tgate=1 terminal: same as tgate=0 (terminal recovery preserved).
  tgate=1 non-terminal: always HOLD.
Boost application cc_t_boost_allowed(terminal_eligible):
  tgate=0 or terminal -> 1; tgate=1 non-terminal -> 0.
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
  /* Revision policy: DONE=0 HOLD=1 REDRIVE=2 */
  Actuator_Set_T_Done_Gate(0);
  printf("act0_nt_in=%d act0_nt_out=%d act0_t_in=%d act0_t_out=%d boost0_nt=%d boost0_t=%d\n",
    cc_t_stall_action(0,1), cc_t_stall_action(0,0),
    cc_t_stall_action(1,1), cc_t_stall_action(1,0),
    cc_t_boost_allowed(0), cc_t_boost_allowed(1));
  Actuator_Set_T_Done_Gate(1);
  printf("act1_nt_in=%d act1_nt_out=%d act1_t_in=%d act1_t_out=%d boost1_nt=%d boost1_t=%d\n",
    cc_t_stall_action(0,1), cc_t_stall_action(0,0),
    cc_t_stall_action(1,1), cc_t_stall_action(1,0),
    cc_t_boost_allowed(0), cc_t_boost_allowed(1));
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

    def test_adopted_default_on(self):
        # Sec.35: power-on default tgate=1 (was 0): non-terminal
        # done blocked, terminal allowed, before any setter call.
        self.assertEqual(self.v["gate0"], 1)
        self.assertEqual(self.v["allow_nonterm0"], 0)
        self.assertEqual(self.v["allow_term0"], 1)

    def test_gate_on_blocks_nonterminal_done(self):
        self.assertEqual(self.v["gate1"], 1)
        self.assertEqual(self.v["allow_nonterm1"], 0)
        self.assertEqual(self.v["allow_term1"], 1)

    def test_revision_tgate0_current_behaviour(self):
        # DONE=0, REDRIVE=2 regardless of eligibility; boost allowed.
        self.assertEqual(self.v["act0_nt_in"], 0)
        self.assertEqual(self.v["act0_nt_out"], 2)
        self.assertEqual(self.v["act0_t_in"], 0)
        self.assertEqual(self.v["act0_t_out"], 2)
        self.assertEqual(self.v["boost0_nt"], 1)
        self.assertEqual(self.v["boost0_t"], 1)

    def test_revision_tgate1_nonterminal_hold(self):
        # HOLD=1 both within and outside tolerance: no done latch,
        # no budget burn, no boost escalation, no retry-exhausted.
        self.assertEqual(self.v["act1_nt_in"], 1)
        self.assertEqual(self.v["act1_nt_out"], 1)
        self.assertEqual(self.v["boost1_nt"], 0)

    def test_revision_tgate1_terminal_unchanged(self):
        self.assertEqual(self.v["act1_t_in"], 0)
        self.assertEqual(self.v["act1_t_out"], 2)
        self.assertEqual(self.v["boost1_t"], 1)

    def test_setter_clamp(self):
        self.assertEqual(self.v["gate_hi"], 1)
        self.assertEqual(self.v["gate_lo"], 0)
        self.assertEqual(self.v["allow_nonterm_lo"], 1)
        self.assertEqual(self.v["allow_term_lo"], 1)

if __name__ == "__main__":
    unittest.main()
