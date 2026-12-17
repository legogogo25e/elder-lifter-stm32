#!/usr/bin/env python3
"""V delay decouple vdec (spec Sec.59, Refs #4).
Candidate = happ5 + vdec: segment-transition V start boost (a4 floor
22/34, seg speed>=100, leg elapsed<=600ms, leg disp<3, gate fresh) +
creep duty floor 12 when behind ref (seg speed<100, err_along>0).
Adopted default vdec=1 (Sec.60); runtime vdec:0 tick-equivalent legacy.
Geometry/speed/event gated only, no trajectory name/ID."""
import pathlib, re, subprocess, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
HDR = (ROOT / "Core/Inc/Actuator_Control.h").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

def extract(pat):
    m = re.search(pat, SRC, re.S)
    assert m, pat
    return m.group(0)

class TestVDelayDecouple(unittest.TestCase):
    def test_runtime_knob_default_clamp(self):
        self.assertIn("static float cc_v_dec = 1.0f", SRC)
        self.assertIn("Actuator_Get_V_Dec", HDR)
        self.assertIn("Actuator_Set_V_Dec", HDR)
        self.assertIn("cc_v_dec=b1_clamp(v,0.0f,1.0f)", SRC)
        self.assertIn('"vdec?"', DBG)
        self.assertIn('"vdec:"', DBG)
        self.assertIn("vdec=", SRC)  # pid:1 readback line

    def test_happ5_unchanged(self):
        self.assertIn("cc_h_app=b1_clamp(v,0.0f,5.0f)", SRC)
        self.assertIn("float v_age=(v_along>260.0f)?260.0f:v_along;", SRC)
        self.assertIn("if(age>0.22f) age=0.22f;", SRC)

    def test_no_trajectory_name_gate(self):
        # vdec helpers must not reference trajectory identity
        for pat in (r"static uint8_t cc_vdec_boost_active\(.*?\n\}",
                    r"static float cc_vdec_creep_floor\(.*?\n\}"):
            body = extract(pat).lower()
            for name in ("panel", "chi", "small", "siu", "moon"):
                self.assertNotIn(name, body)

    def test_boost_and_creep_numeric(self):
        var = extract(r"static float cc_v_dec = [\d.]+f;")
        boost = extract(r"static uint8_t cc_vdec_boost_active\(.*?\n\}")
        creep = extract(r"static float cc_vdec_creep_floor\(.*?\n\}")
        harness = f"""
#include <stdio.h>
#include <stdint.h>
{var}
{boost}
{creep}
int main(void){{
  /* boost: seg_speed, leg_elapsed_ms, leg_disp, gate_age */
  float cases[8][4] = {{
    {{298,0,0,0}},    /* chi seg1 start: on */
    {{298,600,2.9f,2}}, /* window edge: on */
    {{298,601,0,0}},  /* window expired: off */
    {{298,100,3.0f,0}}, /* already moved: off */
    {{24.5f,100,0,0}},  /* creep seg: off (creep floor path) */
    {{100,100,0,0}},  /* speed edge: on */
    {{99.9f,100,0,0}},  /* below speed edge: off */
    {{298,100,0,3}},  /* stale gate: off */
  }};
  for (int vdec = 0; vdec <= 1; vdec++) {{
    cc_v_dec = vdec;
    printf("vdec%d boost", vdec);
    for (int j = 0; j < 8; j++)
      printf(" %d", cc_vdec_boost_active(cases[j][0], (uint32_t)cases[j][1],
                                         cases[j][2], (int)cases[j][3]));
    printf("\\n");
    /* creep floor: duty, seg_speed, err_along */
    printf("vdec%d creep %.1f %.1f %.1f %.1f %.1f\\n", vdec,
      cc_vdec_creep_floor(7.3f, 24.5f, 44.0f),   /* behind ref: floor 12 */
      cc_vdec_creep_floor(7.3f, 24.5f, 0.0f),    /* at ref: unchanged */
      cc_vdec_creep_floor(7.3f, 24.5f, -60.0f),  /* ahead: unchanged */
      cc_vdec_creep_floor(13.6f, 24.5f, 44.0f),  /* above floor: unchanged */
      cc_vdec_creep_floor(7.3f, 298.0f, 44.0f)); /* non-creep: unchanged */
  }}
  return 0;
}}
"""
        with tempfile.TemporaryDirectory() as td:
            c = pathlib.Path(td) / "h.c"; c.write_text(harness)
            subprocess.run(["cc", "-o", str(pathlib.Path(td) / "h"), str(c)],
                           check=True)
            out = subprocess.run([str(pathlib.Path(td) / "h")],
                                 capture_output=True, text=True, check=True).stdout
        lines = out.strip().splitlines()
        # vdec=0: tick-equivalent, boost never, creep never
        self.assertEqual(lines[0], "vdec0 boost 0 0 0 0 0 0 0 0")
        self.assertEqual(lines[1], "vdec0 creep 7.3 7.3 7.3 13.6 7.3")
        # vdec=1: gated boost + creep floor
        self.assertEqual(lines[2], "vdec1 boost 1 1 0 0 0 1 0 0")
        self.assertEqual(lines[3], "vdec1 creep 12.0 7.3 7.3 13.6 7.3")

if __name__ == "__main__":
    unittest.main()
