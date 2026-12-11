#!/usr/bin/env python3
"""Settle-definition oracle change test (2026-12-11 22:44 HKT, user
approved, Refs #4; spec Sec.20).

Old (first-dwell): first entry into final +-2 counts sustained
>=500 ms. X-type artifact (4/10 panel-up legs): T slowly passes
through the final band on its way to the 375 intermediate anchor,
dwells >=500 ms in-band, leaves for ~10 s, returns -- first-dwell
captures the pass-through as "settled" ~10 s early.

New (last-entry, frozen oracle from 2026-12-11 22:44 HKT): settle
time is the LAST entry into the final +-2 band that is then
sustained >=500 ms (equivalently: first entry after the last exit
from the band). Historical legs keep both calibres side by side;
the old value stays available as settle_first_dwell for the
dual-calibre report and the on-device SCORE cross-check (device
SCORE still emits first-dwell).
"""
import pathlib, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import panel_score as ps


def rows_of(pos, tick0=0, dt=100):
    return [{"tick": tick0 + i * dt, "pos": [0.0, 0.0, float(p)]}
            for i, p in enumerate(pos)]


# X-type T series (100 ms samples, final 261): creep through the
# 259..263 band for 800 ms, rise to 375, hold, return and settle.
X_POS = ([154, 180, 210, 240, 255]
         + [259, 260, 261, 261, 262, 262, 263, 263, 264]   # in band 800 ms
         + [280, 310, 340, 365, 375, 375, 375, 370, 350, 320, 290]
         + [270, 264, 262, 261, 261, 261, 261, 261, 261, 261])


class SettleLastEntry(unittest.TestCase):
    def test_x_type_pass_through_not_captured(self):
        rows = rows_of(X_POS)
        idx, spos = ps.settle(rows, 0, len(rows) - 1, 2)
        # Last entry: first sample back inside 259..263 after 264 at
        # index 26 (value 262 at index 27); tick 2700 ms.
        self.assertEqual(idx, 27)
        self.assertEqual(rows[idx]["tick"], 2700)
        self.assertEqual(spos, 262)

    def test_first_dwell_preserved_for_dual_calibre(self):
        rows = rows_of(X_POS)
        idx, spos = ps.settle_first_dwell(rows, 0, len(rows) - 1, 2)
        # Old definition captures the pass-through entry (index 5).
        self.assertEqual(idx, 5)
        self.assertEqual(rows[idx]["tick"], 500)

    def test_normal_monotonic_same_both(self):
        pos = [100, 150, 200, 240, 258, 260, 261, 261, 261, 261, 261, 261]
        rows = rows_of(pos)
        self.assertEqual(ps.settle(rows, 0, len(rows) - 1, 2)[0], 5)
        self.assertEqual(ps.settle_first_dwell(rows, 0, len(rows) - 1, 2)[0], 5)

    def test_final_run_under_500ms_unsettled(self):
        # Enters band, leaves, re-enters only 300 ms before window end:
        # last-entry run is not sustained >=500 ms -> no settle, even
        # though the first dwell was sustained.
        pos = [259, 260, 261, 261, 261, 261, 261, 300, 320, 290, 262, 261, 261, 261]
        rows = rows_of(pos)
        self.assertEqual(ps.settle(rows, 0, len(rows) - 1, 2), (None, None))
        self.assertEqual(ps.settle_first_dwell(rows, 0, len(rows) - 1, 2)[0], 0)

    def test_never_leaves_band(self):
        pos = [260, 261, 261, 262, 261, 261, 261, 261]
        rows = rows_of(pos)
        self.assertEqual(ps.settle(rows, 0, len(rows) - 1, 2)[0], 0)


if __name__ == "__main__":
    unittest.main()
