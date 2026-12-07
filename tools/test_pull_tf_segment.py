#!/usr/bin/env python3
"""Tests for tools/pull_tf_segment.py — synthetic envelopes only, no device.

Run:  python3 -m unittest test_pull_tf_segment -v   (from tools/)
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "pull_tf_segment.py")


def make_segment(n_lines=400):
    """Build a fake TF JSON-lines segment; return (bytes, n_bm)."""
    lines = []
    lines.append(json.dumps({"type": "segment_start", "segment": 1246,
                             "boot_id": "boot-1",
                             "started_at": "2026-12-07T15:28:52Z",
                             "uptime_ms": 1000, "wall_time": "2026-12-07T15:28:52Z"}))
    n_bm = 0
    for i in range(n_lines):
        tick = 1000 + i * 100
        bm = (f"BM,{tick},100,1000,5,900.0,200,2000,3,1800.0,"
              f"300,3000,2,2700.0")
        lines.append(json.dumps({"type": "rx", "uptime_ms": 1000 + i * 100,
                                 "wall_time": "2026-12-07T15:28:52Z",
                                 "text": bm + "\n"}))
        n_bm += 1
    lines.append(json.dumps({"type": "rx", "uptime_ms": 1000 + n_lines * 100,
                             "wall_time": "2026-12-07T15:29:00Z",
                             "text": "FinishMotion 100 200 300\n"}))
    return ("\n".join(lines) + "\n").encode("utf-8"), n_bm


def page_envelopes(data, seq, stride=8000):
    """Split data into log.read-style envelopes at fixed stride offsets.

    Mirrors the board: each page holds whole lines only (a page never
    splits a line), so a page starting mid-line begins with a fragment
    and its text length is next_offset - offset.
    """
    envs = []
    off = 0
    size = len(data)
    while off < size:
        end = min(off + 8191, size)
        # back off to the previous newline so the page ends on a line
        if end < size:
            nl = data.rfind(b"\n", off, end)
            if nl != -1:
                end = nl + 1
        text = data[off:end].decode("utf-8")
        envs.append({"ok": True, "seq": seq, "filename": "x.LOG",
                     "offset": off, "next_offset": end, "file_size": size,
                     "eof": end >= size, "text": text})
        off += stride
    return envs


def run_script(args, stdin_text=""):
    p = subprocess.run([sys.executable, SCRIPT] + args,
                       input=stdin_text, capture_output=True, text=True,
                       timeout=60)
    return p.returncode, p.stdout + p.stderr


class PullTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "seg.log")
        self.data, self.n_bm = make_segment()
        self.seq = 1246

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_pull_out_of_order_with_overlap(self):
        envs = page_envelopes(self.data, self.seq)
        self.assertGreater(len(envs), 1)  # must exercise multi-page logic
        # feed in reverse order: driver must assemble by absolute offset
        stdin_text = "\n".join(json.dumps(e) for e in reversed(envs)) + "\n"
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"], stdin_text)
        self.assertEqual(rc, 0, out)
        self.assertIn("verdict: PASS", out)
        self.assertIn(f"BM rows: {self.n_bm}", out)
        with open(self.out, "rb") as f:
            self.assertEqual(f.read(), self.data)

    def test_resume_after_partial_pull(self):
        envs = page_envelopes(self.data, self.seq)
        half = len(envs) // 2
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             "\n".join(json.dumps(e) for e in envs[:half]) + "\n")
        self.assertEqual(rc, 3, out)  # incomplete
        self.assertIn("INCOMPLETE", out)
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             "\n".join(json.dumps(e) for e in envs[half:]) + "\n")
        self.assertEqual(rc, 0, out)
        self.assertIn("verdict: PASS", out)
        with open(self.out, "rb") as f:
            self.assertEqual(f.read(), self.data)

    def test_gap_detected_and_reported(self):
        envs = page_envelopes(self.data, self.seq)
        # drop a middle page: coverage must show a hole, exit 3
        kept = envs[:1] + envs[2:]
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             "\n".join(json.dumps(e) for e in kept) + "\n")
        self.assertEqual(rc, 3, out)
        self.assertIn("INCOMPLETE", out)
        self.assertIn("missing", out)

    def test_mangled_page_text_rejected(self):
        envs = page_envelopes(self.data, self.seq)
        bad = dict(envs[0])
        bad["text"] = bad["text"][:-5] + "XXXXX"  # same length, wrong bytes
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             json.dumps(bad) + "\n")
        # overlap/byte-length checks may pass on a same-length corruption,
        # but the final byte-exact verification must fail (bad JSON line
        # and/or byte count). Either way rc must be non-zero... here the
        # corrupted bytes break a JSON line, so verify fails.
        self.assertNotEqual(rc, 0, out)

    def test_open_segment_refused(self):
        rc, out = run_script(["--seq", "1252", "--out", self.out,
                              "--current-seq", "1252"], "")
        self.assertEqual(rc, 2, out)
        self.assertIn("REFUSED", out)

    def test_verify_only_catches_err_inconsistency(self):
        # err must equal tgt-pos; corrupt one err digit (same length)
        lines = self.data.decode("utf-8").splitlines()
        recs = [json.loads(l) for l in lines]
        for r in recs:
            t = r.get("text", "")
            if t.startswith("BM,"):
                # V: pos 100 tgt 1000 err 900.0 -> change err to 901.0
                r["text"] = t.replace(",900.0,", ",901.0,", 1)
                break
        bad = ("\n".join(json.dumps(r) for r in recs) + "\n").encode("utf-8")
        bad_path = os.path.join(self.tmp.name, "bad2.log")
        with open(bad_path, "wb") as f:
            f.write(bad)
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--verify-only", bad_path,
                              "--expected-bytes", str(len(bad))])
        self.assertEqual(rc, 1, out)
        self.assertIn("verdict: FAIL", out)
        self.assertIn("BM err == tgt-pos: FAIL", out)

    def test_verify_only_catches_nonmonotonic_bm(self):
        lines = self.data.decode("utf-8").splitlines()
        # swap two BM ticks to break monotonicity
        recs = [json.loads(l) for l in lines]
        bm_idx = [i for i, r in enumerate(recs)
                  if r.get("text", "").startswith("BM,")]
        a, b = bm_idx[5], bm_idx[6]
        ta = recs[a]["text"]
        recs[a]["text"] = recs[b]["text"]
        recs[b]["text"] = ta
        bad = ("\n".join(json.dumps(r) for r in recs) + "\n").encode("utf-8")
        bad_path = os.path.join(self.tmp.name, "bad.log")
        with open(bad_path, "wb") as f:
            f.write(bad)
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--verify-only", bad_path,
                              "--expected-bytes", str(len(bad))])
        self.assertEqual(rc, 1, out)
        self.assertIn("verdict: FAIL", out)
        self.assertIn("BM tick monotonic: FAIL", out)

    def test_repair_overwrites_mangled_page(self):
        envs = page_envelopes(self.data, self.seq)
        # feed page 1, then page 2 with same-length corruption at its tail
        # (outside the small overlap with page 1, so the feed-time checks
        # cannot see it — exactly the real-pull failure mode)
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             json.dumps(envs[0]) + "\n")
        self.assertEqual(rc, 3, out)
        bad = dict(envs[1])
        bad["text"] = bad["text"][:-5] + "XXXXX"
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252"],
                             json.dumps(bad) + "\n")
        self.assertEqual(rc, 3, out)  # lands: corruption is past the overlap
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", str(len(self.data)),
                              "--current-seq", "1252", "--repair"],
                             json.dumps(envs[1]) + "\n")
        self.assertIn("REPAIR", out)
        with open(self.out, "rb") as f:
            head = f.read(envs[1]["next_offset"])
        self.assertEqual(head, self.data[:envs[1]["next_offset"]])

    def test_plan_prints_offsets(self):
        rc, out = run_script(["--seq", str(self.seq), "--out", self.out,
                              "--expected-bytes", "669974", "--plan"])
        self.assertEqual(rc, 0, out)
        offs = [int(l) for l in out.splitlines() if l.strip().isdigit()]
        self.assertEqual(offs[0], 0)
        self.assertEqual(len(offs), (669974 + 7999) // 8000)
        self.assertTrue(all(b - a == 8000 for a, b in zip(offs, offs[1:])))


if __name__ == "__main__":
    unittest.main()
