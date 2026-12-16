#!/usr/bin/env python3
"""H loaded terminal stall fix hfloor (spec Sec.50, Refs #4).
Diagnosis: terminal cap max(15,13+0.016rem) pins stall duty
-15.2..-17.5; loaded H neg sustain threshold ~20-21; redrive
ph_boost+10 clamped away by cap. hfloor = stall-latched duty
floor, gated H/dir<0/terminal/rem>tol/stall-redrive event only.
Default 0 = current behaviour tick-equivalent; B dose 24."""
import pathlib, re, subprocess, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

def extract(pat):
    m = re.search(pat, SRC, re.S)
    assert m, pat
    return m.group(0)

class TestHLoadedStall(unittest.TestCase):
    def test_runtime_knob_default_clamp(self):
        self.assertIn("static float cc_h_floor = 24.0f", SRC)  # adopted default Sec.50 ABAB
        self.assertIn("Actuator_Get_H_Floor", HDR)
        self.assertIn("Actuator_Set_H_Floor", HDR)
        self.assertIn("cc_h_floor=b1_clamp(v,0.0f,40.0f)", SRC)
        self.assertIn('"hfloor?"', DBG); self.assertIn('"hfloor:"', DBG)
        self.assertIn("hfloor=", SRC)  # pid:1 readback line

    def test_cap_hold_cut_unchanged(self):
        for s in ("#define CC_H_NEG_LOW 13.0f", "#define CC_H_NEG_K 0.016f",
                  "#define CC_H_NEG_FLOOR 15.0f", "#define CC_H_NEG_ZONE 1400.0f",
                  "#define CC_H_NEG_COAST_T 0.05f", "#define CC_H_NEG_BIAS 5.0f",
                  "#define CC_H_POS_LOW 13.0f", "#define CC_H_POS_FLOOR 15.0f"):
            self.assertIn(s, SRC)
        self.assertIn("static float cc_h_app = 0.0f", SRC)  # happ default untouched

    def test_floor_apply_truth_table(self):
        fn = extract(r"static float cc_h_floor_apply\(float duty,float dir,float rem_along,float tol,uint8_t rescue,float floor_duty\)\{.*?\n\}")
        harness = f"""
#include <stdio.h>
#include <stdint.h>
{fn}
int main(void){{
  /* stall rescue neg terminal: taper min(hfloor,21+0.02rem) */
  printf("%.1f\\n", cc_h_floor_apply(16.7f,-1,233,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(15.2f,-1,135,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(15.0f,-1,100,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(15.0f,-1,50,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(15.0f,-1,31,30,1,24));
  /* default 0: tick-equivalent */
  printf("%.1f\\n", cc_h_floor_apply(16.7f,-1,233,30,1,0));
  /* no stall latch: normal approach untouched */
  printf("%.1f\\n", cc_h_floor_apply(16.7f,-1,233,30,0,24));
  /* pos dir untouched */
  printf("%.1f\\n", cc_h_floor_apply(16.7f,1,233,30,1,24));
  /* inside tolerance / overshoot: no floor */
  printf("%.1f\\n", cc_h_floor_apply(15.0f,-1,30,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(15.0f,-1,-40,30,1,24));
  /* duty 0 (cut/hold) never revived; duty above floor kept */
  printf("%.1f\\n", cc_h_floor_apply(0.0f,-1,233,30,1,24));
  printf("%.1f\\n", cc_h_floor_apply(30.0f,-1,233,30,1,24));
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            (p / "t.c").write_text(harness)
            subprocess.run(["cc", "-o", str(p / "t"), str(p / "t.c")], check=True)
            out = subprocess.run([str(p / "t")], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(out, ["24.0", "23.7", "23.0", "22.0", "21.6", "16.7", "16.7", "16.7",
                               "15.0", "15.0", "0.0", "30.0"])

    def test_latch_wiring(self):
        # latch set on stall + settle redrive, cleared on plan/segment change
        self.assertIn("b1_h_stall_rescue", SRC)
        self.assertGreaterEqual(SRC.count("b1_h_stall_rescue=1"), 2)
        self.assertGreaterEqual(SRC.count("b1_h_stall_rescue=0"), 2)
        # floor applied after terminal cap clamp in b1_axis_duty
        cap_at = SRC.index("cc_h_cap(dir,rem_along,&zone)")
        floor_at = SRC.index("cc_h_floor_apply(duty,dir,rem_along")
        self.assertGreater(floor_at, cap_at)

if __name__ == "__main__":
    unittest.main()
