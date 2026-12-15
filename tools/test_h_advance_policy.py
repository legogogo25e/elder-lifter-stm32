#!/usr/bin/env python3
"""H reference-advance policy test (2026-12-11, Refs #4; spec Sec.17).

RED-first: runtime variable h_advance_ms (setter Actuator_Set_H_Advance,
clamp 0..800, default 450 adopted 2026-12-14 spec Sec.35;
harness asserts adopted defaults then zeroes trim+hadv for
the mechanism baseline), command hadv:.
Rule: hadv is added to eff_lead[1] AFTER extend is computed (hadv does
NOT enter extend), geometry-gated to V-up AND H terminal leg >=1400
counts (full cap-zone traversal). Pinned consequences at
htrim=450/ttrim=100/hadv=450 vs hadv=0:
  panelUp: leadH +450, extend/t_phase/axisV/axisT unchanged,
    axisH -450, vH 900 -> ~933.
  panelDn/chiUp/chiDn: plan numerically identical (gate closed).
  hadv=0 with trim 0: four geometries identical to current plan.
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
static void show(const char*name,const float start[3],const float wp[][3],int n,float pct){
  PhPlan p; uint8_t ok=ph_plan_compute(start,wp,n,pct,&p);
  printf("%s ok=%d t_raw=%.0f extend=%.0f t_phase=%.0f leadV=%.0f leadH=%.0f leadT=%.0f vV=%.0f vH=%.0f vT=%.1f axisV=%.0f axisH=%.0f axisT=%.0f\n",
    name,ok,p.t_raw_ms,p.extend_ms,p.t_phase_ms,p.lead_ms[0],p.lead_ms[1],p.lead_ms[2],
    p.speed[0],p.speed[1],p.speed[2],p.axis_ms[0],p.axis_ms[1],p.axis_ms[2]);
}
int main(void){
  const float ps[3]={1878,6023,154};
  const float pu[][3]={{2042,0,224},{3391,0,369},{8022,0,369},{13958,5403,261}};
  const float pd[][3]={{8022,0,369},{3391,0,369},{2042,0,224},{1878,6023,154}};
  const float pe[3]={13958,5403,261};
  const float cs[3]={89,4594,128};
  const float cu[][3]={{88,26,128},{863,23,336},{4010,23,336}};
  const float cd[][3]={{863,23,336},{88,26,128},{89,4594,128}};
  const float ce[3]={4010,23,336};
  printf("trim0_h=%.0f trim0_t=%.0f hadv0=%.0f\n",Actuator_Get_Lead_Trim_H(),Actuator_Get_Lead_Trim_T(),Actuator_Get_H_Advance());
  Actuator_Set_Lead_Trim_H(0); Actuator_Set_Lead_Trim_T(0); Actuator_Set_H_Advance(0);
  show("panelUp0",ps,pu,4,50); show("panelDn0",pe,pd,4,50);
  show("chiUp0",cs,cu,3,50); show("chiDn0",ce,cd,3,50);
  Actuator_Set_Lead_Trim_H(450); Actuator_Set_Lead_Trim_T(100);
  show("panelUpA",ps,pu,4,50); show("panelDnA",pe,pd,4,50);
  show("chiUpA",cs,cu,3,50); show("chiDnA",ce,cd,3,50);
  Actuator_Set_H_Advance(450);
  printf("hadv1=%.0f x=0\n",Actuator_Get_H_Advance());
  show("panelUpB",ps,pu,4,50); show("panelDnB",pe,pd,4,50);
  show("chiUpB",cs,cu,3,50); show("chiDnB",ce,cd,3,50);
  Actuator_Set_H_Advance(9999);
  printf("hadv_hi=%.0f x=0\n",Actuator_Get_H_Advance());
  Actuator_Set_H_Advance(-9999);
  printf("hadv_lo=%.0f x=0\n",Actuator_Get_H_Advance());
  Actuator_Set_H_Advance(0);
  printf("trim1_h=%.0f trim1_t=%.0f\n",Actuator_Get_Lead_Trim_H(),Actuator_Get_Lead_Trim_T());
  show("panelUp1",ps,pu,4,50); show("panelDn1",pe,pd,4,50);
  show("chiUp1",cs,cu,3,50); show("chiDn1",ce,cd,3,50);
  Actuator_Set_Lead_Trim_H(9999); Actuator_Set_Lead_Trim_T(9999);
  printf("clamp_hi_h=%.0f clamp_hi_t=%.0f\n",Actuator_Get_Lead_Trim_H(),Actuator_Get_Lead_Trim_T());
  Actuator_Set_Lead_Trim_H(-9999); Actuator_Set_Lead_Trim_T(-9999);
  printf("clamp_lo_h=%.0f clamp_lo_t=%.0f\n",Actuator_Get_Lead_Trim_H(),Actuator_Get_Lead_Trim_T());
  return 0;
}
'''

def run_harness():
    m = re.search(r"BEGIN PHASE BLOCK.*?/\* END PHASE BLOCK \*/", SRC, re.S)
    assert m, "phase block markers missing"
    block = m.group(0)
    block = block[block.index("#ifndef CC_PH_TMIN_MS"):]
    block = block[:block.index("/* END PHASE BLOCK */")]
    # Reuse the phase-policy harness prologue (macros/stubs), swap main.
    head = tpp.HARNESS.split("__BLOCK__")[0]
    code = head + block + MAIN
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "h.c"; exe = pathlib.Path(td) / "h"
        src.write_text(code)
        subprocess.run(["cc", "-O1", "-o", str(exe), str(src), "-lm"],
                       check=True, capture_output=True, text=True)
        out = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    print(out.stdout)
    rows = {}
    for line in out.stdout.splitlines():
        parts = line.split()
        rows[parts[0]] = dict(kv.split("=") for kv in parts[1:])
    return rows


class HAdvancePolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_harness()

    def val(self, row, key):
        return float(self.r[row][key])

    def near(self, row, key, want, tol):
        got = self.val(row, key)
        self.assertTrue(abs(got - want) <= tol,
                        f"{row}.{key}={got} want {want}+-{tol}")

    def test_adopted_defaults_and_clamps(self):
        # Sec.35: defaults htrim=450/ttrim=100/hadv=450 (was 0).
        self.assertEqual(float(self.r["trim0_h=450"]["trim0_t"]), 100)
        self.assertEqual(float(self.r["trim0_h=450"]["hadv0"]), 450)
        self.assertIn("hadv1=450", self.r)
        self.assertIn("hadv_hi=800", self.r)
        self.assertIn("hadv_lo=0", self.r)

    def test_hadv_zero_matches_current_plan(self):
        self.near("panelUp0", "leadH", 1726, 80)
        self.near("panelUp0", "t_phase", 14421, 120)
        self.near("panelUp0", "vH", 900, 5)
        self.near("chiUp0", "leadV", -416, 1)

    def test_panel_up_hadv_advances_h_only(self):
        self.near("panelUpB", "leadH", self.val("panelUpA", "leadH") + 450, 2)
        self.near("panelUpB", "extend", self.val("panelUpA", "extend"), 2)
        self.near("panelUpB", "t_phase", self.val("panelUpA", "t_phase"), 2)
        self.near("panelUpB", "axisH", self.val("panelUpA", "axisH") - 450, 2)
        self.near("panelUpB", "axisV", self.val("panelUpA", "axisV"), 2)
        self.near("panelUpB", "axisT", self.val("panelUpA", "axisT"), 2)
        self.near("panelUpB", "vH", 910, 5)  # trimscale=1 default (Sec.42) lengthens axisH
        self.near("panelUpB", "vV", self.val("panelUpA", "vV"), 2)

    def test_other_geometries_gated_off(self):
        for row in ("panelDn", "chiUp", "chiDn"):
            for key in ("leadH", "leadT", "extend", "t_phase",
                        "axisV", "axisH", "axisT", "vV", "vH"):
                self.near(row + "B", key, self.val(row + "A", key), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
