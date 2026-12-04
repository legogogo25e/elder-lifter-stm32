#!/usr/bin/env python3
"""Synthetic self-test for analyze_bm.py smoothness metrics.

Smooth constant-velocity trajectory must yield low CV and zero pauses;
a walk-stop trajectory must yield pause_count > 0; a single-sample
encoder spike (1671) must be counted as a removed glitch.
Run: python3 tools/test_analyze_bm_smoothness.py
"""
import json, subprocess, sys, tempfile, os

HERE = os.path.dirname(os.path.abspath(__file__))
ANALYZER = os.path.join(HERE, "analyze_bm.py")


def bm(t, vpos, vtgt=3000, vout=50):
    return (f"BM,{t},{vpos},{vtgt},{vout}.0,{vtgt - vpos}.0,"
            f"1000,1000,0.0,0.0,200,200,0.0,0.0")


def run(positions, spike_at=None):
    lines = []
    for i, p in enumerate(positions):
        v = 1671 if i == spike_at else p
        lines.append(bm(i * 100, v))
    lines.append(f"FinishMotion Encoder Data: ver:{positions[-1]}, hor:1000, tilt:200")
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as f:
        f.write("\n".join(lines) + "\n")
        path = f.name
    out = subprocess.run([sys.executable, ANALYZER, path, "--json"],
                         capture_output=True, text=True, check=True)
    os.unlink(path)
    return json.loads(out.stdout)


def main():
    # smooth: 0 -> 3000 at constant 1000 counts/s
    smooth = list(range(0, 3001, 100))
    r = run(smooth)
    seg = r["smoothness"]["1"]["per_segment"][0]
    assert seg["pause_count"] == 0, seg
    assert seg["vel_cv"] is not None and seg["vel_cv"] < 0.05, seg
    assert seg["jerk_rms"] is not None and seg["jerk_rms"] < 1.0, seg
    print("smooth OK:", seg)

    # walk-stop: move to 1000, hold 600 ms, move to 3000
    walk = list(range(0, 1001, 100)) + [1000] * 6 + list(range(1100, 3001, 100))
    r = run(walk)
    seg = r["smoothness"]["1"]["per_segment"][0]
    assert seg["pause_count"] >= 1, seg
    assert seg["pause_longest_ms"] >= 300, seg
    assert seg["vel_cv"] > 0.2, seg
    print("walk-stop OK:", seg)

    # glitch: single-sample spike to 1671 inside smooth motion
    r = run(smooth, spike_at=15)
    seg = r["smoothness"]["1"]["per_segment"][0]
    assert seg["glitches_removed"] >= 1, seg
    assert seg["pause_count"] == 0, seg
    print("glitch OK:", seg)

    print("ALL PASS")


if __name__ == "__main__":
    main()
