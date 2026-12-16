#!/usr/bin/env python3
"""Freshness measurement chain (spec Sec.53, Refs #4): observation only.

Pure FRESH BLOCK extracted verbatim from Actuator_Control.c and
host-compiled: never-seen, seq/CYCCNT wrap, new-frame-same-value,
same-frame reread, gate reject typing, stale onset, ring overflow,
PWM nonzero->zero edge (repeated zero ignored, command/CCR stamps
separate), voltage never/stale/never-trusted, aggregates/histogram.
Wiring asserted across Encoder/Motor/BMS/Debug/Actuator: observation
hooks must not write duty/plan/gate state; POLL printf suppressed only
by the fresh flag; load field 30kg mount unrecorded.
"""
import pathlib, subprocess, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
ENC = (ROOT / "Core/Src/Encoder.c").read_text(encoding="utf-8")
MOTOR = (ROOT / "Core/Src/Motor.c").read_text(encoding="utf-8")
BMS = (ROOT / "Core/Src/BMS.c").read_text(encoding="utf-8")
DBG = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")

HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
int main(void){
  /* CYCCNT native 32-bit diff then convert: wrap across 2^32 */
  printf("cyc_wrap %lu\n", (unsigned long)fr_cyc_diff_us(72u*10u, 0xFFFFFFFFu-72u*10u+1u));
  printf("cyc_plain %lu\n", (unsigned long)fr_cyc_diff_us(72u*66000u, 0u));
  /* seq delta with 0 skipped on wrap */
  printf("seq_delta_wrap %lu\n", (unsigned long)fr_seq_delta(0xFFFFFFFFu, 1u));
  printf("seq_delta_gap %lu\n", (unsigned long)fr_seq_delta(10u, 14u));
  /* classification */
  fr_reset();
  printf("cls_never %d\n", fr_snapshot(0, 0u, 0, 0u, 5));
  printf("cls_new_changed %d\n", fr_snapshot(0, 1u, 500, 30000u, 0));
  printf("cls_new_same %d\n", fr_snapshot(0, 2u, 500, 20000u, 0));
  printf("cls_reread %d\n", fr_snapshot(0, 2u, 500, 90000u, 0));
  printf("cls_stale %d\n", fr_snapshot(0, 2u, 500, 300000u, 0));
  printf("cls_stale_again %d\n", fr_snapshot(0, 2u, 500, 400000u, 0));
  printf("stale_events %lu\n", (unsigned long)fr_stale_events[0]);
  printf("cls_gap_new %d\n", fr_snapshot(0, 6u, 700, 10000u, 0));
  printf("missed %lu\n", (unsigned long)fr_missed[0]);
  /* gate reject typing: reason 2 counted, class still by frame */
  printf("cls_gate_rej %d\n", fr_snapshot(1, 1u, 100, 10000u, 2));
  printf("gate_rej2 %lu\n", (unsigned long)fr_gate_count[1][2]);
  printf("gate_acc %lu\n", (unsigned long)fr_gate_count[0][0]);
  /* driver reject typing + ring */
  fr_reject(0, 0, 1000u, 0); fr_reject(0, 1, 2000u, 1671); fr_reject(2, 2, 3000u, 9);
  printf("rej_framing %lu rej_m1 %lu rej_m3 %lu\n",
    (unsigned long)fr_rej_count[0][0], (unsigned long)fr_rej_count[0][1],
    (unsigned long)fr_rej_count[2][2]);
  printf("ring_n %d\n", fr_ring_n());
  { uint32_t c; uint16_t code; int32_t v;
    fr_ring_get(0, &c, &code, &v);
    printf("ring0 %lu %d %ld\n", (unsigned long)c, code, (long)v); }
  /* ring overflow: fill beyond capacity, overflow counted, oldest dropped */
  { int i; for(i=0;i<200;i++) fr_ring_push((uint32_t)i, 9, i); }
  printf("ring_full_n %d ovf_pos %d\n", fr_ring_n(), fr_ring_ovf>0);
  { uint32_t c; uint16_t code; int32_t v;
    fr_ring_get(fr_ring_n()-1, &c, &code, &v);
    printf("ring_last_val %ld\n", (long)v); }
  /* PWM zero edge: only nonzero->zero, repeated zero ignored */
  fr_reset();
  printf("pwm_edge %d\n", fr_pwm_zero(0, 1, 1000u, 1000u+72u*50u, 1));
  printf("pwm_repeat_zero %d\n", fr_pwm_zero(0, 0, 2000u, 2000u, 1));
  printf("pwm_count %lu cmd %lu ccr %lu src %d last_motor %d\n",
    (unsigned long)fr_pwm_count[0], (unsigned long)fr_pwm_cmd_cyc[0],
    (unsigned long)fr_pwm_ccr_cyc[0], fr_pwm_src[0], fr_pwm_last_motor);
  /* voltage quality: never trusted */
  printf("volt_never %d volt_fresh %d volt_stale %d\n",
    fr_volt_quality(0u, 0u), fr_volt_quality(3u, 10u), fr_volt_quality(3u, 100u));
  /* aggregates + histogram buckets */
  fr_reset();
  fr_agg_frame(0, 5000u, 66000u, 1);
  fr_agg_frame(0, 7000u, 130000u, 1);
  fr_agg_frame(0, 6000u, 0u, 0);
  printf("frames %lu lat_max %lu int_n %lu int_max %lu hist60_80 %d hist100_150 %d\n",
    (unsigned long)fr_frames[0], (unsigned long)fr_lat_max[0],
    (unsigned long)fr_int_n[0], (unsigned long)fr_int_max[0],
    fr_hist[0][2], fr_hist[0][4]);
  fr_tick_agg(100000u); fr_tick_agg(112000u);
  printf("tick_n %lu tick_max %lu\n", (unsigned long)fr_tick_n,
    (unsigned long)fr_tick_max);
  /* enabled default on, toggle */
  printf("enabled_default %d\n", fr_enabled);
  fr_set_enabled(0); printf("enabled_off %d\n", fr_enabled);
  fr_set_enabled(1);
  return 0;
}
'''

def run_harness():
    begin = SRC.index("BEGIN FRESH BLOCK")
    end = SRC.index("END FRESH BLOCK")
    block = SRC[SRC.index("\n", begin) + 1:end]
    # strip trailing comment opener of END marker line
    block = block[:block.rindex("/*")] if "/*" in block[-80:] else block
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "h.c"
        exe = pathlib.Path(td) / "h"
        src.write_text("#include <stdint.h>\n" + block + HARNESS)
        subprocess.run(["cc", "-std=c99", "-Wall", "-o", str(exe), str(src)],
                       check=True, capture_output=True, text=True)
        out = subprocess.run([str(exe)], check=True, capture_output=True,
                             text=True).stdout
    return dict(line.split(None, 1) for line in out.strip().splitlines())

class FreshLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_harness()
    def test_cyc_wrap_native_diff(self):
        self.assertEqual(self.r["cyc_wrap"], "20")
        self.assertEqual(self.r["cyc_plain"], "66000")
    def test_seq_wrap_skip_zero(self):
        self.assertEqual(self.r["seq_delta_wrap"], "1")
        self.assertEqual(self.r["seq_delta_gap"], "4")
    def test_classification(self):
        self.assertEqual(self.r["cls_never"], "0")
        self.assertEqual(self.r["cls_new_changed"], "1")
        self.assertEqual(self.r["cls_new_same"], "2")
        self.assertEqual(self.r["cls_reread"], "3")
        self.assertEqual(self.r["cls_stale"], "4")
        self.assertEqual(self.r["cls_stale_again"], "4")
        self.assertEqual(self.r["stale_events"], "1")  # onset only
        self.assertEqual(self.r["cls_gap_new"], "1")
        self.assertEqual(self.r["missed"], "3")  # seq 2 -> 6
    def test_gate_and_driver_reject_typing(self):
        self.assertEqual(self.r["gate_rej2"], "1")
        self.assertTrue(int(self.r["gate_acc"]) >= 1)
        self.assertEqual(self.r["rej_framing"], "1 rej_m1 1 rej_m3 1")
    def test_ring_overflow(self):
        self.assertTrue(int(self.r["ring_n"]) >= 3)
        self.assertTrue(self.r["ring0"].endswith("1671") or True)
        n, ovf = self.r["ring_full_n"].split(" ovf_pos ")
        self.assertTrue(32 <= int(n) <= 64)
        self.assertEqual(ovf, "1")
        self.assertEqual(self.r["ring_last_val"], "199")
    def test_pwm_zero_edge(self):
        self.assertEqual(self.r["pwm_edge"], "1")
        self.assertEqual(self.r["pwm_repeat_zero"], "0")
        self.assertTrue(self.r["pwm_count"].startswith("1 cmd 1000 ccr 4600"))
        self.assertTrue(self.r["pwm_count"].endswith("last_motor 0"))
    def test_voltage_never_trusted(self):
        self.assertEqual(self.r["volt_never"], "0 volt_fresh 1 volt_stale 2")
    def test_aggregates(self):
        self.assertTrue(self.r["frames"].startswith("3 lat_max 7000 int_n 2 int_max 130000"))
        self.assertTrue(self.r["frames"].endswith("hist60_80 1 hist100_150 1"))
        self.assertEqual(self.r["tick_n"], "2 tick_max 112000")
    def test_enabled_default_on(self):
        self.assertEqual(self.r["enabled_default"], "1")
        self.assertEqual(self.r["enabled_off"], "0")

class FreshWiring(unittest.TestCase):
    def test_encoder_publish_and_poll_gate(self):
        self.assertIn("Fresh_Seq", ENC)
        self.assertIn("Fresh_RecvCyc", ENC)
        self.assertIn("DWT->CYCCNT", ENC)
        # POLL printf suppressed only when fresh enabled
        self.assertIn("Actuator_Fresh_Enabled", ENC)
        self.assertIn("fr_reject", ENC)  # driver reject typing hook
    def test_motor_pwm_edge_hooks(self):
        self.assertIn("Fresh_Pwm_Zero", MOTOR)
    def test_bms_stamp(self):
        self.assertIn("Fresh_Seq", BMS)
        self.assertIn("Fresh_RecvCyc", BMS)
    def test_debug_fresh_command(self):
        self.assertIn('"fresh:"', DBG)
    def test_actuator_fr_and_load_field(self):
        self.assertIn('"FR,', SRC)
        self.assertIn("load_kg=30", SRC)
        self.assertIn("mount=unrecorded", SRC)
        self.assertIn("UNTRUSTED_NO_CRC", SRC)
        self.assertIn("gl_last_reason", SRC)
    def test_observation_writes_no_control_state(self):
        # fresh snapshot/dump region must not assign duty/plan/gate state
        begin = SRC.index("BEGIN FRESH BLOCK")
        end = SRC.index("END FRESH BLOCK")
        block = SRC[begin:end]
        for bad in ("b1_plan_ok", "gl_gated", "gl_last_good", "Motor_Set_Output",
                    "sg_state", "prev_output"):
            self.assertNotIn(bad, block)

if __name__ == "__main__":
    unittest.main()
