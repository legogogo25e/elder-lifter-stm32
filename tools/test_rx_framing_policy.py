#!/usr/bin/env python3
"""RX framing fix policy test (2026-12-10, Refs #4).

RED-first for the RX framing repair
(spec docs/superpowers/specs/2026-12-10-rx-framing-spec.md sections 3-4):
  - Encoder_Serial_CheckPacket validates length and per-axis byte-count
    (V/H = 4 bytes for 2 registers, T = 2 bytes for 1 register) before CRC;
    truncated frames (len < packet_len + 2) are rejected instead of CRC-ing
    stale bytes past the IDLE snapshot;
  - RXRAW capture: rejected plausible frame starts (first byte in 1..3)
    and accepted-but-implausible values (raw > 65535) print their raw RX
    bytes, rate-limited, with per-axis counters, so the byte-level
    mechanism of the 0x109A1036 garbage can be located on the rerun;
  - control path untouched, T still reads 1 register, trim untouched.

Three halves: (a) source assertions on the firmware files;
(b) a Python reference model of the old vs the fixed CheckPacket, with
fixtures (a wrong byte-count frame and a truncated frame MUST be accepted
by the old model and rejected by the new one -- that is the defect);
(c) fixture tests for the host-side RXRAW parser in tools/poll_analyze.py.

Honest limit pinned here: a garbage slice with byte-count == 4 and a
valid CRC (e.g. [01 03 04 10 9A 10 36 + CRC]) still passes the fixed
check -- the byte-count gate cannot catch it. The RXRAW accbad capture
is the catcher for that case; the test asserts both facts.

Run: python3 tools/test_rx_framing_policy.py
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

ENC_C = (ROOT / "Core/Src/Encoder.c").read_text(encoding="utf-8")
ACT_C = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

GARBAGE_RAWS = {0x109A1036, 0xF000121B}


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


def check_packet_old(frame_bytes, length, addr):
    """Mirror of the pre-fix C code: ignores `length`, no byte-count check.
    Reads frame_bytes[2] unguarded (IndexError on len < 3, as the C code
    reads a stale byte) and CRCs past `length`."""
    if frame_bytes[0] == addr and frame_bytes[1] == 0x03:
        packet_len = frame_bytes[2] + 3
        c = crc16_modbus(frame_bytes[:packet_len])
        if c == (frame_bytes[packet_len]
                 | (frame_bytes[packet_len + 1] << 8)):
            return packet_len + 2
    return 0


def check_packet_new(frame_bytes, length, addr):
    """Reference model of spec section 3 (fixed CheckPacket)."""
    if length < 3:
        return 0
    if frame_bytes[0] == addr and frame_bytes[1] == 0x03:
        expect_bc = 2 if addr == 3 else 4
        if frame_bytes[2] != expect_bc:
            return 0
        packet_len = frame_bytes[2] + 3
        if length < packet_len + 2:
            return 0
        c = crc16_modbus(frame_bytes[:packet_len])
        if c == (frame_bytes[packet_len]
                 | (frame_bytes[packet_len + 1] << 8)):
            return packet_len + 2
    return 0


# Fixtures (valid CRCs throughout).
V_OK = frame(1, [0x00, 0x00, 0x08, 0xC1])   # raw 2241, home
H_OK = frame(2, [0x00, 0x00, 0x11, 0xF5])   # raw 4597
T_OK = frame(3, [0x01, 0x4B])               # raw 331
V_WRONG_BC = frame(1, [0x08, 0xC1])         # byte-count 2, valid CRC
T_WRONG_BC = frame(3, [0x00, 0x00, 0x01, 0x4B])  # byte-count 4, valid CRC
GARBAGE_SLICE = frame(1, [0x10, 0x9A, 0x10, 0x36])  # raw 0x109A1036


class FramingSourceTest(unittest.TestCase):
    def test_per_axis_byte_count_check(self):
        self.assertIn("expect_bc", ENC_C)
        self.assertIn("rx_data[2] != expect_bc", ENC_C)

    def test_truncated_frame_rejected(self):
        self.assertIn("len < packet_len + 2", ENC_C)

    def test_short_buffer_guarded(self):
        self.assertIn("len < 3", ENC_C)

    def test_rxraw_reject_capture(self):
        # Sec.53.6: RXRAW printf capture removed to fit bin below the
        # settings page; typed reject counters via fr_reject supersede.
        self.assertIn("fr_reject(first_ax-1, 0,", ENC_C)

    def test_rxraw_implausible_accept_capture(self):
        self.assertIn("fr_reject(ax-1, 1,", ENC_C)

    def test_rxraw_counters_and_rate_limit(self):
        self.assertIn("Encoder_RxRaw_Rej", ENC_C)
        self.assertIn("Encoder_RxRaw_Bad", ENC_C)
        self.assertIn("Encoder_RxRaw_Dropped", ENC_C)

    def test_t_still_reads_one_register(self):
        self.assertIn("{0x03,0x03,0x00,0x00,0x00,0x01,0x85,0xE8}", ENC_C)

    def test_control_path_untouched(self):
        self.assertNotIn("POLL,", ACT_C)
        self.assertNotIn("RXRAW", ACT_C)
        # Sec.53 freshness: DWT observation stamps in control snapshot
        # are the preregistered exception; POLL/RXRAW diag prints stay out.
        self.assertIn("BEGIN FRESH BLOCK", ACT_C)


class FramingModelTest(unittest.TestCase):
    def test_valid_frames_pass_new(self):
        self.assertEqual(check_packet_new(V_OK, len(V_OK), 1), 9)
        self.assertEqual(check_packet_new(H_OK, len(H_OK), 2), 9)
        self.assertEqual(check_packet_new(T_OK, len(T_OK), 3), 7)

    def test_wrong_byte_count_rejected_by_new_accepted_by_old(self):
        # The defect: old logic accepts a valid-CRC frame whose byte-count
        # does not match the axis (V with bc=2, T with bc=4).
        self.assertEqual(check_packet_old(V_WRONG_BC, len(V_WRONG_BC), 1), 7)
        self.assertEqual(check_packet_new(V_WRONG_BC, len(V_WRONG_BC), 1), 0)
        self.assertEqual(check_packet_old(T_WRONG_BC, len(T_WRONG_BC), 3), 9)
        self.assertEqual(check_packet_new(T_WRONG_BC, len(T_WRONG_BC), 3), 0)

    def test_truncated_frame_rejected_by_new_accepted_by_old(self):
        # Old logic CRCs past `length` into stale snapshot bytes.
        self.assertEqual(check_packet_old(V_OK, 5, 1), 9)
        self.assertEqual(check_packet_new(V_OK, 5, 1), 0)
        self.assertEqual(check_packet_new(T_OK, 4, 3), 0)

    def test_short_buffer(self):
        with self.assertRaises(IndexError):
            check_packet_old(bytes([0x01, 0x03]), 2, 1)
        self.assertEqual(check_packet_new(bytes([0x01, 0x03]), 2, 1), 0)

    def test_bad_crc_wrong_addr_wrong_func_rejected(self):
        bad = bytearray(V_OK)
        bad[-1] ^= 0xFF
        self.assertEqual(check_packet_new(bytes(bad), len(bad), 1), 0)
        self.assertEqual(check_packet_new(V_OK, len(V_OK), 2), 0)
        bad_func = bytearray(V_OK)
        bad_func[1] = 0x04
        c = crc16_modbus(bytes(bad_func[:7]))
        bad_func[7] = c & 0xFF
        bad_func[8] = (c >> 8) & 0xFF
        self.assertEqual(check_packet_new(bytes(bad_func), 9, 1), 0)

    def test_garbage_slice_with_bc4_and_valid_crc_still_passes(self):
        # Honest limit: the byte-count gate cannot catch a bc=4 garbage
        # slice with a valid CRC. RXRAW accbad capture must catch it.
        self.assertEqual(int.from_bytes([0x10, 0x9A, 0x10, 0x36], "big"),
                         0x109A1036)
        self.assertEqual(check_packet_new(GARBAGE_SLICE,
                                          len(GARBAGE_SLICE), 1), 9)
        self.assertIn(0x109A1036, GARBAGE_RAWS)


class RxRawAnalyzeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import poll_analyze
        cls.pa = poll_analyze
        garb_hex = GARBAGE_SLICE.hex().upper()
        cls.lines = [
            "RXRAW,rej,1,1,9,1,010304109A1036FFFF,0",
            "RXRAW,rej,3,1,9,2,0103000008C1AABB,3",
            "RXRAW,rej,1,2,5,3,0203040000,1",
            f"RXRAW,accbad,1,278532150,1,{garb_hex},0",
            "RXRAW,garbage,1,2,3",
            "POLL,1,0,1,1000000,1000800,800,750000,278532150,1000",
        ]

    def test_parse_rxraw(self):
        recs = self.pa.parse_rxraw("\n".join(self.lines))
        self.assertEqual(len(recs), 4)
        r0 = recs[0]
        self.assertEqual((r0["kind"], r0["expect_ax"], r0["ax"],
                          r0["len"], r0["count"], r0["dropped"]),
                         ("rej", 1, 1, 9, 1, 0))
        self.assertEqual(r0["hex"], "010304109A1036FFFF")
        r3 = recs[3]
        self.assertEqual((r3["kind"], r3["ax"], r3["raw"], r3["count"]),
                         ("accbad", 1, 278532150, 1))
        self.assertEqual(r3["hex"], GARBAGE_SLICE.hex().upper())

    def test_rxraw_stats(self):
        recs = self.pa.parse_rxraw("\n".join(self.lines))
        st = self.pa.rxraw_stats(recs)
        self.assertEqual(st["rej_by_ax"], {1: 2, 2: 1})
        self.assertEqual(st["bad_by_ax"], {1: 1})
        # `dropped` is cumulative per line: total is the max (3), not
        # the sum over lines (4).
        self.assertEqual(st["dropped_total"], 3)
        self.assertEqual(st["patterns"]["010304109A1036FFFF"], 1)
        self.assertEqual(st["patterns"][GARBAGE_SLICE.hex().upper()], 1)

    def test_poll_garbage_criterion(self):
        recs = self.pa.parse_poll("\n".join(self.lines))
        self.assertEqual(len(recs), 1)
        self.assertIn(recs[0]["raw"], GARBAGE_RAWS)
        self.assertGreater(recs[0]["raw"], 65535)


if __name__ == "__main__":
    unittest.main(verbosity=2)
