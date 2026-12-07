# Spec: Done-Latch Glitch Fix — Gated Position for Cut / Still / Done / Plan Start

Date: 2026-12-07. Baseline: batch-1 tuning7 control + hybrid SCORE,
firmware score8, SHA-256 `f493399dd57cf83eb53a063277ae0856adf3d0616143017cff48b739781d16e3`.
Evidence: SCORE validation round 6, report
`docs/superpowers/measurements/2026-12-07-score-round6-validation.md`
(TF segments 1233 / 1235 / 1236). Related issue: #4 (V-master following /
look-ahead); the failure is recorded there as open-issues item 19
(down-segment V no-descent). SCORE validation issue #5 is unaffected by
this spec except as noted in §6.

Status: SPEC ONLY. No code is changed by this document. A plan follows
after user review of this spec.

## 1. Problem statement

### 1.1 Observed failure (round 6, run 1, TF segment 1233)

During the down segment of the user panel test trajectory, the V axis
stopped at 8069 and never descended again, while H and T returned
normally and the task layer advanced on H/T look-ahead:

- Target changed 8022 -> 3391 at tick 149006, then 3391 -> 2042 at tick
  149154 (two replans 148 ms apart, task look-ahead advancing twice).
- At both replans the V encoder was reading the known glitch value 1671:
  ticks 149006, 149122, 149154, 149243 (4 consecutive BM samples).
- From tick 149394 the reading returned to the true value 8069 and stayed
  there. Measured in `/tmp/score8_run1.log` (1,878 BM rows): **244 BM rows
  with ver == 8069 and target != 8069, vout == 0.0 in all 244 rows,
  spanning ticks 148793-177129 (28.3 s)**. Interleaved 1671 bursts occur
  inside that span. The final-anchor error was +6191 (V), the run failed
  the frozen oracle.
- V descending works in the same run: in the up phase V descended
  9069 -> 1814 at vout -50. The motor was never given a usable duty in the
  stuck segment (vout 10.0 for two ticks at 149154/149243, then 0.0).
- Motor.c has no protection logic: `Motor_Min_Duty` only raises a
  non-zero PWM up to the per-motor minimum (VER 10 / HOR 15 / TILT 20);
  `pwm == 0` stays 0. The stuck period is therefore a control-layer
  decision, not motor protection.

The same symptom class appeared in round 5 run 3 (home segment, V stuck
at 14015, open-issues item 18) and in all three round-6 runs (item 19).
The round-6 run-1 case is the best-instrumented instance and is the
reference case for this spec.

### 1.2 The five bugs (all verified in `Core/Src/Actuator_Control.c`)

Code references below are to the current HEAD (score8). Line numbers were
re-read on 2026-12-07; the plan must re-confirm them before patching.

**Bug 1 — predictive cut fires on a glitch sample** (`b1_axis_duty`, :549-556).

```c
float rem = x->target_position - x->current_position;
float dir = (b1_dist[i] >= 0) ? 1 : -1;
float rem_along = rem * dir;
if (!b1_cut[i] && (i==0 || v_along<=220) && rem_along <= v_along*coast_t + bias)
    b1_cut[i] = 1;
```

`rem` / `rem_along` use the raw encoder position. In a down move
(`dir = -1`) with the glitch reading 1671 below the target 2042,
`rem_along = (2042 - 1671) * (-1) = -371`. A negative value always
satisfies `rem_along <= v_along*coast_t + bias`, so the cut fires
6,027 counts early, on a single glitched sample. The velocity used in
the same condition (`b1_vel`, :898) IS glitch-rejected (`|dv| >= 600`
is not accepted); the position is not. The two sides of one condition
use different glitch calibers.

**Bug 2 — re-drive test is blind under a glitch** (`b1_axis_duty`, :557).

```c
else if (!b1_redrive[i] && rem_along > x->target_tolerance * ((i==1) ? 2.5f : 1.5f)) { ... re-drive ... }
else { b1_done[i] = 1; }
```

Under the glitch `rem_along = -371`, which is never `> 150` (V tolerance
x 1.5), so the single allowed re-drive never fires and the axis is
marked done. Plain `|rem|` is NOT the fix: if direction comes from the
plan, `|rem|` would drive further into an overshoot; if from
`sign(rem)`, it would reverse. The correct test is a signed undershoot
test on a glitch-rejected position (see §3.4).

**Bug 3 — plan start is sampled from the raw encoder** (`b1_plan`, :533-546).

```c
a[i]->current_position = ReadPositionSensor(a[i]);
b1_start[i] = a[i]->current_position;
b1_dist[i]  = a[i]->target_position - a[i]->current_position;
```

At tick 149154 the plan took `b1_start[0] = 1671`, so `b1_dist[0]` was
computed as 371 instead of 6,027. Segment duration `b1_seg_T`, cruise
duty `b1_cruise_duty[0]`, and the whole progress reference were computed
from a glitch position. The two replans 148 ms apart are themselves a
symptom: a 371-count segment ends almost immediately, so the task layer
advanced again while the encoder was still in the glitch burst.

**Bug 4 — the still counter cannot distinguish "cut" from "stuck"**
(`b1_axis_duty`, :555-558).

```c
if (b1_cut[i]) {
    if (fabsf(x->current_position - b1_last_pos[i]) <= 2) b1_still[i]++;
    else b1_still[i] = 0;
    if (b1_still[i] >= 3) { ... done / re-drive ... }
    return 0;
}
```

Once cut, output is 0 by design, so a lead-screw axis decelerates to
rest in 1-2 ticks and 3 still ticks are guaranteed. In addition, the
constant glitch value 1671 itself looks like "no motion" even while the
axis is moving. The counter therefore declares "done" for a cut that
should have been a settle wait, and it counts glitch samples as stillness.

**Bug 5 — done is terminal, with no re-check after the glitch clears**
(`b1_axis_duty` :550, `ActuatorSystem_Update` :899-900).

```c
if (b1_done[i]) return 0;   /* duty */
if (b1_done[i]) aa[i]->state = SYSTEM_PAUSE;
```

Once `b1_done[i] = 1`, the axis returns 0 forever for the rest of the
segment. There is no re-evaluation of the (filtered) position, no retry,
no fault. This — not the timing of any single decision — is what explains
28+ seconds of zero output with a 6,027-count error. `IsTargetReached`
(:657) also uses raw positions, so a glitched reading can pause an axis
there too; the plan must state whether that path is in scope (see §3.6).

### 1.3 Independent review

Perplexity, 3 rounds, thread
https://www.perplexity.ai/session/c5d876cc-6b77-4e3d-9610-445e8d8fe671
(Pro, private mode, standard Search; rounds 1-2 ran under model "Best"
after a navigation reset, round 3 under Sonnet 5.5; core verdicts did not
change with the model change; a weekly advanced-model quota banner
appeared after round 3). Verdicts: bug 1 confirmed 90%, bug 3 confirmed
90%, bugs 2 / 4 / 5 confirmed 85% (bugs 2 and 4 refined as above).
New hypothesis from the review — root cause is a stale / misaligned
Modbus reply — is UNTESTED (40%) and is NOT treated as fact in this spec.

### 1.4 Measured gate inputs (round-6 run 1, `/tmp/score8_run1.log`)

Measured 2026-12-07 from the 1,878 BM rows, excluding transitions into
or out of a 1671 sample:

- Max legitimate per-tick |ΔV| = **235 counts** (100 ms tick; BM tick gap
  median 100 ms, max 160 ms).
- Max legitimate per-tick |ΔH| = **318 counts**; |ΔT| = **8 counts**.
- 1671 burst lengths in this run: 1-8 samples (longest 8 at tick 100832);
  the failure burst was 4 samples. Historical maximum observed is 9
  samples (~900 ms, round-4 analysis).
- Smallest plausible glitch jump is NOT bounded by 600: when the true
  position is near 1671, the jump into the glitch is small (e.g. true
  ~1900 -> 1671 is ~230 counts, comparable to a legitimate per-tick
  delta). A pure |Δ| gate therefore cannot reject a glitch near 1671;
  the design in §3 must include a consistency rule for that ambiguous
  zone. Do not assume the existing `|dv| >= 600` velocity gate is
  sufficient for position decisions.

## 2. Goals / non-goals

### Goals

1. A glitch burst (1-9 samples, value 1671 or any implausible jump) must
   never cause a spurious cut, a false still count, a false done, or a
   corrupted plan start.
2. After a glitch clears, a falsely-done axis must be recoverable within
   a bounded retry budget; if it genuinely cannot move, the segment must
   end in an explicit HOLD / FAULT state, never in a silent done.
3. The fix must be verifiable by the acceptance criteria in §5 before any
   claim of "fixed".

### Non-goals (frozen)

- **V smoothness first (AGENTS.md §3) is unchanged.** No change may trade
  V delayed start, V pauses, or V speed fluctuation for landing or
  SPREAD. The gated position must not inject steps or delays into the V
  reference: the V profile reference is computed from `b1_start` and
  `progress`, so a gated start is required, but the reference itself must
  remain a smooth function of time.
- **Frozen acceptance oracle unchanged.** Tolerances (V ±100 / H ±30 /
  T ±20), V smoothness gates (start delay ≤300 ms, pauses 0, CV ≤0.15,
  jerk RMS ≤950), settle definition (≤2 counts for ≥500 ms), scoring
  order, and the 10-run screening matrix are unchanged.
- **No tuning-parameter changes.** Cruise speed tables (`b1_v_cruise` /
  `b1_h_cruise` / `b1_t_cruise`), coast times, biases, approach caps,
  per-motor minimum duties, and ramp times are NOT changed by this fix.
  If a parameter turns out to be wrong, that is a separate batch with its
  own evidence.
- **No Task-layer changes.** Look-ahead advancement, repeat logic, and
  the duplicate-WP1 replan behaviour are out of scope. (The 148 ms
  double replan is a trigger, not the defect; the defect is that control
  consumes a glitch during a replan.)
- **No SCORE-statistics changes.** The on-device SCORE block reads raw BM
  history and cleans it at emit with the host-equivalent run-based
  method; that path is untouched. The control fix must not change what
  SCORE sees except through genuinely different motion.
- **No forbidden shortcuts** (per the independent review): plain `|rem|`
  for re-drive; median filter alone; a 300 ms continuity rule alone;
  resetting counters on a rejected sample; auto-resync after N agreeing
  samples; auto-reverse on overshoot; lengthening timers to ride through
  a 900 ms glitch.

## 3. Design

### 3.1 One gated position per axis — the single source of truth

Introduce one gated (glitch-rejected) position per axis, computed once
per Update tick from the raw encoder reading, and use it — and only it —
for every position-dependent control decision: predictive cut, still
counting, done evaluation, plan start / distance, re-drive test, and the
progress-reference error terms in `b1_axis_duty`. Raw position remains
available for BM printing and SCORE history only.

If only one change ships, ship this one: bugs 1-4 all stem from consuming
a raw value in different places.

Gate definition (exact constants to be fixed in the plan from the
measurements in §1.4, not invented here):

- **Slew gate.** A sample is accepted if `|raw - last_good| <= D0`, where
  `D0 = max(1.5 x max legitimate |Δ| per tick, 2 x v_max x dt)` and `dt`
  is the measured tick interval (nominal 100 ms, observed up to 160 ms;
  the gate must use the actual elapsed time, not assume 100 ms). With
  §1.4 numbers, `1.5 x 235 = 352` for V and `2 x 2900 x 0.1 = 580` at
  100% down speed, so `D0` for V is of order 580 counts at full speed
  and must be speed-scaled, not a single constant. The gate must sit well
  below the smallest plausible glitch jump *outside the ambiguous zone*
  (see below).
- **Ambiguous zone.** When the true position is within `D0` of 1671, a
  |Δ| gate cannot distinguish glitch from motion. The design must add a
  consistency rule for this zone (e.g. the sample must also agree with
  the flank / with the extrapolated trajectory from the last two good
  samples, as the host run-based cleaner does), and must define the
  behaviour while the position is inside the zone. The plan must state
  the chosen rule and its false-accept rate on the round-6 logs.
- **Last-good hold.** A rejected sample does not update `last_good`. The
  gated position holds the last good value and its age (in ticks) is
  counted.
- **Age-scaled allowance.** While samples are being rejected, the
  acceptance window widens with age (the axis may legitimately have
  moved during the blind interval), but the widened allowance at 9 ticks
  must still stay below the smallest plausible glitch jump outside the
  ambiguous zone. The plan must give the scaling formula and the 9-tick
  value.
- **N_FAULT.** If no valid sample arrives for `N_FAULT` consecutive ticks
  (plan value ~15 ticks / 1.5 s, to be confirmed in the plan), the axis
  enters FAULT (see §3.5). Rejection is never silent forever.
- **Power-up INIT state.** Motion is locked until N mutually consistent
  samples have been accepted (plan to fix N); the first accepted sample
  after boot is not trusted on its own.
- **Wrap / modular delta.** The plan must determine whether the raw
  encoder value wraps within the operating range (displayed positions
  reach 14733, so multi-turn handling exists somewhere in the chain) and,
  if so, compute the gate delta modularly. If no wrap is possible in
  range, the plan must state that with evidence, not assume it.
- **RAM discipline.** bss is currently 15,496 / 20 KB. The gated layer
  must use small static state only (a few floats / counters per axis);
  no large stack locals (1 KB stack), no heap allocation, no float-printf
  in the control path. bss must be re-checked after the build.

### 3.2 Where each decision consumes the gated position

| Decision | Current code | Required change |
|---|---|---|
| Predictive cut | raw `rem_along` (:553-554) | gated `rem_along`; cut also requires the gated position to be fresh (age <= 2 ticks) — a stale hold must not cut |
| Still counting | raw position vs `b1_last_pos` (:556) | gated position; see §3.3 |
| Done evaluation | raw `rem` (:557) | gated `rem`; done requires `\|rem_filtered\| <= tolerance` |
| Plan start / distance | raw `ReadPositionSensor` (:537) | gated position at plan time; see §3.5 |
| Re-drive test | raw `rem_along` (:557) | signed undershoot test on gated position (§3.4) |
| Progress-reference error | raw `x->current_position` (:566, :569) | gated position, so a glitch cannot inject a step into the duty correction |
| `IsTargetReached` | raw positions (:657-...) | Plan must state in or out of scope with justification; if in scope, it uses the gated position and the same freshness rule |

### 3.3 Still counter gating

- The still counter increments **only on ticks where a non-zero duty was
  commanded** for that axis. Ticks after a cut (duty 0 by design) do not
  count toward "stuck".
- On a rejected (glitch) sample the counter is **frozen, not reset and
  not incremented**: a glitch must neither manufacture stillness nor
  erase genuine stillness.
- A separate post-cut settle path handles "cut, then wait for the axis to
  stop": settle is judged by the frozen settle definition (position
  change <= 2 counts sustained >= 500 ms on the gated position), not by
  the 3-tick still counter. The still counter is a stall detector, not a
  settle detector; the two must not share a counter.
- Genuine-stall timing budget: a genuine stall has delta ~= 0, so the
  slew gate adds almost no detection delay (worst case ~ glitch length +
  normal stall time). The plan must state the resulting worst-case
  stall-detection latency.

### 3.4 Recoverable done, bounded retry, HOLD / FAULT

- `done` is no longer terminal within a segment. A done axis keeps
  evaluating its gated position each tick.
- If a done axis is later found with `|rem_filtered| > tolerance` (i.e.
  it was falsely done, or it drifted out after done — the drift guard
  required by AGENTS.md §8), it re-enters drive with a bounded retry
  budget of **<= 2 re-drives per segment**. Each retry re-opens the cut /
  still logic from a clean state.
- The re-drive test is a **signed undershoot test on the gated
  position**: re-drive only if the gated position is short of the target
  in the planned direction of travel (`rem_along_filtered > tolerance`,
  with `rem_along` computed from the gated position and the plan
  direction). On a genuine overshoot (gated position past the target in
  the direction of travel), the axis must HOLD / FAULT — never
  auto-reverse, never drive further into the overshoot.
- When the retry budget is exhausted and the axis is still out of
  tolerance, the axis enters **HOLD** (output 0, state recorded, segment
  flagged) or **FAULT** (output 0, motion stopped, error printed) as
  defined in the plan. The distinction HOLD vs FAULT (per-axis hold with
  other axes continuing, vs whole-motion fault) is a plan decision, and
  must consider the §3.6 retention question: holding with output 0 is
  only safe if the axis retains position unpowered.
- The retry / HOLD / FAULT transitions must be observable in the BM log
  (a printf line on each transition, same style as existing debug lines)
  so the host verifier can check them; the exact line format is a plan
  decision.

### 3.5 Plan-start jump guard

- `b1_plan` must take its start position from the gated position, not
  from a fresh raw read. If the gated position is stale (age > 2 ticks)
  at plan time, the plan must either wait for a fresh sample (bounded,
  plan to fix the bound) or refuse the plan and flag it — it must not
  plan from a glitch value.
- As an assertion: if the plan-time gated position differs from the
  previous segment's last gated position by more than `D0` (unexplained
  jump between segments), the plan is refused / flagged. This is a
  second line of defence; it is redundant once §3.1 exists, and the plan
  must say so.

### 3.6 Prerequisite: retention / holding-state verification (do first)

Before the fix ships, the retention behaviour with output 0 must be
verified, because the fix makes "output 0 while out of tolerance" more
visible (HOLD / FAULT states) and the review flagged a hazard: if the V
axis is not self-locking, zeroing output lets the load back-drive
(uncontrolled descent).

- Evidence so far: run-1 V held at 8069 for ~28 s with output 0. That
  suggests retention but does NOT prove it (no load is recorded for that
  run, and holding still is not the same as holding under load).
- Required before shipping: a retention / dwell test — V axis at a
  mid-travel position, output forced to 0, position logged for a defined
  dwell (plan to fix duration and positions, e.g. mid-travel and near
  top, empty load first). Pass criterion: gated position change within
  the frozen settle band (<= 2 counts) over the dwell, or a measured
  drift rate that the plan shows is safe.
- If retention fails, the design must include a brake / holding duty for
  HOLD / FAULT states instead of plain output 0. Whether that holding
  duty is in scope for this batch or a follow-up is an open question for
  the user (§7).
- Note: the old code already zeroes output on done, so this fix does not
  introduce the hazard — but it must not ship without the retention
  evidence, because HOLD / FAULT will exercise the zero-output state
  deliberately and repeatedly.

### 3.7 Modbus frame validation and glitch telemetry (secondary)

- Modbus frame validation (CRC / slave-ID / length checks on the encoder
  reply path) attacks the hypothesised root cause (stale / misaligned
  reply, untested, 40%). It is a secondary, diagnostic item: it does not
  fix the latch, and the latch fix must work even if the root cause is
  elsewhere. The plan must state whether frame validation is in the
  change surface for this batch or deferred, and must respect the scope
  rule (Encoder code is a constraint; changes need user approval —
  AGENTS.md §1).
- Glitch telemetry: count rejected samples per axis per segment and
  expose the counts (BM-adjacent debug line or SCORE-adjacent counter;
  exact mechanism is a plan decision). The counts are needed to judge
  whether the glitch rate is changing and whether the gate is firing on
  legitimate motion.

## 4. Change surface

- `Core/Src/Actuator_Control.c` only, plus `Core/Inc/Actuator_Control.h`
  only if a prototype / constant must move there. No Task, Motor,
  Encoder, Panel, BMS, or Debug_Serial changes in this batch. If §3.7
  frame validation is included, that is a separate, explicitly approved
  change surface — the plan must call it out.
- No change to cruise tables, coast times, biases, approach caps,
  per-motor minimums, ramp times, SCORE statistics, BM format, or the
  BUILD line.
- New static state is small per-axis gated-position state only (see
  §3.1 RAM discipline). No new tasks, no new interrupts, no change to
  the 100 ms control tick.

## 5. Acceptance / verification criteria

All criteria must pass before any claim of "fixed". The implementer's
smoke test is not acceptance (AGENTS.md §2).

### L1 — offline replay of round-6 run 1 (required first)

- Replay the run-1 log (`/tmp/score8_run1.log`, TF segment 1233) through
  the new gated-position logic (host-side replica of the device
  algorithm, as was done for the SCORE caliber fixes): both 1671 bursts
  around ticks 149006-149243 are rejected; the plan start for the
  3391 -> 2042 segment is ~8069 (not 1671); the computed distance is
  6,027 (not 371); no cut and no done occurs during the glitch; the axis
  re-drives after the glitch clears.
- The same replay must be run over the full run-1 log and over round-6
  runs 2 and 3: no false cut / false done on any 1671 burst in the logs,
  and no gate firing on legitimate motion (false-reject count = 0 on
  non-glitch samples, verified against the host run-based cleaner as
  reference).

### L2 — glitch-injection tests (on board)

- Inject 1-, 3-, 5-, and 9-sample glitch bursts (value 1671, or a jump
  of the same magnitude) at: cruise, near the cut point, during coast,
  and across a double replan (the 148 ms case). In every case the axis
  must complete the segment within tolerance with no spurious cut/done.
- 10- and 15-sample glitches must end in FAULT (not silent done, not
  unbounded rejection).
- Genuine stall, with and without an overlaid glitch, must FAULT within
  `T_stall + glitch length + 1 tick`, where `T_stall` is the plan's
  stated genuine-stall detection time.
- Negative control: the OLD firmware must reproduce the failure on the
  same injection (done at glitch + 3 ticks, ~28 s zero output) — this
  proves the injection actually exercises the defect.

### L3 — edge cases

- Power-up: no motion before N mutually consistent samples; first
  motion after boot uses a gated start.
- Genuine large displacement (e.g. a load sag > D0, or a manual move):
  must FAULT after N_FAULT, never be silently rejected forever.
- Ambiguous zone: position held near 1671 (within D0) — the consistency
  rule from §3.1 must be exercised and its false-accept rate reported.
- Retention / power-loss: the §3.6 retention test, plus a power-loss
  behaviour note (what the axis does when power is cut mid-motion is
  recorded, not necessarily tested live if unsafe — plan to state the
  method).

### L4 — panel preliminary, then frozen screening acceptance

- Preliminary test first on the user panel test trajectory (50/50,
  stand 10), as required by AGENTS.md §3.
- Then the frozen 10-run screening acceptance (Chi50 x3, panel x3,
  Small-step x2, Chi30 x1, Chi100 x1) by the independent acceptance
  agent, same oracle as the red rerun. No green claim without it.
- Regression guard: V smoothness must not regress vs the round-6
  distribution (whole-trajectory CV 0.126 / 0.338 / 0.127, jerk 241.5 /
  900.4 / 216.9) — the fix must not make V worse while fixing the
  false done. Any regression is a fail, even if the false done is fixed.

## 6. Rollout / sequencing and what stays frozen

1. This spec (user review) -> plan -> implementation -> build -> flash
   -> implementer smoke test (L2 injection subset) -> independent
   acceptance (L4).
2. The SCORE validation gate (3 consecutive zero-mismatch runs, issue
   #5) is independent of this fix and stays as-is; the control fix must
   not change SCORE statistics, and the next SCORE validation round runs
   on the fixed firmware so its control data is representative.
3. The pending user decision from round 6 (SCORE fixes a+b and round 7
   vs issue-19 investigation first) is superseded in part by this spec:
   issue 19 now has a specified fix; the SCORE round-7 decision is
   separate and still open.
4. Frozen items during this batch: the oracle (§2), tuning parameters
   (§2), Task layer (§2), SCORE statistics (§2). Any change to a frozen
   item needs its own user approval and its own spec.

## 7. Open questions for the user

1. **Retention test method.** Is an empty-load dwell test at mid-travel
   (and near top) sufficient as the §3.6 prerequisite, or must it be
   done under load (user weight) before shipping? Under-load retention
   is the real hazard case, but it needs the user present.
2. **HOLD vs FAULT.** When the retry budget is exhausted, should the
   axis HOLD (other axes continue) or should the whole motion FAULT
   (everything stops)? HOLD keeps the session going; FAULT is safer but
   aborts the trajectory. Which is preferred?
3. **Holding duty if retention fails.** If the §3.6 test shows the V
   axis back-drives with output 0, is a holding duty / brake in scope
   for this batch, or should the batch stop at the retention evidence
   and come back for a decision?
4. **Modbus frame validation (§3.7).** Include it in this batch (needs
   Encoder-code scope approval) or defer it as a diagnostic follow-up
   after the latch fix lands?
5. **Glitch-injection method.** The L2 tests need a way to inject
   glitch bursts on the board. Options: (a) a temporary test hook in
   the gated layer (TEMP, removed after testing); (b) a host-side
   replay only, plus natural glitches in the screening runs. Is a
   temporary on-board injection hook acceptable?

## References

- Round-6 report: `docs/superpowers/measurements/2026-12-07-score-round6-validation.md`
  (commits `627adc3`, `51a65e2`); issue #5 comment 7474046744.
- Open-issues index: `docs/superpowers/measurements/2026-12-04-open-issues.md`
  (items 18, 19).
- Batch-1 spec: `docs/superpowers/specs/2026-12-04-batch1-v-master-spec.md`
  (commit `6c19fe6`).
- Hybrid SCORE spec: `docs/superpowers/specs/2026-12-04-hybrid-score-spec.md`.
- Independent review: Perplexity thread
  https://www.perplexity.ai/session/c5d876cc-6b77-4e3d-9610-445e8d8fe671
  (3 rounds; model deviation and quota banner disclosed in §1.3).
- Log evidence: `/tmp/score8_run1.log` (TF segment 1233, 295,398 bytes,
  1,878 BM rows; copy in `~/workspace/score8_run1.log`).
- Project rules: `AGENTS.md` (§1 scope, §2 TDD, §3 frozen oracle, §7
  commit / issue tracking).
