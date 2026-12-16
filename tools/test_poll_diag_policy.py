#!/usr/bin/env python3
"""Poll-order diagnostic policy test (2026-12-10, Refs #4).

RED-first for Step 1 instrumentation
(spec docs/superpowers/specs/2026-12-10-si-units-spec.md section 0.3):
  - us hardware timestamp (DWT CYCCNT, 72 MHz) on every encoder poll;
  - one POLL line per response: seq / order / axis / req_us / resp_us /
    latency / per-axis age / raw count / tick;
  - pollrev:1/0 UART command reverses the poll order T->H->V
    (default forward V->H->T), runtime-switchable without reflash;
  - T still reads 1 register, BM format unchanged, control path
    (Actuator_Control.c) untouched.

Two halves: (a) source assertions on the firmware files;
(b) fixture tests for the host-side POLL/BM merge analyzer
(tools/poll_analyze.py), which computes per-axis poll intervals,
sweep period, order verification and settle sample ages.

Run: python3 tools/test_poll_diag_policy.py
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

ENC_C = (ROOT / "Core/Src/Encoder.c").read_text(encoding="utf-8")
ENC_H = (ROOT / "Core/Inc/Encoder.h").read_text(encoding="utf-8")
DBG_C = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
ACT_C = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

# Synthetic forward-order capture: 2 sweeps V->H->T, 250 ms per axis.
FWD_LINES = [
    "POLL,1,0,1,1000000,1000800,800,750000,858,1000",
    "POLL,2,0,2,1250000,1250800,800,750000,19,1250",
    "POLL,3,0,3,1500000,1500800,800,750000,331,1500",
    "POLL,4,0,1,1750000,1750800,800,750000,900,1750",
    "POLL,5,0,2,2000000,2000800,800,750000,25,2000",
    "POLL,6,0,3,2250000,2250800,800,750000,340,2250",
]
REV_LINES = [
    "POLL,11,1,3,3000000,3000800,800,750000,340,3000",
    "POLL,12,1,2,3250000,3250800,800,750000,25,3250",
    "POLL,13,1,1,3500000,3500800,800,750000,900,3500",
    "POLL,14,1,3,3750000,3750800,800,750000,345,3750",
    "POLL,15,1,2,4000000,4000800,800,750000,30,4000",
    "POLL,16,1,1,4250000,4250800,800,750000,910,4250",
]


class PollDiagSourceTest(unittest.TestCase):
    def test_us_timestamp_present(self):
        self.assertIn("DWT", ENC_C)
        self.assertIn("CYCCNT", ENC_C)

    def test_poll_line_present(self):
        self.assertIn('"POLL,', ENC_C)
        for field in ("req", "resp", "lat", "age"):
            self.assertIn(field, ENC_C.lower())

    def test_pollrev_command_present(self):
        self.assertIn("pollrev:", DBG_C)
        self.assertIn("Poll_Reverse", ENC_H)
        self.assertIn("Poll_Reverse", ENC_C)

    def test_reverse_step_logic_present(self):
        # Reverse order decrements Last_Addr (3->2->1->3); forward increments.
        self.assertRegex(ENC_C, r"Last_Addr\s*--")

    def test_t_still_reads_one_register(self):
        self.assertIn("{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}", ENC_C)

    def test_bm_format_unchanged(self):
        self.assertIn('"BM,%lu,%d,%d,%.1f', ACT_C)

    def test_control_path_untouched_by_diag(self):
        self.assertNotIn("POLL,", ACT_C)
        self.assertNotIn("pollrev", ACT_C.lower())
        # Sec.53 freshness: DWT observation stamps in control snapshot
        # are the preregistered exception; POLL/RXRAW diag prints stay out.
        self.assertIn("BEGIN FRESH BLOCK", ACT_C)

    def test_temp_diag_marker(self):
        self.assertIn("TEMP diag 2026-12-10", ENC_C)


class PollAnalyzeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import poll_analyze
        cls.pa = poll_analyze

    def test_parse_forward(self):
        recs = self.pa.parse_poll("\n".join(FWD_LINES))
        self.assertEqual(len(recs), 6)
        self.assertEqual(recs[0]["ax"], 1)
        self.assertEqual(recs[0]["req_us"], 1000000)
        self.assertEqual(recs[0]["lat_us"], 800)
        self.assertEqual(recs[0]["raw"], 858)

    def test_forward_order_and_intervals(self):
        recs = self.pa.parse_poll("\n".join(FWD_LINES))
        st = self.pa.poll_stats(recs)
        self.assertEqual(st["order"], "FWD")
        self.assertAlmostEqual(st["per_axis_interval_us"][1], 750000, delta=1)
        self.assertAlmostEqual(st["per_axis_interval_us"][2], 750000, delta=1)
        self.assertAlmostEqual(st["per_axis_interval_us"][3], 750000, delta=1)
        self.assertAlmostEqual(st["sweep_us"], 750000, delta=1)
        self.assertAlmostEqual(st["median_lat_us"], 800, delta=1)
        self.assertEqual(st["counts"], {1: 2, 2: 2, 3: 2})

    def test_reverse_order_detected(self):
        recs = self.pa.parse_poll("\n".join(REV_LINES))
        st = self.pa.poll_stats(recs)
        self.assertEqual(st["order"], "REV")
        self.assertAlmostEqual(st["sweep_us"], 750000, delta=1)

    def test_order_switch_reported(self):
        recs = self.pa.parse_poll("\n".join(FWD_LINES + REV_LINES))
        st = self.pa.poll_stats(recs)
        self.assertEqual(st["order"], "MIXED")
        self.assertEqual(len(st["switches"]), 1)
        self.assertEqual(st["switches"][0]["ord"], 1)

    def test_settle_sample_ages(self):
        recs = self.pa.parse_poll("\n".join(FWD_LINES))
        # Settle ticks (ms) per axis: V at 1800, H at 2100, T at 2300.
        ages = self.pa.settle_sample_ages(recs, {1: 1800, 2: 2100, 3: 2300})
        self.assertEqual(ages[1], 50)   # last V resp tick 1750
        self.assertEqual(ages[2], 100)  # last H resp tick 2000
        self.assertEqual(ages[3], 50)   # last T resp tick 2250

    def test_malformed_lines_skipped(self):
        recs = self.pa.parse_poll("POLL,garbage\n" + "\n".join(FWD_LINES[:2])
                                   + "\nBM,123,1,2,3\n")
        self.assertEqual(len(recs), 2)

    def test_wrap_straddle_interval(self):
        # DWT us wraps at 59652324, not 2**32: two V samples straddling
        # the wrap, 150000 us apart, must give a 150000 us interval.
        lines = [
            "POLL,1,0,1,59650000,59651000,1000,0,858,1000",
            "POLL,2,0,2,59655000,59656000,1000,0,19,1050",
            "POLL,3,0,3,59660000,59661000,1000,0,331,1100",
            "POLL,4,0,1,148000,148676,676,150000,900,1150",
        ]
        recs = self.pa.parse_poll("\n".join(lines))
        st = self.pa.poll_stats(recs)
        self.assertAlmostEqual(st["per_axis_interval_us"][1], 150000,
                               delta=2000)

    def test_wrap_outlier_lat_excluded(self):
        lines = FWD_LINES + [
            "POLL,7,0,1,1000,2000,4235392057,4235815571,900,3000",
        ]
        recs = self.pa.parse_poll("\n".join(lines))
        st = self.pa.poll_stats(recs)
        self.assertEqual(st["wrap_outlier_lat"], 1)
        self.assertEqual(st["wrap_outlier_age"], 1)
        self.assertAlmostEqual(st["median_lat_us"], 800, delta=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
