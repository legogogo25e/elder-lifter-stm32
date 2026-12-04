# Batch 1 Spec: V-Master Smooth Profile + Predictive Terminal Cut

Date: 2026-12-04. Baseline: original control, firmware 7bcdfa67, red rerun 0/10
(report docs/superpowers/measurements/2026-12-04-red-baseline-rerun.md).

## Scope

Only `Core/Src/Actuator_Control.c` and `Core/Inc/Actuator_Control.h` change.
Task layer, Motor, Encoder, panel, and BMS code are untouched. BM
instrumentation and BUILD line stay.

## Failure modes addressed (red rerun evidence)

- Whole-trajectory V CV 0.285-0.361 (gate 0.15): per-tick PID output jumps
  make cruise duty unsteady.
- V start delay 396-4302 ms (gate 300 ms): axes start at different ticks
  and soft-start ramps differ per axis.
- H final-anchor landing fails in all 9 completed runs: FinishMotion is
  inside tolerance, then coast adds +436..+651 counts. Tolerance-entry cut
  at cruise speed is the mechanism.
- Stop spread 584-4301 ms (gate 500 ms).
- Chi30 home not reached: H overshoot 393 at 30% speed.

## Design

### Segment plan (at ActuatorSystem_SetTarget)

- Clamp targets to aligned limits (V 14733, H 6023, T 369; lower limits
  unchanged).
- V is always the master. Segment duration T is set by V distance and the
  user speed percentage, using measured V cruise speeds (duty30 780/1100,
  duty50 ~1400/1600, duty100 ~2700/2900 counts/s, up/down). If H or T
  cannot cover its distance within T at its measured cruise speed, extend
  T (decision G1: slow down for steadier sync). V never waits mid-segment.
- All axes start on the same tick. No follower delay.

### V profile

- Trapezoidal reference with smooth ramps: duty ramps over ~300 ms at
  start and before the terminal zone; cruise duty is constant within a
  segment (no per-tick PID correction on V during cruise).
- Intermediate anchors keep pass-through speed: the profile for a segment
  ending at an intermediate waypoint does not decelerate to creep; the
  next SetTarget replans from current velocity without a stop.
- Final anchor: decelerate into the terminal zone, then predictive cut.

### H/T following

- H and T track V progress in the position domain: reference position =
  start + progress * distance, progress from V reference (not measured V,
  so encoder glitches do not inject steps).
- Duty = feedforward from measured duty-speed tables + capped position
  correction (correction limited to +-10 duty, updated at most every
  100 ms) to avoid duty jumps.
- If following error exceeds tolerance while V is in cruise, extend the
  remaining segment time by slowing the V reference rate (bounded), never
  by stopping V.

### Terminal landing (all axes, final anchor only)

- Approach zone: inside 3x tolerance of target, cap approach speed
  (H <= 150 counts/s, V <= 300, T <= 40) by reducing duty to the measured
  low-speed duty (per-motor minimums V10/H15/T20 are the floor).
- Predictive cut: cut power when remaining distance <= v_along * coast_t
  + bias, with coast_t from measured coast data (V up 67+-19, V down
  144+-47 at duty50; H coast re-measured in Task 0 of the plan at the
  capped approach speed). Bias is conservative per decision D1: prefer
  stopping short over overshoot.
- Cut uses the limiter-bypass path (direct CCR zero via existing
  SetActuatorSpeed(0) route) so the position limiter cannot re-drive.
- Stop latch: encoder unchanged for >=3 consecutive fresh samples locks
  the axis done; done axes output 0 for the rest of the segment. No
  post-stop trim pulses (D1). Pre-stop re-drive while still coasting and
  short of tolerance is allowed once per axis.
- Fresh-sample gating: cut and latch decisions use only ticks where the
  encoder value changed or a new sample arrived; single-sample glitch
  values (e.g. 1671) are rejected by a two-sample consistency check.

### Look-ahead interface

- `Actuator_Reach_Look_Ahead_Distance()` keeps its signature; the distance
  becomes progress-based: true when V progress >= 0.9 or all axes are
  within 2x tolerance. Task layer unchanged.

## Acceptance

- Preliminary test: user panel test trajectory (50/50, stand 10) first.
- Then the frozen screening round: Chi50 x3, panel x3, Small-step x2,
  Chi30 x1, Chi100 x1, same oracle as the red rerun.
- Success for batch 1 is measured against the red distribution, not
  absolute green: CV and H landing must move decisively; full green may
  take further batches.
