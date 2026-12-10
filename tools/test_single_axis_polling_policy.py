#!/usr/bin/env python3
"""Single-axis polling policy test (2026-12-10, Refs #4).

RED-first for single-axis garbage-source localization
(spec docs/superpowers/specs/2026-12-10-single-axis-polling-spec.md):
  - `pollonly:` UART command selects the poll mode at runtime:
    0 = normal cycle (default), 1/2/3 = poll only V/H/T,
    9 = silent (no encoder requests at all);
  - mode switches print a POLLONLY boundary snapshot carrying the
    cumulative RXRAW counters, so per-window garbage deltas are exact
    and do not depend on the 100 ms rate-limited print count;
  - CheckPacket gains an address guard (addr 1..3): silent mode holds
    Last_Addr == 0, and without the guard a snapshot starting
    [00 03 04 ...] with a passing CRC would be accepted and index
    Raw_Value[Last_Addr-1] out of bounds;
  - control path untouched, T still reads 1 register, trim untouched.

Three halves: (a) source assertions on the firmware files;
(b) a Python reference model of the poll-axis selection (intended
semantics pinned here; the C code must match it);
(c) fixture tests for the host-side POLLONLY parser and the
per-window garbage statistics in tools/poll_analyze.py.

Run: python3 tools/test_single_axis_polling_policy.py
"""
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

ENC_C = (ROOT / "Core/Src/Encoder.c").read_text(encoding="utf-8")
ENC_H = (ROOT / "Core/Inc/Encoder.h").read_text(encoding="utf-8")
DBG_C = (ROOT / "Core/Src/Debug_Serial.c").read_text(encoding="utf-8")
ACT_C = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

GARBAGE_RAWS = {0x109A1036, 0xF000121B}


def poll_axis_model(mode, reverse, last_addr):
    """Reference model of Encoder_GetValue axis selection (spec section 3).

    Returns the axis to request next, or None for silent mode.
    `last_addr` is the address used by the previous request.
    """
    if mode == 9:
        return None
    if mode in (1, 2, 3):
        return mode
    if mode == 0:
        if reverse:
            return 3 if last_addr <= 1 else last_addr - 1
        return 1 if last_addr >= 3 else last_addr + 1
    return last_addr  # illegal mode: state unchanged, keep cycling


class SingleAxisSourceTest(unittest.TestCase):
    def test_set_poll_only_declared_and_defined(self):
        self.assertIn("Encoder_Set_Poll_Only", ENC_H)
        self.assertIn("Encoder_Set_Poll_Only", ENC_C)

    def test_pollonly_command_present(self):
        self.assertIn("pollonly:", DBG_C)
        self.assertIn("Set_Poll_Only", DBG_C)

    def test_poll_only_state_variable(self):
        self.assertIn("Encoder_Poll_Only", ENC_C)

    def test_getvalue_silent_branch(self):
        # Silent mode returns without transmitting a request.
        self.assertIn("Encoder_Poll_Only == 9", ENC_C)

    def test_getvalue_single_axis_fix(self):
        # Single-axis mode pins Last_Addr to the selected axis.
        self.assertIn("Last_Addr = Encoder_Poll_Only", ENC_C)

    def test_silent_sets_last_addr_zero(self):
        m = re.search(r"void Encoder_Set_Poll_Only.*?^}",
                      ENC_C, re.S | re.M)
        self.assertIsNotNone(m, "Encoder_Set_Poll_Only body not found")
        self.assertIn("Last_Addr = 0", m.group(0))

    def test_pollonly_snapshot_print(self):
        self.assertIn("POLLONLY mode=", ENC_C)
        for field in ("rej1=", "rej2=", "rej3=", "bad1=", "bad2=",
                      "bad3=", "dropped="):
            self.assertIn(field, ENC_C)

    def test_checkpacket_address_guard(self):
        self.assertIn("addr < 1) || (addr > MAX_ENCODER", ENC_C)

    def test_t_still_reads_one_register(self):
        self.assertIn("{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}", ENC_C)

    def test_control_path_untouched(self):
        self.assertNotIn("POLL,", ACT_C)
        self.assertNotIn("RXRAW", ACT_C)
        self.assertNotIn("pollonly", ACT_C.lower())

    def test_temp_diag_marker(self):
        self.assertIn("TEMP diag 2026-12-10", ENC_C)


class PollAxisModelTest(unittest.TestCase):
    def test_single_axis_pins(self):
        for mode in (1, 2, 3):
            for last in (1, 2, 3):
                self.assertEqual(poll_axis_model(mode, 0, last), mode)
                self.assertEqual(poll_axis_model(mode, 1, last), mode)

    def test_silent_returns_none(self):
        for last in (1, 2, 3):
            self.assertIsNone(poll_axis_model(9, 0, last))

    def test_normal_forward_cycles(self):
        self.assertEqual([poll_axis_model(0, 0, a) for a in (1, 2, 3)],
                         [2, 3, 1])

    def test_normal_reverse_cycles(self):
        self.assertEqual([poll_axis_model(0, 1, a) for a in (1, 2, 3)],
                         [3, 1, 2])

    def test_illegal_mode_keeps_state(self):
        self.assertEqual(poll_axis_model(5, 0, 2), 2)


class PollOnlyAnalyzeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import poll_analyze
        cls.pa = poll_analyze
        cls.snap_lines = [
            "POLLONLY mode=1 rej1=10 rej2=5 rej3=0 bad1=3 bad2=0 "
            "bad3=0 dropped=7",
            "POLLONLY mode=2 rej1=16 rej2=5 rej3=1 bad1=5 bad2=0 "
            "bad3=0 dropped=9",
            "POLL,garbage",
        ]
        cls.poll_lines = [
            "POLL,1,0,1,1000000,1000800,800,750000,858,1000",
            "POLL,2,0,1,1001000,1001800,800,750000,278532150,1010",
            "POLL,3,0,1,1002000,1002800,800,750000,900,1020",
            "POLL,4,0,2,1003000,1003800,800,750000,19,1030",
            "POLL,5,0,2,1004000,1004800,800,750000,25,1040",
            "POLL,6,0,3,1005000,1005800,800,750000,331,1050",
        ]
        cls.rxraw_lines = [
            "RXRAW,accbad,1,278532150,4,010304109A1036530A,7",
            "RXRAW,rej,2,1,9,11,010304109A1036FFFF,8",
        ]

    def test_parse_pollonly(self):
        snaps = self.pa.parse_pollonly("\n".join(self.snap_lines))
        self.assertEqual(len(snaps), 2)
        s0 = snaps[0]
        self.assertEqual(s0["mode"], 1)
        self.assertEqual(s0["rej"], [10, 5, 0])
        self.assertEqual(s0["bad"], [3, 0, 0])
        self.assertEqual(s0["dropped"], 7)
        self.assertEqual(snaps[1]["mode"], 2)

    def test_window_garbage_stats(self):
        pa = self.pa
        poll = pa.parse_poll("\n".join(self.poll_lines))
        rxraw = pa.parse_rxraw("\n".join(self.rxraw_lines))
        snaps = pa.parse_pollonly("\n".join(self.snap_lines))
        st = pa.window_garbage_stats(poll, rxraw, snaps[0], snaps[1], 60.0)
        self.assertEqual(st["polls_by_ax"], {1: 3, 2: 2, 3: 1})
        self.assertEqual(st["garb_by_ax"], {1: 1, 2: 0, 3: 0})
        self.assertAlmostEqual(st["garb_rate_by_ax"][1], 100.0 / 3)
        self.assertEqual(st["garb_rate_by_ax"][2], 0.0)
        # Counter deltas, not printed-line counts: rej1 16-10=6, bad1 5-3=2.
        self.assertEqual(st["rej_delta_by_first_ax"], {1: 6, 2: 0, 3: 1})
        self.assertEqual(st["bad_delta_by_ax"], {1: 2, 2: 0, 3: 0})
        self.assertAlmostEqual(st["rej1_rate_per_s"], 0.1)
        self.assertEqual(st["dropped_delta"], 2)
        self.assertIn("010304109A1036530A", st["patterns"])
        self.assertEqual(st["seq_missing"], 0)

    def test_window_garbage_stats_silent(self):
        # Silent window: no POLL lines, rej delta is the only evidence.
        pa = self.pa
        snaps = pa.parse_pollonly("\n".join(self.snap_lines))
        st = pa.window_garbage_stats([], [], snaps[0], snaps[1], 90.0)
        self.assertEqual(st["polls_by_ax"], {1: 0, 2: 0, 3: 0})
        self.assertEqual(st["rej_delta_by_first_ax"][1], 6)
        self.assertAlmostEqual(st["rej1_rate_per_s"], 6.0 / 90.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
