#!/usr/bin/env python3
"""H approach-speed terminal cap lift happ (spec Sec.45/47, Refs #4).
happ: 0=current cap low13/k0.016/floor15/zone1400,
1=low20/k0.028/floor18/zone1000, 2=low24/k0.040/floor22/zone800,
3=mid-dose low15/k0.027/floor16/zone1050 (Sec.47, between 0 and 1
at every rem, lift fraction 0.58/0.45/0.35/0.17 at rem500/200/100/30).
Geometry-bound (rem_along only); hold gain/deadband and cut unchanged."""
import pathlib, re, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SRC=(ROOT/"Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR=(ROOT/"Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG=(ROOT/"Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

def extract(pat):
    m=re.search(pat,SRC,re.S)
    assert m, pat
    return m.group(0)

class TestHApproach(unittest.TestCase):
    def test_runtime_knob_default_clamp(self):
        self.assertIn("static float cc_h_app = 0.0f",SRC)
        self.assertIn("Actuator_Get_H_App",HDR); self.assertIn("Actuator_Set_H_App",HDR)
        self.assertIn("cc_h_app=b1_clamp(v,0.0f,5.0f)",SRC)
        self.assertIn('"happ?"',DBG); self.assertIn('"happ:"',DBG)
        self.assertIn("happ=",SRC)  # pid:1 readback line
    def test_hold_and_cut_unchanged(self):
        # Sec.43 anti-jitter hold: gain 0.15 clamp 30 deadband H 30
        self.assertIn("err_h*0.15f,-30.0f,30.0f",SRC)
        self.assertIn("float dead=(i==0)?30.0f:((i==1)?30.0f:10.0f)",SRC)
        # cut coast/bias defaults unchanged
        for s in ("#define CC_H_POS_COAST_T 0.12f","#define CC_H_POS_BIAS 12.0f",
                  "#define CC_H_NEG_COAST_T 0.05f","#define CC_H_NEG_BIAS 5.0f"):
            self.assertIn(s,SRC)
    def test_cap_curves(self):
        defines="\n".join(re.findall(r"#define CC_H_(?:POS|NEG)_(?:LOW|K|ZONE|FLOOR) [\d.]+f",SRC))
        var=extract(r"static float cc_h_app = [\d.]+f;")
        fn=extract(r"static float cc_h_cap\(float dir,float rem_along,float \*zone\)\{.*?\n\}")
        harness=f"""
#include <stdio.h>
#include <stdint.h>
#include <math.h>
static float b1_clamp(float v,float lo,float hi){{return v<lo?lo:(v>hi?hi:v);}}
static float b1_speed_pct=50.0f;
{defines}
{var}
{fn}
int main(void){{
  float rems[4]={{500,200,100,30}};
  for(int mode=0;mode<6;mode++){{ cc_h_app=mode;
    for(int s=0;s<2;s++){{ float dir=s?1.0f:-1.0f; float zone=0;
      printf("mode%d dir%+.0f",mode,dir);
      for(int j=0;j<4;j++) printf(" %.1f",cc_h_cap(dir,rems[j],&zone));
      printf(" zone=%.0f\\n",zone); }} }}
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            c=pathlib.Path(td)/"h.c"; c.write_text(harness)
            subprocess.run(["cc","-o",str(pathlib.Path(td)/"h"),str(c),"-lm"],check=True)
            out=subprocess.run([str(pathlib.Path(td)/"h")],capture_output=True,text=True,check=True).stdout
        expect={
         "mode0 dir+1":"21.0 16.2 15.0 15.0 zone=1400",
         "mode0 dir-1":"21.0 16.2 15.0 15.0 zone=1400",
         "mode1 dir+1":"34.0 25.6 22.8 20.8 zone=1000",
         "mode1 dir-1":"34.0 25.6 22.8 20.8 zone=1000",
         "mode2 dir+1":"44.0 32.0 28.0 25.2 zone=800",
         "mode2 dir-1":"44.0 32.0 28.0 25.2 zone=800",
         "mode3 dir+1":"28.5 20.4 17.7 16.0 zone=1050",
         "mode3 dir-1":"28.5 20.4 17.7 16.0 zone=1050",
         "mode4 dir+1":"24.5 18.2 16.1 16.0 zone=1200",
         "mode4 dir-1":"24.5 18.2 16.1 16.0 zone=1200",
         "mode5 dir+1":"24.5 18.2 16.1 16.0 zone=1200",
         "mode5 dir-1":"24.5 18.2 16.1 16.0 zone=1200",
        }
        for line in out.strip().splitlines():
            key,val=line.rsplit(" ",5)[0],line
            k=" ".join(line.split()[:2]); v=" ".join(line.split()[2:])
            self.assertEqual(v,expect[k],line)
    def test_happ4_age_aware_cut(self):
        # Sec.56: happ4 thresh=v_capped320*(age_est+coast_true)+bias,
        # age_est=0.035+0.11*(frozen_run-1) cap0.30; happ0-3 unchanged
        defines="\n".join(re.findall(r"#define CC_H_(?:POS|NEG)_(?:LOW|K|ZONE|FLOOR|COAST_T|BIAS) [\d.]+f",SRC))
        var=extract(r"static float cc_h_app = [\d.]+f;")
        fn=extract(r"static float cc_h_cut_thresh\(float dir,float v_along,uint8_t frozen_run\)\{.*?\n\}")
        harness=f"""
#include <stdio.h>
#include <stdint.h>
#include <math.h>
static float b1_clamp(float v,float lo,float hi){{return v<lo?lo:(v>hi?hi:v);}}
{defines}
{var}
{fn}
int main(void){{
  cc_h_app=0; printf("%.2f %.2f\\n",cc_h_cut_thresh(1,250,3),cc_h_cut_thresh(-1,90,3));
  cc_h_app=3; printf("%.2f %.2f\\n",cc_h_cut_thresh(1,250,3),cc_h_cut_thresh(-1,90,3));
  cc_h_app=4; printf("%.2f %.2f %.2f %.2f %.2f\\n",cc_h_cut_thresh(1,250,1),
    cc_h_cut_thresh(1,250,3),cc_h_cut_thresh(-1,90,3),
    cc_h_cut_thresh(1,500,1),cc_h_cut_thresh(1,250,9));
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            c=pathlib.Path(td)/"h.c"; c.write_text(harness)
            subprocess.run(["cc","-o",str(pathlib.Path(td)/"h"),str(c),"-lm"],check=True)
            out=subprocess.run([str(pathlib.Path(td)/"h")],capture_output=True,text=True,check=True).stdout
        self.assertEqual(out.strip().splitlines(),
            ["42.00 9.50","42.00 9.50","56.25 111.25 37.65 70.60 122.50"])
    def test_happ5_credibility_gate_age_cap(self):
        # Sec.57: happ5 thresh=min(v,260)*age_eff+min(v,320)*coast+bias,
        # age_eff=min(0.22,0.035+0.11*(run-1)); happ4 unchanged
        defines="\n".join(re.findall(r"#define CC_H_(?:POS|NEG)_(?:LOW|K|ZONE|FLOOR|COAST_T|BIAS) [\d.]+f",SRC))
        var=extract(r"static float cc_h_app = [\d.]+f;")
        fn=extract(r"static float cc_h_cut_thresh\(float dir,float v_along,uint8_t frozen_run\)\{.*?\n\}")
        harness=f"""
#include <stdio.h>
#include <stdint.h>
#include <math.h>
static float b1_clamp(float v,float lo,float hi){{return v<lo?lo:(v>hi?hi:v);}}
{defines}
{var}
{fn}
int main(void){{
  cc_h_app=4; printf("%.2f %.2f\\n",cc_h_cut_thresh(1,373,3),cc_h_cut_thresh(1,250,3));
  cc_h_app=5; printf("%.2f %.2f %.2f %.2f %.2f %.2f\\n",
    cc_h_cut_thresh(1,373,3),cc_h_cut_thresh(1,373,9),
    cc_h_cut_thresh(1,250,3),cc_h_cut_thresh(-1,90,3),
    cc_h_cut_thresh(-1,527,2),cc_h_cut_thresh(1,250,1));
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            c=pathlib.Path(td)/"h.c"; c.write_text(harness)
            subprocess.run(["cc","-o",str(pathlib.Path(td)/"h"),str(c),"-lm"],check=True)
            out=subprocess.run([str(pathlib.Path(td)/"h")],capture_output=True,text=True,check=True).stdout
        self.assertEqual(out.strip().splitlines(),
            ["141.00 111.25","116.60 116.60 102.50 34.50 82.30 56.25"])
if __name__=="__main__":
    unittest.main()
