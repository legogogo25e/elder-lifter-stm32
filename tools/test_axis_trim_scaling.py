#!/usr/bin/env python3
"""axis_trim dose scaling test (spec Sec.42, Refs #4).
trimscale: 0=fixed dose tick-equivalent, 1=f (adopted default), 2=f^2;
f=clamp(3921/dv,0.30,1)*clamp(50/pct,0.5,1); post-extend delta
effH+=(f-1)*(htrim+gated*(-68)), effT+=(f-1)*(ttrim+gated*484).
V trim -416 unscaled. Run: python3 -m unittest tools.test_axis_trim_scaling -v
"""
import pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SRC=(ROOT/"Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR=(ROOT/"Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG=(ROOT/"Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
def fscale(mode,dv,pct):
    if mode==0: return 1.0
    f=max(0.30,min(1.0,3921.0/dv))*max(0.5,min(1.0,50.0/pct))
    return f*f if mode==2 else f
def delta(mode,dv,pct,gated,htrim=450.0,ttrim=100.0):
    f=fscale(mode,dv,pct)
    return (f-1)*(htrim+( -68 if gated else 0)), (f-1)*(ttrim+(484 if gated else 0))
class TestModel(unittest.TestCase):
    def test_identical_geometries(self):
        for dv,g in [(3921,True),(3921,False),(2500,False)]:
            self.assertEqual(delta(1,dv,50,g),(0.0,0.0))
            self.assertEqual(delta(0,12080,50,False),(0.0,0.0))
    def test_doses(self):
        dh,dt=delta(1,12080,50,False); self.assertAlmostEqual(-dh,304,places=0); self.assertAlmostEqual(-dt,68,places=0)
        dh,dt=delta(1,6224,50,True); self.assertAlmostEqual(-dh,141,places=0); self.assertAlmostEqual(-dt,216,places=0)
        dh,dt=delta(1,7788,50,True); self.assertAlmostEqual(-dh,190,places=0); self.assertAlmostEqual(-dt,290,places=0)
        dh,dt=delta(1,6224,50,False); self.assertAlmostEqual(-dh,167,places=0)
    def test_continuity_and_pct(self):
        self.assertLess(abs(delta(1,5999,50,True)[0]-delta(1,6001,50,True)[0]),1.0)
        dh,dt=delta(1,3921,100,True); self.assertAlmostEqual(-dh,191,places=0); self.assertAlmostEqual(-dt,292,places=0)
        self.assertEqual(delta(1,3921,30,True),(0.0,0.0))
        dh2,_=delta(2,12080,50,False); self.assertAlmostEqual(-dh2,403,places=0)
        # floor f>=0.30*pct factor
        self.assertGreaterEqual(fscale(1,99999,50),0.30)
class TestSource(unittest.TestCase):
    def test_runtime(self):
        self.assertIn("cc_trim_scale",SRC); self.assertIn("Actuator_Get_Trim_Scale",HDR)
        self.assertIn("Actuator_Set_Trim_Scale",HDR)
        self.assertRegex(SRC,r"cc_trim_scale\s*=\s*1\.0f")
    def test_action_point_post_extend(self):
        seg=SRC.split("extend_ms=extend;")[0]; tail=seg[-3000:]
        self.assertIn("cc_trim_scale",tail); self.assertIn("3921",tail)
        # V eff untouched by scaling: no eff[0] assignment in trimscale block
        blk=tail.split("cc_trim_scale")[-1]
        self.assertNotIn("eff[0]=",blk.split("hdelay")[0])
    def test_debug_pid(self):
        self.assertIn('"trimscale?"',DBG); self.assertIn('"trimscale:"',DBG)
        self.assertIn("trimscale=",SRC)
if __name__=="__main__": unittest.main()
