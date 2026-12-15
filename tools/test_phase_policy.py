#!/usr/bin/env python3
"""Batch 2b phase-planning pure-function policy test (spec step 2).

Extracts the PHASE BLOCK from Actuator_Control.c verbatim, compiles
it on host with the same cap macros / cruise tables, and checks the
numeric plan against the RED report (2026-12-09-batch2b-red.md):
panel/Chi 50% Tphase extension for lead, vV, degenerate D4 cases,
anchor tau, polyline reference. Also checks the seg: path tokens
remain (step 2 must not connect the Task layer yet is NOT asserted
here; later steps connect it -- this test only pins the pure
function numbers and the frozen terminal parameters).
"""
import pathlib, re, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
#include <math.h>
static float b1_clamp(float v,float lo,float hi){return v<lo?lo:(v>hi?hi:v);}
static float b1_v_cruise(float pct,int up){ if(pct<=30) return up?780:1100; if(pct>=100) return up?2700:2900; return up?1400:1600; }
static float b1_h_cruise(float pct){ if(pct<=30) return 550; if(pct>=100) return 1700; return 900; }
#define CC_T_MAX_POS_SPEED 80.0f
#define CC_T_POS_LOW 30.0f
#define CC_T_POS_K 0.25f
#define CC_T_POS_ZONE 90.0f
#define CC_T_POS_FLOOR 26.0f
#define CC_V_DOWN_LOW 14.0f
#define CC_V_DOWN_K 0.02f
#define CC_V_UP_LOW 24.0f
#define CC_V_UP_K 0.03f
#define CC_V_DOWN_COAST_T 0.12f
#define CC_V_DOWN_BIAS 35.0f
#define CC_V_UP_COAST_T 0.05f
#define CC_V_UP_BIAS 30.0f
#define CC_V_DOWN_ZONE 1800.0f
#define CC_V_UP_ZONE 900.0f
#define CC_H_POS_LOW 13.0f
#define CC_H_POS_K 0.016f
#define CC_H_POS_ZONE 1400.0f
#define CC_H_POS_FLOOR 15.0f
#define CC_H_POS_COAST_T 0.12f
#define CC_H_POS_BIAS 12.0f
#define CC_H_NEG_LOW 13.0f
#define CC_H_NEG_K 0.016f
#define CC_H_NEG_ZONE 1400.0f
#define CC_H_NEG_FLOOR 15.0f
#define CC_H_NEG_COAST_T 0.05f
#define CC_H_NEG_BIAS 5.0f
#define CC_T_NEG_LOW 30.0f
#define CC_T_NEG_K 0.25f
#define CC_T_NEG_ZONE 90.0f
#define CC_T_NEG_FLOOR 26.0f
__BLOCK__
static void show(const char*name,const float start[3],const float wp[][3],int n,float pct){
  PhPlan p; uint8_t ok=ph_plan_compute(start,wp,n,pct,&p);
  printf("%s ok=%d degen=%d t_raw=%.0f extend=%.0f t_phase=%.0f leadV=%.0f leadH=%.0f leadT=%.0f vV=%.0f vH=%.0f vT=%.1f axisV=%.0f axisH=%.0f axisT=%.0f\n",
    name,ok,p.degenerate,p.t_raw_ms,p.extend_ms,p.t_phase_ms,p.lead_ms[0],p.lead_ms[1],p.lead_ms[2],
    p.speed[0],p.speed[1],p.speed[2],p.axis_ms[0],p.axis_ms[1],p.axis_ms[2]);
  if(name[0]=='p'&&name[5]=='U'&&pct==50){
    printf("panelUp tauHwp2=%.0f tauVwp2=%.0f refH_at_tau=%.0f\n",
      ph_anchor_tau_ms(start,wp,n,1,0,&p), ph_anchor_tau_ms(start,wp,n,0,0,&p),
      ph_ref_pos(start,wp,n,1,p.path[1]*6023.0f/11426.0f,0,0));
  }
}
int main(void){
  const float ps[3]={1878,6023,154};
  const float pu[][3]={{2042,0,224},{3391,0,369},{8022,0,369},{13958,5403,261}};
  const float pd[][3]={{8022,0,369},{3391,0,369},{2042,0,224},{1878,6023,154}};
  const float pe[3]={13958,5403,261};
  show("panelUp50",ps,pu,4,50); show("panelDn50",pe,pd,4,50);
  const float cs[3]={89,4594,128};
  const float cu[][3]={{88,26,128},{863,23,336},{4010,23,336}};
  const float cd[][3]={{863,23,336},{88,26,128},{89,4594,128}};
  const float ce[3]={4010,23,336};
  show("chiUp50",cs,cu,3,50); show("chiDn50",ce,cd,3,50);
  const float ss[3]={500,1000,200};
  const float su[][3]={{1500,2000,260},{3000,500,180}};
  const float sd[][3]={{500,1000,200}};
  const float se[3]={3000,500,180};
  show("smallUp50",ss,su,2,50); show("smallDn50",se,sd,1,50);
  show("panelUp30",ps,pu,4,30); show("panelUp100",ps,pu,4,100);
  show("chiUp30",cs,cu,3,30); show("chiUp100",cs,cu,3,100);
  return 0;
}
'''

def run_harness():
    m = re.search(r"BEGIN PHASE BLOCK.*?/\* END PHASE BLOCK \*/", SRC, re.S)
    assert m, "phase block markers missing"
    # strip the leading comment lines of the block header is unnecessary;
    # the block starts at BEGIN marker inside a comment, so cut from the
    # first #ifndef after it.
    block = m.group(0)
    block = block[block.index("#ifndef CC_PH_TMIN_MS"):]
    block = block[:block.index("/* END PHASE BLOCK */")]
    code = HARNESS.replace("__BLOCK__", block)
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

class PhasePolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_harness()

    def near(self, row, key, want, tol):
        got = float(self.r[row][key])
        self.assertTrue(abs(got - want) <= tol, f"{row}.{key}={got} want {want}+-{tol}")

    def test_panel_up_lead_extension(self):
        # Generic lead formula (tools/replay_lead.py): panel H
        # terminal leg 5403 -> full cap zone. leadH 2626 = 2126
        # -400 hgtrim (Sec.34) +450 htrim +450 hadv adopted
        # defaults (Sec.35); t_phase extends by htrim only
        # (hadv post-extend), vH 933 = hadv-advanced H ref.
        self.near("panelUp50", "t_raw", 12696, 30)
        self.near("panelUp50", "leadH", 2322, 80)  # trimscale=1 (Sec.42): htrim 450->146
        self.near("panelUp50", "t_phase", 14871, 120)
        self.near("panelUp50", "vV", 812, 12)
        self.near("panelUp50", "vH", 910, 5)  # trimscale=1 axisH lengthened
        self.assertEqual(self.r["panelUp50"]["degen"], "0")

    def test_panel_down_and_chi(self):
        self.near("panelDn50", "leadH", 3240, 80)  # 3094+146 scaled htrim (Sec.42, hadv gated off down)
        self.near("chiUp50", "t_raw", 5079, 30)
        # Chi up H terminal leg 0: no cap delay, H is delayed
        # (negative lead), phase not extended. Axis-offset trim
        # (2026-12-10, supersedes the v3 start/stop comp):
        # no-comp solve ~-1216, minus trim 68 -> ~-1284, plus
        # adopted htrim default 450 (Sec.35) -> ~-834, plus adopted
        # hdelay default -300 (Sec.38) -> ~-1134.
        self.near("chiUp50", "leadH", -1134, 100)
        self.near("chiUp50", "t_phase", 5079, 60)
        # Axis-offset trim lengthens the V reference by 416 ms:
        # vV 772 -> ~714 (constant-speed slowdown, spec section 4.2).
        self.near("chiUp50", "vV", 714, 25)
        self.near("chiDn50", "leadH", 3605, 80)  # 3455+450 htrim-300 hdelay (Sec.38); terminal leg 4568

    def test_degenerate_d4(self):
        self.assertEqual(self.r["smallDn50"]["degen"], "1")  # Traw 1.56 s
        self.assertEqual(self.r["smallUp50"]["degen"], "0")
        self.assertEqual(self.r["panelUp30"]["degen"], "0")
        self.assertEqual(self.r["panelUp100"]["degen"], "0")

    def test_anchor_tau_and_ref(self):
        # H reaches 0 at tau ~6.69 s (RED section 3, raw window).
        self.near("panelUp", "tauHwp2", 6615, 60)  # hadv + trimscale=1 (Sec.42) H ref

    def test_frozen_params_retained(self):
        for token in ("CC_V_DOWN_LOW 14.0f", "CC_H_POS_LOW 13.0f",
                      "CC_T_POS_LOW 30.0f", "CC_V_BLIND_VMAX 700.0f",
                      "GL_N_FAULT 15"):
            self.assertTrue(token in SRC, token)

if __name__ == "__main__":
    unittest.main(verbosity=2)
