#!/usr/bin/env python3
"""Runtime lead-trim policy test (2026-12-11, Refs #4; spec Sec.16).

RED-first: extracts the PHASE BLOCK from Actuator_Control.c and checks
the runtime lead-trim variables lead_trim_h_ms / lead_trim_t_ms
(setters Actuator_Set_Lead_Trim_H/T, clamps H -200..800, T -200..400,
default 450/100 adopted 2026-12-14 spec Sec.35; harness
asserts adopted defaults then zeroes trim+hadv for the
mechanism baseline below).

Rule under test: after the iterative lead solve and the existing
geometry-gated trim, eff_lead[1] += lead_trim_h_ms and
eff_lead[2] += lead_trim_t_ms (pure additive shift, off[] NOT
recomputed), extend recomputed with the unchanged D3 rule.
Consequences pinned here:
  trim=0: four geometries identical to current plan numbers.
  htrim=450/ttrim=100:
    chiUp50 (extend=0): leadH/leadT +450/+100, t_phase unchanged,
      axisH -450, axisV unchanged.
    panelUp50 (extend=leadH): leadH +450, extend/t_phase +450,
      axisH unchanged, axisV +450 (V cruise slower), axisT +350
      (phase +450, leadT +100).
  setter clamps: H 9999->800, -9999->-200; T 9999->400, -9999->-200.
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
  printf("trim0_h=%.0f trim0_t=%.0f\n",Actuator_Get_Lead_Trim_H(),Actuator_Get_Lead_Trim_T());
  Actuator_Set_Lead_Trim_H(0); Actuator_Set_Lead_Trim_T(0); Actuator_Set_H_Advance(0);
  show("panelUp0",ps,pu,4,50); show("panelDn0",pe,pd,4,50);
  show("chiUp0",cs,cu,3,50); show("chiDn0",ce,cd,3,50);
  Actuator_Set_Lead_Trim_H(450); Actuator_Set_Lead_Trim_T(100);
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


class LeadTrimPolicyTest(unittest.TestCase):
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
        # Sec.35: power-on defaults htrim=450/ttrim=100 (was 0/0);
        # harness zeroes them after this print for mechanism rows.
        self.assertIn("trim0_h=450", self.r)
        self.assertEqual(float(self.r["trim0_h=450"]["trim0_t"]), 100)
        self.assertEqual(float(self.r["trim1_h=450"]["trim1_t"]), 100)
        self.assertEqual(float(self.r["clamp_hi_h=800"]["clamp_hi_t"]), 400)
        self.assertEqual(float(self.r["clamp_lo_h=-200"]["clamp_lo_t"]), -200)

    def test_trim_zero_matches_current_plan(self):
        self.near("panelUp0", "leadH", 1726, 80)
        self.near("panelUp0", "t_phase", 14421, 120)
        self.near("chiUp0", "leadV", -416, 1)
        self.near("chiUp0", "leadH", -1584, 100)  # -1284-300 hdelay default (Sec.38)
        self.near("chiDn0", "leadH", 3155, 80)  # 3455-300 hdelay default (Sec.38)

    def test_chi_up_trim_pure_h_t_shift(self):
        self.near("chiUp1", "leadH", self.val("chiUp0", "leadH") + 450, 2)
        self.near("chiUp1", "leadT", self.val("chiUp0", "leadT") + 100, 2)
        self.near("chiUp1", "t_phase", self.val("chiUp0", "t_phase"), 2)
        self.near("chiUp1", "axisH", self.val("chiUp0", "axisH") - 450, 2)
        self.near("chiUp1", "axisV", self.val("chiUp0", "axisV"), 2)
        self.near("chiUp1", "axisT", self.val("chiUp0", "axisT") - 100, 2)

    def test_panel_up_trim_extends_phase(self):
        # trimscale=1 adopted (Sec.42): panel f=0.325, eff htrim
        # 450->146 post-extend; extend still computed pre-scale.
        self.near("panelUp1", "leadH", self.val("panelUp0", "leadH") + 146, 2)
        self.near("panelUp1", "extend", self.val("panelUp0", "extend") + 450, 2)
        self.near("panelUp1", "t_phase", self.val("panelUp0", "t_phase") + 450, 2)
        self.near("panelUp1", "axisH", self.val("panelUp0", "axisH") + 304, 2)
        self.near("panelUp1", "axisV", self.val("panelUp0", "axisV") + 450, 2)
        self.near("panelUp1", "axisT", self.val("panelUp0", "axisT") + 418, 2)  # ttrim 100->32 scaled
        self.assertLess(self.val("panelUp1", "vV"), self.val("panelUp0", "vV"))

    def test_down_geometries_relative_shift(self):
        # trimscale=1 (Sec.42): panel f=0.325 scaled, Chi f=1 full dose
        for row, dh, dt in (("panelDn", 146, 32), ("chiDn", 450, 100)):
            self.near(row + "1", "leadH", self.val(row + "0", "leadH") + dh, 2)
            self.near(row + "1", "leadT", self.val(row + "0", "leadT") + dt, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
