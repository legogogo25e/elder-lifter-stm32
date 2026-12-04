# Batch 1 Plan: V-Master Smooth Profile + Predictive Terminal Cut

Spec: docs/superpowers/specs/2026-12-04-batch1-v-master-spec.md.
Baseline firmware 7bcdfa67 (red rerun 0/10). Each task: implement, build,
flash, preliminary test on the user panel test trajectory, report in
Chinese with per-run data, commit with issue reference.

## Task 0: H coast re-measurement at capped approach speed

- Drive H at duty 18/25/30 toward a target, cut power, record coast
  distance from BM (n>=10 per duty/direction, TF log evidence).
- Output: coast_t table for the predictive cut; report file under
  docs/superpowers/measurements/.

## Task 1: Segment planner + same-tick start

- In ActuatorSystem_SetTarget: clamp targets, compute T from V distance
  and speed %, extend T if H/T need longer at measured cruise speeds.
- Store per-axis start, distance, cruise duty from measured tables.
- All axes start on the same Update tick; remove per-axis soft-start
  stagger.
- Preliminary test: panel trajectory; check V start delay <=300 ms in BM.

## Task 2: V smooth profile

- V duty: 300 ms ramp to cruise duty, constant cruise, ramp down into
  terminal zone on final anchor; intermediate anchors keep pass-through
  speed (replan from current duty without stopping).
- Preliminary test: panel trajectory CV and jerk vs red (0.351-0.360 /
  620-741).

## Task 3: H/T progress following

- Reference from V profile progress; duty = feedforward + capped
  correction (+-10, 100 ms update).
- Bounded V-rate slowdown if following error exceeds tolerance in cruise.
- Preliminary test: panel trajectory intermediate-anchor errors and stop
  spread vs red.

## Task 4: Predictive terminal cut + stop latch

- Approach-zone speed caps; predictive cut with Task 0 coast table and
  conservative bias; fresh-sample gating and glitch rejection; done-axis
  latch with zero output; one pre-stop re-drive allowed.
- Preliminary test: panel trajectory H landing (red: +564..+569 up,
  +61 effective down) and Chi30 home reach.

## Task 5: Independent screening acceptance

- Independent acceptance subagent runs the frozen 10-run screening round
  on the batch-1 firmware; report vs red distribution.
- If CV or H landing does not move decisively, stop and review before
  further batches.
