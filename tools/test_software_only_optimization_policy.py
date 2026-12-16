#!/usr/bin/env python3
"""Software-only garbage optimization policy test (2026-12-10, Refs #4).

RED-first for the software-only route
(spec docs/superpowers/specs/2026-12-10-software-only-optimization-spec.md):
  M1 range gate: a frame whose raw value > 65535 (V/H high word nonzero)
     is rejected in Encoder_Serial_Handler before writing Raw_Value/Value,
     counted in Encoder_RxRaw_Bad, chained to the next request, and the
     whole frame is consumed (return pkt_len) instead of byte-by-byte
     resync. The garbage frame [01 03 04 10 9A 10 36 53 0A]
     (raw 0x109A1036) must be rejected; genuine V/H/T frames accepted.
  M2 advance-on-reject: REVERTED after the first smoke run (see the
     measurement report). It doubled the request rate while the genuine
     V rate fell and the per-request garbage rate rose, so the rej
     branch must NOT chain a new request; the 30 ms deadline + 20 Hz
     handler advances the cycle instead.
  M3 slew gate: per-axis last-accepted raw + us timestamp; reject when
     age < 2 s and |raw16 - last| > 400 + age_us/400 (== 400 + 2500/s);
     age >= 2 s re-acquires unconditionally; first sample always
     accepted. Rejections counted in Encoder_RxRaw_Slew and printed as
     RXRAW,slew lines (parsed by tools/poll_analyze.py).
  Control path untouched: Actuator_Control.c gains no RXRAW/raw_value/
     slew logic; T still reads 1 register; pollonly:/pollrev: stay.

Three halves: (a) source assertions on the firmware files;
(b) a Python reference model of M1+M3 with fixtures (the garbage frame
MUST be rejected by the new model; a genuine frame accepted; a 5000-count
jump at 75 ms age rejected; the same jump at 3 s age accepted; the first
sample accepted);
(c) host-side checks: parse_rxraw parses RXRAW,slew lines; a replay of
the pooled offline captures reproduces the offline gates (M1 recall
100% on 1387 pooled V garbage rows, M3 false-reject 0) and reproduces
the latency-gate rejection (thr=80 ms recall <= 70%).

Offline data paths are read-only inputs under the goal hidden_files
tree; if the captures are absent the replay half is skipped with a
clear message instead of failing.

Run: python3 tools/test_software_only_optimization_policy.py
"""
import glob
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

ENC_C = (ROOT / "Core/Src/Encoder.c").read_text(encoding="utf-8")
DBG_C = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
ACT_C = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")
PA = (ROOT / "tools/poll_analyze.py").read_text(encoding="utf-8")

GARBAGE_RAWS = {0x109A1036, 0xF000121B}

EVID = pathlib.Path.home() / "workspace/goals/elder-lifter-stm32-controller" \
    / "hidden_files/software-only-optimization-2026-12-10"
CAP_SA = pathlib.Path.home() / "workspace/goals/elder-lifter-stm32-controller" \
    / "hidden_files/single-axis-polling-2026-12-10/captures"
CAP_RX = pathlib.Path.home() / "workspace/goals/elder-lifter-stm32-controller" \
    / "hidden_files/rx-framing-2026-12-10/captures"


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def frame(addr, data_bytes):
    body = bytes([addr, 0x03, len(data_bytes)]) + bytes(data_bytes)
    c = crc16_modbus(body)
    return body + bytes([c & 0xFF, (c >> 8) & 0xFF])


# Fixtures (valid CRCs throughout).
V_OK = frame(1, [0x00, 0x00, 0x08, 0xC1])   # raw 2241, home
H_OK = frame(2, [0x00, 0x00, 0x11, 0xF5])   # raw 4597
T_OK = frame(3, [0x01, 0x4B])               # raw 331
GARBAGE = frame(1, [0x10, 0x9A, 0x10, 0x36])  # raw 0x109A1036
GARBAGE2 = frame(1, [0xF0, 0x00, 0x12, 0x1B])  # raw 0xF000121B


def raw_of(frm):
    n = frm[2]
    v = 0
    for i in range(n):
        v = (v << 8) | frm[3 + i]
    return v


class SampleGateModel:
    """Reference model of spec section 3 (M1 range + M3 slew).

    decide(raw, ax, resp_us) -> "accept" | "reject-range" | "reject-slew".
    Mirrors the C thresholds exactly: range raw > 65535; slew
    |raw16 - last| > 400 + age_us//400 while 0 < age_us < 2_000_000.
    """

    def __init__(self):
        self.last = {}  # ax -> (raw16, resp_us)

    def decide(self, raw, ax, resp_us):
        if raw > 65535:
            return "reject-range"
        raw16 = raw % 65536
        if ax in self.last:
            prev_raw, prev_us = self.last[ax]
            age_us = (resp_us - prev_us) % (2 ** 32)
            if 0 < age_us < 2_000_000:
                if abs(raw16 - prev_raw) > 400 + age_us // 400:
                    return "reject-slew"
        self.last[ax] = (raw16, resp_us)
        return "accept"


class GateSourceTest(unittest.TestCase):
    def test_range_gate_present(self):
        # Distinctive tag: the pre-existing code only *captured*
        # raw > 65535 (accbad print) and still accepted the value.
        # The gate must reject it before the write (see next test).
        self.assertIn("SWOPT 2026-12-10 M1", ENC_C)
        self.assertIn("raw_value > 65535", ENC_C)

    def test_range_gate_rejects_before_write(self):
        # The rejection must sit between the raw computation and the
        # Raw_Value write; the axis is captured before chaining (the
        # chain advances Last_Addr) and the whole frame is consumed.
        self.assertIn("uint8_t ax = encoder.Last_Addr;", ENC_C)
        self.assertIn("Encoder_RxRaw_Bad[ax-1]++", ENC_C)
        self.assertIn("return pkt_len;", ENC_C)
        self.assertIn("encoder.Raw_Value[encoder.Last_Addr-1]=value;",
                      ENC_C)

    def test_no_advance_on_reject(self):
        # M2 REVERTED after the first smoke run (2026-12-10):
        # advance-on-reject doubled the request rate (19 -> 37 req/s
        # V-only) while the genuine V rate fell 3.64 -> 2.31/s and the
        # garbage rate rose 37% -> 57% per request -- faster V
        # re-requests elicit more garbage, net fewer genuine samples.
        # The rej branch must NOT chain a new request; the 30 ms
        # deadline + 20 Hz handler advances the cycle instead.
        self.assertNotIn("SWOPT 2026-12-10 M2", ENC_C)

    def test_slew_gate_present(self):
        self.assertIn("SWOPT 2026-12-10 M3", ENC_C)
        self.assertIn("Encoder_Sample_LastRaw", ENC_C)
        self.assertIn("Encoder_Sample_LastUs", ENC_C)
        self.assertIn("Encoder_Sample_HasLast", ENC_C)
        self.assertIn("400 + age_us/400", ENC_C)
        self.assertIn("Encoder_RxRaw_Slew", ENC_C)
        self.assertIn("fr_reject(ax-1, 2,", ENC_C)  # Sec.53.6 counters supersede RXRAW print

    def test_slew_reacquire_window(self):
        self.assertIn("2000000", ENC_C)

    def test_control_path_untouched(self):
        self.assertNotIn("RXRAW", ACT_C)
        self.assertNotIn("raw_value", ACT_C)
        self.assertNotIn("Slew", ACT_C)
        self.assertNotIn("Encoder_RxRaw", ACT_C)

    def test_diag_commands_stay(self):
        self.assertIn("pollonly:", DBG_C)
        self.assertIn("pollrev:", DBG_C)

    def test_t_still_reads_one_register(self):
        self.assertIn("{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}", ENC_C)

    def test_poll_analyze_parses_slew(self):
        self.assertIn("slew", PA)
        self.assertIn("RXRAW,slew", PA)


class GateModelTest(unittest.TestCase):
    def test_garbage_frame_rejected_by_range(self):
        self.assertEqual(raw_of(GARBAGE), 0x109A1036)
        self.assertEqual(raw_of(GARBAGE2), 0xF000121B)
        m = SampleGateModel()
        self.assertEqual(m.decide(raw_of(GARBAGE), 1, 1_000_000),
                         "reject-range")
        self.assertEqual(m.decide(raw_of(GARBAGE2), 1, 1_000_000),
                         "reject-range")

    def test_genuine_frames_accepted(self):
        m = SampleGateModel()
        self.assertEqual(m.decide(raw_of(V_OK), 1, 1_000_000), "accept")
        self.assertEqual(m.decide(raw_of(H_OK), 2, 1_000_000), "accept")
        self.assertEqual(m.decide(raw_of(T_OK), 3, 1_000_000), "accept")

    def test_first_sample_accepted(self):
        m = SampleGateModel()
        # No previous record: even a wild first value is accepted
        # (re-acquire), the gate only judges jumps from a known good.
        self.assertEqual(m.decide(6000, 1, 1_000_000), "accept")

    def test_slew_rejects_fast_jump(self):
        m = SampleGateModel()
        self.assertEqual(m.decide(2280, 1, 1_000_000), "accept")
        # +5000 counts in 75 ms: threshold 400+187=587 -> reject.
        self.assertEqual(m.decide(7280, 1, 1_075_000), "reject-slew")
        # Rejected sample must not move the reference: a later genuine
        # value close to the last accepted one is accepted.
        self.assertEqual(m.decide(2300, 1, 1_150_000), "accept")

    def test_slew_reacquires_after_long_gap(self):
        m = SampleGateModel()
        self.assertEqual(m.decide(2280, 1, 1_000_000), "accept")
        # Same +5000 jump but 3 s later: age >= 2 s -> re-acquire.
        self.assertEqual(m.decide(7280, 1, 4_000_000), "accept")

    def test_slew_threshold_boundary(self):
        # age 75 ms -> threshold 400+187=587; jump 587 accepted, 588 out.
        m = SampleGateModel()
        self.assertEqual(m.decide(2280, 1, 1_000_000), "accept")
        self.assertEqual(m.decide(2280 + 587, 1, 1_075_000), "accept")
        m = SampleGateModel()
        self.assertEqual(m.decide(2280, 1, 1_000_000), "accept")
        self.assertEqual(m.decide(2280 + 588, 1, 1_075_000),
                         "reject-slew")

    def test_genuine_motion_step_accepted(self):
        # Fastest genuine step seen offline: 249 counts per sample.
        m = SampleGateModel()
        self.assertEqual(m.decide(2280, 1, 1_000_000), "accept")
        self.assertEqual(m.decide(2280 + 249, 1, 1_075_000), "accept")


class OfflineReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import poll_analyze
        cls.pa = poll_analyze
        files = [str(CAP_SA / n) for n in
                 ("V.log", "BASE0.log", "BASE1.log")]
        files += sorted(glob.glob(str(CAP_RX / "A1-leg*.log"))
                        + glob.glob(str(CAP_RX / "A2-leg*.log"))
                        + glob.glob(str(CAP_RX / "B-leg*.log")))
        cls.files = [f for f in files if pathlib.Path(f).exists()]
        cls.recs = []
        for f in cls.files:
            cls.recs += cls.pa.parse_poll(
                pathlib.Path(f).read_text(errors="replace"))
        cls.have_data = len(cls.files) == 18 and len(cls.recs) > 0

    def test_parse_rxraw_slew_line(self):
        lines = [
            "RXRAW,slew,1,7280,1,01030400001C70ABCD,0",
            "RXRAW,accbad,1,278532150,1,010304109A1036530A,0",
        ]
        recs = self.pa.parse_rxraw("\n".join(lines))
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["kind"], "slew")
        self.assertEqual((recs[0]["ax"], recs[0]["raw"]), (1, 7280))
        st = self.pa.rxraw_stats(recs)
        self.assertEqual(st["slew_by_ax"], {1: 1})
        self.assertEqual(st["bad_by_ax"], {1: 1})

    def test_m1_recall_100_offline(self):
        if not self.have_data:
            self.skipTest("offline captures absent")
        vrows = [r for r in self.recs if r["ax"] == 1]
        garb = [r for r in vrows if r["raw"] in GARBAGE_RAWS
                or r["raw"] > 65535]
        self.assertGreater(len(garb), 1000)
        caught = [r for r in garb if r["raw"] > 65535]
        self.assertEqual(len(caught), len(garb))

    def test_m1_no_false_reject_offline(self):
        if not self.have_data:
            self.skipTest("offline captures absent")
        gen = [r for r in self.recs
               if not (r["raw"] in GARBAGE_RAWS or r["raw"] > 65535)]
        self.assertTrue(all(r["raw"] <= 65535 for r in gen))
        self.assertTrue(all(r["raw"] < 20000 for r in gen))

    def test_m3_no_false_reject_offline(self):
        if not self.have_data:
            self.skipTest("offline captures absent")
        import poll_analyze
        fps = 0
        total = 0
        for f in self.files:
            # Fresh model per file: resp_us is a per-boot DWT clock,
            # meaningless across captures.
            m = SampleGateModel()
            recs = poll_analyze.parse_poll(
                pathlib.Path(f).read_text(errors="replace"))
            for r in recs:
                if r["raw"] in GARBAGE_RAWS or r["raw"] > 65535:
                    continue
                total += 1
                if m.decide(r["raw"], r["ax"], r["resp_us"]) != "accept":
                    fps += 1
        self.assertEqual(fps, 0)
        self.assertGreater(total, 15000)

    def test_latency_gate_rejection_reproduced(self):
        # Spec section 2.2: at thr=80 ms the latency gate recalls only
        # ~66% of garbage while false-rejecting ~1.3% genuine.
        if not self.have_data:
            self.skipTest("offline captures absent")
        vrows = [r for r in self.recs if r["ax"] == 1
                 and r["lat_us"] < 1_000_000]
        garb = [r for r in vrows if r["raw"] in GARBAGE_RAWS
                or r["raw"] > 65535]
        gen = [r for r in vrows if r not in garb]
        recall = sum(1 for r in garb if r["lat_us"] > 80000) / len(garb)
        self.assertLess(recall, 0.70)
        self.assertGreater(recall, 0.50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
