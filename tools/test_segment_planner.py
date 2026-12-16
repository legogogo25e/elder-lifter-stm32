#!/usr/bin/env python3
"""Segment planner anchor sync/hold test (spec Sec.43, Refs #4).
segplan: 0=current polyline (default), 1=segment, 2=segment+H/T early.
Dk=max(|dV|/vVplan,|dH|/Hcap,|dT|/80), vVplan=dv/t_raw; zero-delta
axis holds anchor; final segment axis duration D_last+extend-lead_i."""
import pathlib, re, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SRC=(ROOT/"Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR=(ROOT/"Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG=(ROOT/"Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
HARNESS=r'''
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
static void show(const char*name,const float start[3],const float wp[][3],int n,float pct,int mode){
  PhPlan p; ph_plan_compute(start,wp,n,pct,&p);
  PhSegPlan s; uint8_t ok=ph_seg_compute(start,wp,n,pct,&p,mode,&s);
  printf("%s ok=%d total=%.0f t_raw=%.0f extend=%.0f",name,ok,s.total_ms,p.t_raw_ms,p.extend_ms);
  for(int k=0;k<n;k++) printf(" D%d=%.0f vV%d=%.0f vH%d=%.0f vT%d=%.1f",k,s.seg_ms[k],k,s.speed_seg[k][0],k,s.speed_seg[k][1],k,s.speed_seg[k][2]);
  /* reference at segment ends + hold mid-segment (panel seg3 H/T) */
  float tau=0; for(int k=0;k<n;k++){ tau+=s.seg_ms[k];
    printf(" end%d=%.0f/%.0f/%.0f",k,
      ph_seg_ref_pos(start,wp,n,0,tau,&s,0,0,0),
      ph_seg_ref_pos(start,wp,n,1,tau,&s,0,0,0),
      ph_seg_ref_pos(start,wp,n,2,tau,&s,0,0,0)); }
  printf("\n");
}
int main(void){
  const float ps[3]={1878,6023,154};
  const float pu[][3]={{2042,0,224},{3391,0,375},{8022,0,375},{13958,5403,261}};
  const float pd[][3]={{8022,0,375},{3391,0,375},{2042,0,224},{1878,6086,154}};
  const float pe[3]={13958,5403,261};
  show("panelUp",ps,pu,4,50,1); show("panelDn",pe,pd,4,50,1); show("panelUp2",ps,pu,4,50,2);
  const float cs[3]={89,4594,128};
  const float cu[][3]={{88,26,128},{863,23,336},{4010,23,336}};
  show("chiUp",cs,cu,3,50,1);
  const float ss[3]={94,6023,185};
  const float su[][3]={{94,2527,185},{3139,2526,305},{7882,2524,305}};
  show("siuUp",ss,su,3,50,1);
  const float ms[3]={90,6023,109};
  const float mu[][3]={{90,1822,109},{4758,1821,300},{6314,1820,300}};
  show("moonUp",ms,mu,3,50,1);
  const float rs[3]={4010,23,336};
  const float ru[][3]={{863,23,336},{88,26,128},{89,4594,128}};
  show("revchiUp",rs,ru,3,50,1);
  const float xs[3]={500,1000,200};
  const float xu[][3]={{1500,2000,260},{3000,500,180}};
  show("smallUp",xs,xu,2,50,1);
  return 0;
}
'''
def run_harness():
    m=re.search(r"BEGIN PHASE BLOCK.*?/\* END PHASE BLOCK \*/",SRC,re.S)
    assert m,"phase block markers missing"
    block=m.group(0); block=block[block.index("#ifndef CC_PH_TMIN_MS"):]
    block=block[:block.index("/* END PHASE BLOCK */")]
    code=HARNESS.replace("__BLOCK__",block)
    with tempfile.TemporaryDirectory() as td:
        src=pathlib.Path(td)/"h.c"; exe=pathlib.Path(td)/"h"
        src.write_text(code)
        subprocess.run(["cc","-O1","-o",str(exe),str(src),"-lm"],check=True,capture_output=True,text=True)
        out=subprocess.run([str(exe)],check=True,capture_output=True,text=True)
    print(out.stdout)
    rows={}
    for line in out.stdout.splitlines():
        parts=line.split(); rows[parts[0]]=dict(kv.split("=") for kv in parts[1:])
    return rows
class SegmentPlannerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.r=run_harness()
    def near(self,row,key,want,tol):
        got=float(self.r[row][key]); self.assertTrue(abs(got-want)<=tol,f"{row}.{key}={got} want {want}+-{tol}")
    def test_panel_segments(self):
        # D: H6023/900=6692, T145/80=1812, V4631/952=4867, final V5936/952+extend
        self.near("panelUp","D0",6692,30); self.near("panelUp","D1",1812,30)
        self.near("panelUp","D2",4867,60)
        self.near("panelUp","vV0",25,3); self.near("panelUp","vH0",900,5)
        self.near("panelUp","vT1",80,2); self.near("panelUp","vH2",0,0.1)
        self.near("panelUp","vT2",0,0.1); self.near("panelUp","vV2",952,15)
        # anchor refs at segment ends (intermediate exact)
        self.assertEqual(self.r["panelUp"]["end0"],"2042/0/224")
        self.assertEqual(self.r["panelUp"]["end1"],"3391/0/369")
        self.assertEqual(self.r["panelUp"]["end2"],"8022/0/369")
    def test_all_traj_totals(self):
        # totals incl final extend; ratios vs t_raw in spec 43.1 (+extend on final)
        for row in ("chiUp","siuUp","moonUp","revchiUp","smallUp","panelDn"):
            self.assertEqual(self.r[row]["ok"],"1",row)
        self.near("chiUp","D0",5076,40); self.near("chiUp","vV0",0,1)
        self.near("siuUp","D0",3884,40); self.near("moonUp","D0",4668,40)
        self.near("revchiUp","D2",5076,40)
        self.near("smallUp","total",2778,120)
        # T speed never above 80
        for row in self.r:
            for k in range(4):
                key=f"vT{k}"
                if key in self.r[row]: self.assertLessEqual(float(self.r[row][key]),80.1,row+key)
    def test_step2_early(self):
        # mode2 intermediate H/T faster (early+hold), V segment speeds unchanged
        self.assertGreater(float(self.r["panelUp2"]["vH0"]),float(self.r["panelUp"]["vH0"]))
        self.near("panelUp2","vV0",25,3); self.near("panelUp2","D0",6692,30)
    def test_runtime_source(self):
        self.assertIn("cc_seg_plan",SRC); self.assertIn("Actuator_Get_Seg_Plan",HDR)
        self.assertIn("Actuator_Set_Seg_Plan",HDR)
        self.assertRegex(SRC,r"cc_seg_plan\s*=\s*1\.0f")  # default adopted 2026-12-16 (spec Sec.44)
        self.assertIn('"segplan?"',DBG); self.assertIn('"segplan:"',DBG)
        self.assertIn("segplan=",SRC)
        # hold/stall/terminal guards present
        self.assertIn("ph_seg_hold",SRC); self.assertIn("ph_seg_speed",SRC)
if __name__=="__main__": unittest.main(verbosity=2)
