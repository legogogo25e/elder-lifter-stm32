# Baseline Sync Benchmark — 2026-12-03

Current (pre-optimization) synchronization measured on the real machine with
the benchmark firmware (control law unchanged; only the `BM` debug print
added). Raw log: Geek TF segment 1147,
`20261203-112839-00001147.LOG` (2026-12-03 11:31 HKT).

Trajectory (panel user "Chi", waypoint duty 30; panel up/down speed 50):
WP1 (89, 4594, 128) → WP2 (88, 26, 128) → WP3 (863, 23, 336) →
WP4 (4010, 23, 336), ver/hor/tilt counts. One repeat cycle run
(home move + up cycle; user stopped after stand).

## Segment results

| Segment | Arrival ticks (ms) | Spread | Final errors (counts) | Overshoot |
|---|---|---|---|---|
| Home → WP1 | H 107894, V 111399, T 113597 | **5703 ms** | V +88, H −249, T −19 | H +249 past target (coast +226 after cut), V +88 past |
| WP1 → WP2 | H 124519 (only H moves) | — | H +26 | H ran to min position limit (0), stopped by Motor_Position_Limiter |
| WP2 → WP3 | V 126064; T never arrived (advanced by look-ahead at err 48, tick 129718) | ≥3654 ms | V −43 at cut, coasted to +33 past | V coast +76 after cut |
| WP3 → WP4 | T 130619, V 132321 | **1702 ms** | V +79, H +23, T +12 | none |

Segment durations: home 11.1 s, WP1→WP2 2.8 s, WP2→WP3 5.1 s (to
look-ahead advance), WP3→WP4 2.5 s.

## Findings

- Arrival spread is seconds, not milliseconds: 5.7 s (home) and 1.7 s
  (WP3→WP4) against the 500 ms internal line.
- No reverse (rebound) outputs after stops; the failure mode is coast
  overshoot after the tolerance-entry cut: H coasted 226 counts past its
  cut point (final +249 beyond target, tolerance ±30).
- WP1→WP2 horizontal ran at output −90 with no deceleration and was
  stopped by the motor position limiter at 0, not by the control law.
- Tilt is the slowest axis in practice: ~21 counts/s downward at 30%
  duty, ~90 counts/s upward at 50% duty (hard-coded max 130).
- Measured cruise speeds at 50% speed factor: V ≈ 2400 counts/s
  (duty 50), H ≈ 1370 counts/s (duty 57) and ≈ 2500 counts/s (duty 90).
- Intermediate advance uses look-ahead: WP3 advanced with tilt error
  still 48 counts (tolerance ±20).

## Notes

- `BM` rows print stale positions for axes that already stopped
  (`UpdateActuator` no longer runs for them); final positions above are
  from the `FinishMotion` encoder readout.
- One run only; the 30/50/100% × 3-run matrix remains for acceptance
  comparison after optimization.
