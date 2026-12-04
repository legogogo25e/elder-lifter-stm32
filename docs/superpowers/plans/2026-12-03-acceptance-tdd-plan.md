# Elder Lifter acceptance TDD plan — 2026-12-03

## Principle

Test first, then fix. The independent acceptance subagent is the test oracle: it runs the acceptance matrix on the current firmware (red baseline), the implementer changes firmware until the same matrix passes (green), then refactors only with the matrix still green. No fix is claimed from a single trajectory or from implementer-run spot checks alone.

## Anchor error statistics (new acceptance requirement)

For every trajectory and every anchor, record all three sensor positions at anchor arrival:

- Final anchor: STOP errors for V/H/T (target - actual), plus FinishMotion positions.
- Intermediate anchor: errors at Task advance time (look-ahead reach / next segment start) and closest-approach errors during the pass.
- Per trajectory/speed summary: per-axis mean absolute error, max absolute error, RMS error, and fraction of anchors inside tolerance (V ±100, H ±30, T ±20). Smaller is better; report the numbers even when passing.
- Keep existing gates: stop spread <= 500 ms, no post-stop drive/rebound, continuity (no encoder-unchanged >=300 ms while error outside tolerance after motion started; no all-axis stop >300 ms at intermediate anchors).

## Test trajectories

Speed percent denotes V up/down speed; tilt/hor follow V progress (recorded viewpoint). WP3 of Chi is an intermediate pass-through stage; its tilt following error is reported, not hidden.

1. **Chi trajectory** (repeat + seg): (89,4594,128) -> (88,26,128) -> (863,23,336) -> (4010,23,336), speeds 30/50/100.
2. **Siu trajectory** (real, duty 40): (94,6098,185) -> (94,2527,185) -> (3139,2526,305) -> (7882,2524,305), speeds 30/50/100. Note hor 6098 exceeds code max_position 6077; record limiter behavior and error basis.
3. **Moon trajectory** (real, duty 50): (90,6103,109) -> (90,1822,109) -> (4758,1821,300) -> (6314,1820,300), speeds 30/50/100. Note hor 6103 exceeds code max_position 6077.
4. **Reverse Chi**: (4010,23,336) -> (863,23,336) -> (88,26,128) -> (89,4594,128), speeds 30/50/100. Exercises V-down and H-up terminal landing.
5. **Small-step trajectory**: (500,1000,200) -> (1500,2000,260) -> (3000,500,180) -> (500,1000,200), speed 50. Exercises short segments and direction reversals.
6. **Tilt-heavy trajectory**: (200,100,500) -> (2000,100,100) -> (3800,100,500) -> (200,100,500), speed 50. Exercises tilt following and anti-stall.
7. **H-long trajectory**: (100,100,128) -> (100,5500,128) -> (100,100,128), speeds 50/100. Exercises H terminal landing both directions.
8. **User panel trajectory** (added 2026-12-04, panel screenshot): (1878,6086,154) -> (2042,0,224) -> (3391,0,375) -> (8022,0,375) -> (13958,5403,261), stored duty 60/30/30/30/30, stand time 10. Exercises long V rise with H retracted then extended, and high tilt. Notes: hor 6086 exceeds aligned H max 6023 and tilt 375 exceeds aligned T max 369 (physical tilt end ~379); score on effective clamped basis and flag clamps. Per-waypoint duty is stored but unused by Task; acceptance run speed up/down 50/50 (panel setting observed 2026-12-04), stand 10.

## Audited oracle rules (Perplexity design review, 2026-12-03)

Perplexity thread: https://www.perplexity.ai/session/d7f8434d-1da8-4ed9-85e6-f308c1581f57 (Pro, incognito, standard Search, Sonnet 5.5 selected; quota banner after Round 1, serving model beyond UI selection unverifiable).

Resolved from code facts:
- BM schema includes target columns (BM,tick,vpos,vtarget,vout,verr,hpos,htarget,hout,herr,tpos,ttarget,tout,terr); UART stop:1 always works. D4 closed.
- Axis limits: V 0..16223, H 0..6077, T 75..513. D6 closed.
- Limiter: output is blocked beyond max/min position. For commanded targets beyond a limit (Siu/Moon hor 6098/6103), report both commanded-target error and effective (clamped 6077) error; score landing on the effective basis and flag the clamp explicitly. D2 minimal closed.
- WP3 tilt reference: gate on follow-law residual (tilt vs V-progress expectation) and always report literal error vs 336. D1 closed by recorded viewpoint.

Oracle rules adopted:
- Validity first: non-monotonic time, BM row gap >200 ms, truncated log, or missing build ID => INCONCLUSIVE, never PASS.
- Errors are bracketed between adjacent encoder samples (phase-locked 150 ms refresh), not point samples; report bracket width as timing uncertainty.
- SPREAD=0 is suspect: valid only with three BM-derived stop times, >=2 traveled axes, and firmware/BM spread agreement; firmware SPREAD >500 ms is FAIL regardless.
- Statistics: n=5 screening per cell (every run must pass); n=20 certification for critical cells (H-long, repeat final, V-down). Zero failures in n runs bounds the true failure rate only to about 3/n at 95% confidence, so n=5 green is screening evidence, not proof.
- Held-out trajectories (not used during tuning) are included in certification to limit overfitting.
- Before the red baseline, run the oracle self-test on existing failure logs (V -328, pauses, H overshoots) and a static noise-floor block; freeze the oracle afterwards.

## TDD loop

1. **Red**: acceptance subagent runs the matrix on current firmware and returns anchor-error statistics + gate failures.
2. **Green**: implement fixes in `Actuator_Control.c/.h` only (replan state machine, fresh-sample cut gating, V-master following with duty-scaled follower peaks, H/V terminal approach caps with max(linear, quadratic) coast cut, tilt anti-stall, look-ahead by predicted stop). Re-run the same matrix.
3. **Refactor**: only with matrix green; re-run after refactor.
4. Report per batch to the user; do not run long silent tuning stretches.
