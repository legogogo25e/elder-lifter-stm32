#!/usr/bin/env python3
"""a4 start-boost RED replay (spec 2026-12-09).

Baseline evidence: panel preliminary TF seg 1586 (firmware
2bd8e6b0), relay capture full-parse. Static-start segments show
V duty dwelling below the in-situ breakaway band (V+ ~12,
V- ~24-30) for hundreds of ms; first >=3-count displacement at
401 ms (up wp2) and 500 ms (down wp4), frozen gate <=300 ms.

This replay (1) recomputes when the current ramp duty crosses
the breakaway band for those segments, (2) simulates the boost
floor trigger/exit logic on synthetic tick sequences. It exits
non-zero while the C code has no bounded boost (RED), and zero
once the macros/conditions exist and the simulation holds.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "Core/Src/Actuator_Control.c").read_text(encoding="utf-8")

# Baseline static-start duty sequences (BM tick offset ms, |duty|),
# panel TF seg 1586 relay capture.
BASELINE = {
    "up wp2 (dist+132, cruise12)": ([(0, 10), (100, 10), (206, 12),
                                     (301, 12), (401, 12)], 12, 401),
    "down wp4 (dist-5936, cruise~38)": ([(0, 10), (100, 10), (205, 13),
                                         (300, 18), (400, 24),
                                         (500, 30)], 28, 500),
}


def crossing(seq, band):
    for t, d in seq:
        if d >= band:
            return t
    return None


def boost_duty(normal, floor, elapsed_ms, disp_along, age,
               window_ms=600, move_counts=3.0):
    """Mirror of the C condition: floor only while unmoved,
    in-window, gate fresh."""
    if elapsed_ms <= window_ms and disp_along < move_counts and age <= 2:
        return max(normal, floor)
    return normal


def main():
    ok = True
    for name, (seq, band, delay) in BASELINE.items():
        cross = crossing(seq, band)
        print(f"{name}: duty crosses breakaway band {band} at "
              f"{cross} ms, observed first move {delay} ms "
              f"(gate <=300)")
        if delay <= 300:
            print("  UNEXPECTED: baseline within gate")
            ok = False

    # Boost simulation: floor above band from t=0, exit on move,
    # on window expiry, and never in gate blind zone.
    cases = [
        # (normal, floor, elapsed, disp, age, expected)
        (10, 22, 0, 0, 0, 22),      # up wp2 t0: floored
        (12, 22, 300, 0, 0, 22),    # still unmoved: floored
        (12, 22, 300, 3, 0, 12),    # moved: exit to ramp/cruise
        (10, 34, 100, 0, 0, 34),    # down wp4: floored above band
        (30, 34, 700, 0, 0, 30),    # window expired: no boost
        (10, 34, 100, 0, 3, 10),    # blind zone age>2: no boost
        (45, 22, 0, 0, 0, 45),      # cruise above floor: unchanged
    ]
    for normal, floor, el, disp, age, exp in cases:
        got = boost_duty(normal, floor, el, disp, age)
        status = "ok" if got == exp else "MISMATCH"
        if got != exp:
            ok = False
        print(f"boost normal={normal} floor={floor} el={el} "
              f"disp={disp} age={age} -> {got} (exp {exp}) {status}")

    # Short-segment safety: terminal cap applies after boost, so
    # effective duty near target stays cap-limited (down rem150:
    # cap=14+150*0.02=17 < floor 34).
    cap = 14 + 150 * 0.02
    eff = min(boost_duty(15, 34, 0, 0, 0), cap)
    print(f"short down seg rem=150: boost floored then cap -> {eff}")
    if eff != cap:
        ok = False

    for macro in ("CC_A4_POS_DUTY", "CC_A4_NEG_DUTY",
                  "CC_A4_WINDOW_MS", "CC_A4_MOVE_COUNTS"):
        present = macro in SRC
        print(f"C macro {macro}: {'present' if present else 'MISSING'}")
        if not present:
            ok = False

    print("RED" if not ok else "GREEN (replay)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
