# Task 0 Measurements — 2026-12-03

Measured on the real machine (empty load) via UART `seg:` triggers and
`BM` logs (TF segment 1147, 11:39–11:46 HKT). Cruise speeds from BM
position deltas (encoder updates every ~150 ms); coast = settled
encoder position minus `FinishMotion` position.

## Duty–speed (cruise, counts/s)

| Axis | duty 30 | duty 50 | duty 70 | duty 95–100 |
|---|---|---|---|---|
| V up | 780 | ~1400 | 2030 | ~2700 |
| V down | ~1100 | ~1600 | 2270 | ~2900 |
| H (both) | ~550* | ~1600–1800 | ~1730 | ~1730 |
| T up | ~20 | ~90 | — | ~100 |
| T down | ~21 | ~50 | — | ~60 |

\* H duty 30 extrapolated: H output includes the ×1.8 boost, so speed
30/50/70/100 map to duty 54/90/100/100; duty 54 measured ≈900.

v30 (terminal creep speed): V 780 up / 1100 down, H ≈550, T ≈20.
V start lag at duty 30 ≈0.6 s before motion (start-threshold behavior).

Max speeds for planning (replace hard-coded 3150/1700/130):
V ≈2700 up / 2900 down, H ≈1750, T ≈100 up / 60 down.

## Coast after cut (counts)

| Axis/dir | Samples | Mean | Spread |
|---|---|---|---|
| V up @50 | +75, +45, +80 | 67 | σ≈19 |
| V down @50 | −145, −190, −97 | 144 | σ≈47 |
| H up @50 | +706 | — | very large |
| H down @50 | −489 | — | very large |
| T @50 | −10, −11 | 10 | small |

Coast time ≈0.3–0.45 s for H at cruise. Final-position σ gates
(V≤33, H≤10, T≤7): T passes, V marginal (down σ≈47), H far outside —
H terminal landing will need the spec's fallback tier (predictive cut
from creep speed plus pulse-sequence landing, exploiting the 150 ms
encoder phase lock visible in BM rows).

## Observations

- Current law fails V-down tolerance too (finals 393/356/389 vs
  500±100) and H-down can jump over the 60-count tolerance window
  between encoder samples and oscillate (H@50 down did not finish).
- Encoder phase lock confirmed: BM positions repeat in a fixed
  3-row pattern (150 ms updates against 100 ms control ticks).
- Some runs overlapped (fixed waits too short for V30-up and T30);
  H duty-30 and coast σ need a targeted re-measure with longer waits
  during tuning (Task 4).

## G1 duration estimate (Chi trajectory, κ=0.85 trapezoid)

| Segment | Binding axis | Estimate |
|---|---|---|
| Home → WP1 | V down / T down | ~6.5 s |
| WP1 → WP2 | H | ~3.5 s |
| WP2 → WP3 | T up | ~3 s |
| WP3 → WP4 | V up | ~2 s |

Up cycle ≈8.5 s vs current ≈10.4 s: synchronization costs no extra
time on this trajectory; followers slow down, the master keeps pace.
