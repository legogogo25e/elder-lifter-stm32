#!/usr/bin/env python3
"""Freshness v3 host tests (spec Sec.55, Refs #4): fine 18-bucket frame
hist (25 ms in 100-350 ms), symmetric bucketed A p95 bound, bin hard
ceiling CLI, firmware wiring. RED before tools/freshness_v3.py and the
firmware fine buckets exist."""
import os, subprocess, sys, tempfile, unittest
sys.path.insert(0, "/home/hatch/workspace/elder-lifter-stm32/github-repo/tools")
import freshness_v3 as fv

REPO = "/home/hatch/workspace/elder-lifter-stm32/github-repo"

class TestFineBuckets(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(fv.HIST_EDGES_MS,
                         [40, 60, 80, 100, 125, 150, 175, 200, 225, 250,
                          275, 300, 325, 350, 400, 500, 750])
        self.assertEqual(len(fv.HIST_BOUNDS_MS), 18)
        self.assertEqual(fv.HIST_BOUNDS_MS[-1], 1000)

    def test_bucket_assignment_boundary_goes_up(self):
        self.assertEqual(fv.hist_bucket_ms(39.9), 0)
        self.assertEqual(fv.hist_bucket_ms(40), 1)      # edge -> upper bucket
        self.assertEqual(fv.hist_bucket_ms(300.99), 12)  # 300-325 bucket
        self.assertEqual(fv.hist_bucket_ms(325), 13)
        self.assertEqual(fv.hist_bucket_ms(749), 16)
        self.assertEqual(fv.hist_bucket_ms(750), 17)
        self.assertEqual(fv.hist_bucket_ms(5000), 17)

    def test_key_zone_width_25ms(self):
        bounds = fv.HIST_BOUNDS_MS
        for lo, hi in zip(bounds, bounds[1:]):
            if 100 <= lo and hi <= 350:
                self.assertEqual(hi - lo, 25, (lo, hi))

    def test_p95_bucket_upper(self):
        hist = [0] * 18
        hist[12] = 96   # 300-325
        hist[15] = 4    # 400-500
        self.assertEqual(fv.hist_p95_bucket(hist), 325)
        hist[12] = 90
        hist[15] = 10
        self.assertEqual(fv.hist_p95_bucket(hist), 500)
        self.assertIsNone(fv.hist_p95_bucket([0] * 18))

class TestSymmetricBound(unittest.TestCase):
    def test_a_intervals_bucketed_same_definition(self):
        # A Chi-like intervals: exact p95 ~301 -> bucket upper 325
        intervals = [70.0] * 90 + [301.0] * 10
        self.assertEqual(fv.bucketed_p95(intervals), 325)
        # B hist with same distribution gives identical statistic
        hist = fv.bucketize(intervals)
        self.assertEqual(fv.hist_p95_bucket(hist), 325)

    def test_v2_replay_chi_passes_and_real_degradation_fails(self):
        # v2: A exact p95 301/301/301, bound was 311, B bucket 500 failed.
        # v3 symmetric: A bucketed 325 x3 -> bound 325+max(10,0)=335.
        a = [{"tick_p95": 104, "tick_max": 162, "bm_gap_max": 162,
              "frame_p95_bucket": [325, 325, 200],
              "age_p95": [295, 269, 169]}] * 3
        b = fv.lock_bounds_v3(a)
        self.assertEqual(b["frame_p95_bound"], [335, 335, 210])
        self.assertLessEqual(325, b["frame_p95_bound"][0])   # B same rhythm
        self.assertGreater(350, b["frame_p95_bound"][0])     # real +49ms fails
        # other bounds unchanged from Sec.53.4
        self.assertEqual(b["tick_p95_bound"], 109)
        self.assertEqual(b["tick_max_bound"], 182)
        self.assertEqual(b["bm_gap_bound"], 212)
        self.assertEqual(b["age_p95_bound"], [305, 279, 179])

    def test_bound_uses_range_when_larger(self):
        a = [{"tick_p95": 101, "tick_max": 163, "bm_gap_max": 163,
              "frame_p95_bucket": [175, 200, 175],
              "age_p95": [293, 268, 167]},
             {"tick_p95": 101, "tick_max": 163, "bm_gap_max": 163,
              "frame_p95_bucket": [150, 200, 175],
              "age_p95": [294, 268, 166]},
             {"tick_p95": 101, "tick_max": 162, "bm_gap_max": 162,
              "frame_p95_bucket": [150, 225, 200],
              "age_p95": [294, 263, 167]}]
        b = fv.lock_bounds_v3(a)
        self.assertEqual(b["frame_p95_bound"][0], 175 + 25)  # range 25 > 10
        self.assertEqual(b["frame_p95_bound"][1], 225 + 25)

class TestBinCeiling(unittest.TestCase):
    def test_bin_ok(self):
        self.assertTrue(fv.bin_ok(129752))
        self.assertFalse(fv.bin_ok(130048))
        self.assertFalse(fv.bin_ok(131000))

    def test_cli_refuses_at_or_over_ceiling(self):
        script = os.path.join(REPO, "tools", "check_bin_ceiling.py")
        with tempfile.TemporaryDirectory() as d:
            ok_bin = os.path.join(d, "ok.bin")
            with open(ok_bin, "wb") as f:
                f.truncate(129752)
            r = subprocess.run([sys.executable, script, ok_bin],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("129752", r.stdout)
            big_bin = os.path.join(d, "big.bin")
            with open(big_bin, "wb") as f:
                f.truncate(130048)
            r = subprocess.run([sys.executable, script, big_bin],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("REFUSE", r.stdout + r.stderr)

class TestFirmwareWiring(unittest.TestCase):
    def test_fine_bucket_wiring_matches_host(self):
        src = open(os.path.join(REPO, "Core/Src/Actuator_Control.c")).read()
        self.assertIn("fr_hist[3][18]", src)
        for edge_us in (40000, 125000, 175000, 225000, 275000, 325000,
                        350000, 400000, 750000):
            self.assertIn(f"{edge_us}u", src)
        self.assertIn("for(j=0;j<18;j++) fr_hist[i][j]=0", src)
        self.assertIn("for(j=0;j<18;j++) printf", src)

if __name__ == "__main__":
    unittest.main()
