# Plan: Done-Latch Glitch Fix — Gated Position, Recoverable Done, FAULT

Spec: `docs/superpowers/specs/2026-12-07-done-latch-glitch-spec.md`
(commit `a26d411`).
Baseline firmware: score8, SHA-256
`f493399dd57cf83eb53a063277ae0856adf3d0616143017cff48b739781d16e3`
(78,360 B, text 77,804, bss 15,496 / 20 KB). Keep its binary
(`~/workspace/elder_sync_v1.bin` and `/tmp/score8.bin` if present) as the
rollback firmware for every phase below.

Related issue: #4 (V-master following / look-ahead); the failure is
open-issues item 19 (down-segment V no-descent). SCORE issue #5 is
separate; this fix touches no SCORE code, but the next SCORE validation
round runs on the fixed firmware (see Phase 4).

Status: PLAN ONLY. No code is changed by this document.

## User decisions baked in (do not re-open)

1. **Retention test: EMPTY LOAD.** No user presence / loaded test is
   required for the §3.6 prerequisite. Loaded retention stays untested
   and is recorded as a limitation in the final report.
2. **Retry exhaustion: FAULT (whole-machine stop), not HOLD.** When the
   bounded retry budget is spent and the axis is still out of tolerance,
   the whole motion stops: all three axes output 0, `current_state =
   SYSTEM_ERROR`, a `FAULT ...` line is printed, the task layer does not
   advance (it advances only on `SYSTEM_FINISH` or look-ahead), and the
   FAULT latches until an explicit `stop:1` (or power cycle). A new
   `seg:` / `run:1` must not move the machine while FAULT is latched.
3. **Retention-fail path: PENDING, gated.** If the Phase 0 retention
   test fails, the batch STOPS at the evidence and reports to the user
   for a decision. Holding duty / brake is NOT implemented in this batch
   without that decision.
4. **Modbus frame validation: DEFERRED.** Not in this batch. It is a
   later diagnostic follow-up (needs Encoder-scope approval, AGENTS.md
   §1). The latch fix must work even if the Modbus root-cause hypothesis
   (untested, 40%) is wrong.
5. **L2 glitch injection: TEMP on-board hook ACCEPTED.** A temporary
   injection hook in the gated layer is allowed, and must be removed
   after testing (Phase 4).

## Fixed constants (from spec §1.4 measurements, not invented)

Measured on round-6 run 1 (`/tmp/score8_run1.log`, TF segment 1233,
1,878 BM rows; tick gap median 100 ms, max 160 ms):

- Max legitimate per-tick |Δ|: V 235, H 318, T 8 counts.
- Cruise speeds (from `b1_*_cruise`): V 780/1400/2700 up,
  1100/1600/2900 down; H 550/900/1700; T 20/35/60 counts/s
  at 30/50/100%.
- Glitch bursts: 1–8 samples in run 1 (longest 8), historical max 9
  samples (~900 ms). Glitch value 1671.

Gate constants, with `dt` = actual measured tick interval in seconds
(never assumed 100 ms):

| Axis | D0(dt) = max(1.5 × max legit \|Δ\|, 2 × v_max × dt) | D0 at dt=0.10 s | D0 at dt=0.16 s |
|---|---|---|---|
| V | max(352, 5800·dt) | 580 | 928 |
| H | max(477, 3400·dt) | 477 | 544 |
| T | max(12, 180·dt) | 18 | 29 |

- **Slew gate.** A sample is accepted iff
  `|raw − last_good| ≤ D0(dt)` (see the two extra rules below).
- **Known-bad-value rule.** Any sample within ±10 counts of 1671 is
  rejected whenever `|last_good − 1671| > 100` (the axis is not
  genuinely near 1671). This is what rejects the observed bursts even
  when the slew gate alone would accept a small jump into 1671.
- **Ambiguous-zone consistency rule.** When `|last_good − 1671| ≤ D0`
  (the axis genuinely is near 1671, so a jump into the glitch is small),
  a sample is accepted only if it also agrees with the flank /
  extrapolation from the last two good samples within one axis
  tolerance (V 100 / H 30 / T 20) — the device-side equivalent of the
  host run-based cleaner. In addition, a run of near-identical values
  (|Δ| ≤ 2) lasting ≥ 3 ticks while a non-zero duty is commanded and
  the expected motion exceeds tolerance is treated as suspect: the
  gated position holds, the still counter freezes (see Phase 2, step 3).
- **Age-scaled allowance.** While samples are being rejected, the
  acceptance window widens with the age of `last_good`:
  `allowance(age) = D0(dt) + v_plan × age × dt`, where `v_plan` is the
  axis's current planned speed (segment distance / `b1_seg_T`) and
  `age` is counted in ticks, **capped at 2 × D0**. At 9 ticks the
  capped allowance is V 1,160 / H 954 / T 36 counts. The cap is
  deliberate: full compensation of 900 ms of blind motion at 100%
  speed (V 2,610 counts) would exceed the smallest plausible glitch
  jump outside the ambiguous zone, so it is not allowed. Consequence,
  stated openly: after a long blind interval at 100% speed, the first
  good sample may still be rejected; recovery then relies on the
  candidate-resync rule below, and if that also fails the axis reaches
  N_FAULT and faults explicitly — never silently.
- **Candidate resync (NOT "N agreeing samples").** While rejecting,
  track a candidate position from the rejected samples. If rejected
  samples form a trajectory-consistent run — each step ≤ D0 from the
  previous candidate, moving in the planned direction, for 3
  consecutive ticks — accept the candidate as the new `last_good`.
  A constant 1671 run fails this rule (zero step, no planned-direction
  motion), so it can never resync onto the glitch. This is distinct
  from the forbidden "auto-resync after N agreeing samples" (spec §2):
  agreement alone is never sufficient; motion consistency is required.
- **N_FAULT = 15 ticks (1.5 s).** No valid sample for 15 consecutive
  ticks → the axis enters FAULT (Phase 2, step 5). Rejection is never
  silent forever.
- **Power-up INIT, N_INIT = 5.** After boot, motion is locked until 5
  mutually consistent samples have been accepted (each within D0 of
  the previous, all within ±2 counts of each other — the axis is
  stationary at boot). The first sample after boot is never trusted
  alone. `b1_plan` before INIT completes must refuse and flag
  (`PLAN REFUSED: no gated start`).
- **Wrap.** The displayed V position reaches 14,733 counts, so the
  raw encoder value is multi-turn somewhere in the chain. Before
  implementation, the implementer must determine from
  `Encoder_Read` / `INVERT_TILT_ENCODER` and the Modbus reply path
  whether the raw value can wrap inside the operating range. If it
  can, gate deltas are computed modularly; if it cannot, the plan
  record must state that with the code evidence (file:line), not an
  assumption. This is a Phase 2, step 0 check; if the answer changes
  the gate arithmetic, the implementer stops and reports before
  writing the gate.

## Phase 0 — Prerequisite: empty-load retention verification (FIRST)

No control code is written before this phase passes or the stop-gate
fires. Uses the CURRENT score8 firmware (no flash needed).

### 0.1 Procedure

1. `log.rotate` to open a fresh TF segment; record segment number.
2. Send `debug:1` and `actuator_debug:1` (separate `serial.write`
   calls, per AGENTS.md §6).
3. Move V to dwell position P1 ≈ 7000 via
   `seg:7000,0,369,50` (H 0, T 369 = home posture, so H/T cannot
   interfere). Wait for FinishMotion, then dwell **60 s** with outputs
   already 0 (stand BM prints every 500 ms — that is the evidence).
4. Repeat at P2 ≈ 14000 (near top) and P3 ≈ 2000 (low), each with a
   60 s dwell. Total ≈ 5 minutes including moves.
5. Extract the segment per AGENTS.md §9 item 8 (merge, verify once:
   bytes == closed_bytes, JSON valid, tick monotonic, BM fields
   complete) to `/tmp/retention_empty.log`.

### 0.2 Pass / fail

- **Pass:** gated-equivalent raw position change ≤ 2 counts over each
  60 s dwell, all three axes (V is the hazard; H/T are recorded with
  the same band). Report the per-position drift table.
- **Marginal (5–20 counts, non-monotonic):** record the drift rate;
  do not pass on the spot — report to the user with the rate and a
  safety reading, and wait for a decision.
- **Fail:** drift > 20 counts in any dwell, or monotonic descent at
  any rate (V falling under gravity is a fail at any magnitude above
  the 2-count band). **STOP-GATE: stop the batch here, file the
  retention evidence (TF segment, drift table) in a measurement report
  and an issue #4 comment, and report to the user. Do NOT implement
  holding duty / brake. Do NOT proceed to Phase 1.** (User decision 3
  is pending-after-test by design.)

### 0.3 Evidence

- TF segment number + file, dwell windows (tick ranges), per-position
  drift table, battery voltage at the time.
- Report: `docs/superpowers/measurements/2026-12-07-retention-empty-load.md`
  (commit + issue #4 comment), regardless of pass or fail.

## Phase 1 — RED: write the failing tests first

No control code changes until the red tests below demonstrably fail
on the current score8 build. All harness code is host-side (Python,
under `tools/`); it does not ship on the device.

### 1.1 L1 — offline replay harness (RED first)

**Harness:** `tools/replay_gated.py` + `tools/test_replay_gated.py`.

- The harness parses BM rows from a TF log and feeds the raw V/H/T
  positions through a Python replica of the device decision logic
  (host-side replica of the device algorithm, as was done for the
  SCORE caliber fixes). Two logic modules:
  (a) `logic_old` — a faithful replica of the CURRENT code
  (`b1_plan` :533–546, `b1_axis_duty` :549–575, `IsTargetReached`
  :657, `ActuatorSystem_Update` :898–900), consuming raw positions;
  (b) `logic_new` — the same structure consuming the gated position
  defined above (written in Phase 1 as the executable form of spec
  §3; it is the test oracle for the C implementation in Phase 2 —
  the C code must match it, and any divergence found later is a bug
  in one of the two, to be resolved before flashing).
- The harness replays the segment-plan boundaries from the log's
  `set target` lines, so replan timing (including the 148 ms double
  replan) is reproduced exactly.

**RED assertions (must FAIL on `logic_old`, PASS on `logic_new`):**

| # | Assertion | Source |
|---|---|---|
| R1 | Both 1671 bursts around ticks 149006–149243 are rejected by the gate (rejected-sample count = 8 in that window; 0 accepted) | run 1, TF 1233 |
| R2 | Plan start for the 3391 → 2042 segment is ~8069 (within ±10 of the pre-burst last-good), NOT 1671 | run 1 |
| R3 | Computed segment distance is 6,027 (not 371) | run 1 |
| R4 | No cut and no done occurs during the glitch window (ticks 149006–149394) | run 1 |
| R5 | The axis re-drives after the glitch clears (non-zero V duty within 3 ticks of the first accepted post-glitch sample) and reaches the 2042 target within tolerance in the replay | run 1 |
| R6 | Over the FULL run-1 log: zero false cuts / false dones on any 1671 burst | run 1, 1,878 BM rows |
| R7 | Same as R6 over round-6 runs 2 and 3 (`/tmp/score8_run2.log`, `/tmp/score8_run3.log`) | TF 1235 / 1236 |
| R8 | False-reject count = 0 on non-glitch samples, checked against the host run-based cleaner as reference (spec §5 L1) | runs 1–3 |
| R9 | Ambiguous-zone rule: report its false-accept rate on the three logs (number of 1671 samples accepted while the true position was within D0 of 1671). **Gate: if false-accept > 0 on any log, STOP — revise the constants / consistency rule and re-run Phase 1. Do not proceed to Phase 2.** | runs 1–3 |

**RED proof:** run the harness with `logic_old` first. It must
reproduce the observed failure: done at glitch + 3 ticks, plan start
1671, V stuck with vout 0. Save the output as
`/tmp/glitch_l1_red_old.json` (expected: R1–R5 fail). If `logic_old`
does NOT reproduce the failure, the replica is wrong — fix the replica,
do not proceed. Then run with `logic_new`: all of R1–R9 must pass
(save `/tmp/glitch_l1_green_new.json`). Only then is Phase 1 complete.

### 1.2 L2 — on-board injection test cases (specified now, run in Phase 3)

The hook is implemented in Phase 2, step 6, but the cases are fixed
here so the implementation cannot be tuned to the tests.

**Hook contract (TEMP, see Phase 2 step 6):** UART command
`glitch:<axis>,<count>,<value>` (e.g. `glitch:0,5,1671` = V axis,
5 ticks, value 1671). While armed, the gated layer's raw input for
that axis is replaced by `<value>` for `<count>` Update ticks, then
the hook auto-disarms. `glitch:off` disarms immediately. The hook is
only active while a segment is running; it never arms across a
replan boundary set by the task layer unless the case requires it
(case I4 arms across the double replan explicitly). Hook state is
printed on arm/disarm (`GLITCH ARM ...` / `GLITCH OFF ...`).

**Cases (V axis is primary; H/T get spot checks):**

| Case | Burst | Injection point | Pass criterion |
|---|---|---|---|
| I1 | 1 sample | V cruise, mid-segment (panel up WP3→WP4) | Segment completes, final V error within ±100, no spurious cut/done (no `CUT`/`DONE` transition line during the burst) |
| I2 | 3 samples | V cruise | As I1 |
| I3 | 5 samples | V cruise | As I1 |
| I4 | 4 samples | Across a double replan (drive the task layer to replan twice within ~150 ms while the burst is active — reproduces ticks 149006/149154) | Plan start ≈ pre-burst position (within ±10), distance correct, no cut/done during burst, segment completes in tolerance |
| I5 | 5 samples | Near the cut point (V within 300 counts of target, moving) | Cut fires only on the true position (after the burst clears), final error within tolerance |
| I6 | 5 samples | During coast (just after a genuine cut) | No false still/done; settle judged on the gated position after the burst |
| I7 | 9 samples | V cruise | As I1 (longest observed burst) |
| I8 | 10 samples | V cruise | **RECOVERS (amended 2026-12-08, user decision):** no FAULT; axis re-drives after the burst clears and segment completes within tolerance (final V error within ±100), no spurious cut/done during the burst |
| I9 | 15 samples | V cruise | Ends in FAULT (SYSTEM_ERROR, all outputs 0, `FAULT ...` line), NOT silent done, NOT unbounded rejection; FAULT within N_FAULT + 1 tick of burst end |
| I10 | genuine stall, no glitch | V mid-segment (physically block the axis or command against the tilt 379 end-stop equivalent for V — method: drive V into its top mechanical end at 14,833 with a target above it; implementer to confirm the safe method in the step report) | FAULT within 9 ticks (900 ms) of the stall onset — 3 ticks still verdict + 2 × 3 ticks retry verification (see timing budget below) |
| I11 | genuine stall + 5-sample glitch overlaid | V mid-segment | FAULT within 9 ticks + glitch length + 1 tick |
| I12 | 5-sample burst, H axis, cruise | Segment completes, H error within ±30 | |
| I13 | 5-sample burst, T axis, cruise | Segment completes, T error within ±20 | |
| I14 | 3-sample burst, V down segment | Segment completes in tolerance (down direction is the observed failure direction) | |

**Amendment 2026-12-08 — I8 expected outcome changed by user decision.**
The offline oracle (Phase 1 `logic_new` replay) shows a 10-sample
burst recovers: max gate age 12 < N_FAULT 15, so the age-scaled
allowance + candidate resync ride through the burst and the axis
re-drives. The frozen plan assumed 10 samples would fault; that
assumption was wrong. I8 now expects RECOVERY (no FAULT, segment
completes in tolerance). I9 (15 samples) still expects FAULT,
unchanged — 15 rejected ticks reach N_FAULT. Rationale: N_FAULT=15
+ allowance + resync are designed to ride through bursts up to
~12 ticks; historical max observed burst is 9 samples. (User decision
2026-12-08 ~15:24 HKT, "改 I8：10 个样本毛刺预期恢复". Refs #4.)

**Timing budget.** Genuine-stall detection: still verdict after 3
ticks of commanded non-zero duty with gated |Δ| ≤ 2 counts, so
T_stall = 300 ms (first still verdict). Retry budget ≤ 2 re-drives
per segment, each re-verified over 3 ticks, so worst case
stall → FAULT = 3 + 3 + 3 = 9 ticks (900 ms). L2 pass windows use
T_stall = 300 ms for the first still verdict and 900 ms for the
FAULT verdict; the I10/I11 criteria above are the FAULT verdicts
(9 ticks, and 9 ticks + glitch length + 1 tick respectively).

**Negative control (RED proof on board):** before flashing the fix,
run cases I4 and I7 on the CURRENT score8 firmware with the hook
back-ported as a TEMP-only build (hook + no fix; one commit, marked
TEMP, discarded after). It must reproduce the failure: done at
glitch + 3 ticks and V output 0 for the rest of the segment
(≈28 s zero output in the run-1 reference: 244 BM rows / 28.3 s,
ticks 148793–177129 — NOT 516 rows / 39 s). If the old firmware
does NOT reproduce it, the injection does not exercise the defect —
fix the injection, do not proceed.

**Recording:** each case runs in its own TF segment (`log.rotate`
before the case); per-case result (pass/fail + the deciding lines)
is recorded in `/tmp/glitch_l2_run<N>.log` + a results table in the
Phase 3 report. Estimated on-board runs: 14 cases + 2 negative
controls = 16 runs.

### 1.3 L3 — edge cases (specified now, run in Phase 3)

| Case | Method | Pass criterion |
|---|---|---|
| E1 power-up INIT | Reboot the board, send motion commands immediately (before 5 consistent samples) | No motion before INIT completes; first motion after boot uses a gated start (plan start within ±10 of the settled encoder value) |
| E2 genuine large displacement | Manually move an axis by hand (power off, move V by > D0, power on) — or drive V into its top end-stop | FAULT after N_FAULT (15 ticks), never silently rejected forever; no motion commanded on the displaced reading |
| E3 ambiguous zone | Hold V near 1671 (drive to ~1671, dwell) and inject 3-sample 1671 bursts | Consistency rule fires; false-accept count reported (must be 0 for the burst to be rejected; if a burst is accepted, record it as a failed case and stop) |
| E4 wrap check | Code inspection + a targeted move across the full V range | Written verdict (modular vs linear delta) with file:line evidence, filed before Phase 2 step 1 |
| E5 retention / power-loss note | Record what the axes do on power cut mid-motion (observed, not necessarily live-tested if unsafe — method stated in the Phase 3 report; if live-tested, empty load only) | Behaviour recorded; no uncontrolled descent beyond the Phase 0 drift band |

### 1.4 Phase 1 exit gate

Phase 1 is done only when: (a) the RED proof exists
(`/tmp/glitch_l1_red_old.json` + the two on-board negative controls
in §1.2 — the on-board controls may run at the start of Phase 3
before the fix is flashed, but their CASES are frozen here and must
not be changed after seeing the fix); (b) `logic_new` passes R1–R9
on all three round-6 logs; (c) the ambiguous-zone false-accept rate
is 0. No control code has changed at this point (verify with
`git status` / `git diff --stat` = harness files only).

## Phase 2 — GREEN: implement spec §3 in Actuator_Control.c/.h only

Change surface: `Core/Src/Actuator_Control.c` only, plus
`Core/Inc/Actuator_Control.h` only if a prototype / constant must
move there. No Task, Motor, Encoder, Panel, BMS, or Debug_Serial
changes — EXCEPT the TEMP injection-hook command (step 6), which is
a `Debug_Serial.c` extension under the existing UART-trigger
authorization and is removed in Phase 4. Modbus validation is OUT
(user decision 4). No change to cruise tables, coast times, biases,
approach caps, per-motor minimums, ramp times, SCORE statistics, BM
format, or the BUILD line.

### Step 0 — wrap verdict (E4) and line re-confirmation

- Re-read the current line numbers for `b1_plan` (:533–546),
  `b1_axis_duty` (:549–575), `IsTargetReached` (:657),
  `ActuatorSystem_Update` (:898–900) — spec §1.2 numbers were
  verified 2026-12-07 but must be re-confirmed before patching.
- Deliver the E4 wrap verdict with evidence. If the raw value can
  wrap in range, gate deltas become modular; if the verdict changes
  the gate arithmetic, stop and report before writing the gate.

### Step 1 — gated-position layer (spec §3.1)

- Add per-axis static state only: `last_good[3]` (float),
  `gate_age[3]` (uint8_t), `gate_reject_count[3]` (uint16_t, telemetry),
  `init_done` (uint8_t + sample counter). No heap, no large stack
  locals, no float-printf in the control path.
- Implement `gated_position(i, raw, dt_ms)` per the constants above:
  slew gate + known-bad-value rule + ambiguous-zone consistency rule
  + age-scaled allowance (capped at 2 × D0) + candidate resync +
  N_FAULT counting + INIT gating. The function returns the gated
  position and a freshness flag (age in ticks).
- Verification after this step: build; record text/bss (bss budget:
  15,496 + new state ≈ +60 B; hard ceiling 17,000 B — if bss exceeds
  it, stop and report, do not trade heap margin for state). No flash
  yet.

### Step 2 — consume the gated position everywhere (spec §3.2)

- `b1_plan`: start/distance from the gated position; refuse the plan
  (print `PLAN REFUSED: stale gated start`, do not move) if the gated
  position is stale (age > 2 ticks) at plan time; assert the
  plan-start jump guard (differs from the previous segment's last
  gated position by > D0 → refuse / flag).
- `b1_axis_duty`: cut, still, done, re-drive, and the
  progress-reference error terms all use the gated position. Cut
  additionally requires gated freshness (age ≤ 2 ticks).
- `IsTargetReached`: **IN SCOPE, minimal change.** It uses raw
  positions today (:657) and can pause an axis on a glitch reading
  past the target, and its "all outputs 0 → FinishMotion" clause can
  fire while an axis is merely cut. Change it to use the gated
  position with the same freshness rule, and require that all three
  axes be done-via-gated-tolerance (not merely output-0) before
  returning true; the all-outputs-0 clause is removed while any axis
  is in FAULT or in a retry. Justification: without this, the gated
  layer can be bypassed at the segment-close path.
- `ActuatorSystem_Update`: the per-tick position read feeds the gated
  layer; `b1_vel` keeps its existing |dv| ≥ 600 rejection (unchanged);
  BM printing and SCORE history keep raw positions (unchanged).
- Verification: build + sizes; `logic_new` harness (Phase 1) must
  agree with the C code's decisions on the replay — any divergence is
  a bug in one of the two, resolved before flashing.

### Step 3 — still counter gating (spec §3.3)

- The still counter increments ONLY on ticks where a non-zero duty was
  commanded for that axis. Cut ticks (duty 0 by design) do not count.
- On a rejected sample the counter is FROZEN (not reset, not
  incremented).
- Separate the post-cut settle path: settle is judged by the frozen
  settle definition (gated position change ≤ 2 counts sustained
  ≥ 500 ms), not by the 3-tick still counter. The still counter is a
  stall detector only.
- Verification: build + sizes; L1 replay R6 (no false still during
  cut/coast) must hold in the harness.

### Step 4 — recoverable done, bounded retry, signed re-drive (spec §3.4)

- `done` is no longer terminal: a done axis keeps evaluating its
  gated position each tick. If `|rem_filtered| > tolerance` it
  re-enters drive, budget ≤ 2 re-drives per segment; each retry
  re-opens cut/still from a clean state.
- Re-drive test = signed undershoot on the gated position
  (`rem_along_filtered > tolerance`, plan direction). On genuine
  overshoot (gated position past target in the direction of travel):
  no re-drive, no auto-reverse — go to FAULT (step 5).
- Add a transition printf on every done / re-drive / retry-exhausted
  transition (same style as existing debug lines), e.g.
  `GLITCH DONE ...`, `GLITCH REDRIVE ...`, `GLITCH RETRY-EXHAUSTED ...`
  — exact format fixed by the implementer and recorded in the step
  report so the host verifier can grep it.
- Verification: build + sizes; harness R5 (re-drive after glitch
  clears) must pass.

### Step 5 — FAULT terminal state (user decision 2)

- On retry exhaustion with the axis still out of tolerance, or on
  N_FAULT (15 ticks with no valid sample), or on genuine overshoot:
  set all three axes' outputs to 0, set each axis state to
  `SYSTEM_PAUSE`, set `current_state = SYSTEM_ERROR`, print
  `FAULT <axis> <reason> <rem_filtered> <tick>`, and latch.
  Clearing: only `stop:1` (or power cycle) clears FAULT; a new
  `SetTarget` / `SetTarget_withoutInit` / `run:1` while latched
  prints `REFUSED: fault latched` and does not move. The implementer
  must confirm the clearing path in `Task_Move_Stop` / `stop:1`
  handling and record it; the acceptance test verifies that `run:1`
  does not advance after FAULT.
- Note the interaction with the old `IsTargetReached` all-outputs-0
  clause: that clause is removed while any axis is in FAULT or retry
  (step 2), so a FAULT can never be mistaken for a finish.
- Verification: build + sizes; harness cases I9/I10/I11 logic
  (FAULT verdicts) and I8 logic (recovery verdict, amended
  2026-12-08) must pass in the Python replica before flashing.

### Step 6 — TEMP injection hook (user decision 5)

- Add the `glitch:<axis>,<count>,<value>` UART command
  (`Debug_Serial.c`, TEMP) driving a small static hook struct in
  `Actuator_Control.c`. While armed, the gated layer's raw input for
  that axis is replaced by `<value>` for `<count>` Update ticks, then
  auto-disarms. `glitch:off` disarms. Arm/disarm print
  `GLITCH ARM ...` / `GLITCH OFF ...`.
- The hook replaces the RAW input (before the gate), never the gated
  output — that is what makes the test faithful: the gate must reject
  the injected value on its own merits.
- Commit this step separately, message marked TEMP with the removal
  method ("removed in Phase 4, commit …"). The hook build is a TEST
  build, never the shipping candidate.

### Step 7 — build, flash, smoke

- Build per AGENTS.md §6 (`Debug/`, explicit `make all`,
  `arm-none-eabi-objcopy -O binary`, record SHA-256). Record text /
  bss / stack: bss ceiling 17,000 B; `sc_emit`-style stack locals are
  forbidden (1 KB stack discipline, AGENTS.md §8 history).
- Flash per AGENTS.md §6 (Geek `homelink-6dec20`:
  `swd.connect` → `stm32.flash_file` with `workspace/...` path +
  sha256 → poll `stm32.flash_status` to done → `swd.disconnect`).
  After reset, re-send `debug:1` and `actuator_debug:1` as separate
  `serial.write` calls.
- Smoke test (implementer only, not acceptance): `debug:1` responds,
  no assert, `BUILD elder-batch1-vmaster` line; one short `seg:`
  move completes with no FAULT and no unexpected transition lines.
  If the smoke test fails, stop and report — do not proceed to
  Phase 3.

### Phase 2 sequencing and commit hygiene

- One commit per step (0–7), each with an annotated message (change,
  evidence basis, `Refs #4`) and an issue #4 progress comment, per
  AGENTS.md §7. Push after each step and read back for remote-diff
  verification (SYNC_OK). Steps 1–5 are the shipping code; step 6 is
  the TEMP hook; step 7 is flash + smoke (no code commit, but the
  firmware SHA-256 is recorded in the issue #4 comment).
- **Frozen during Phase 2:** cruise tables, coast times, biases,
  approach caps, per-motor minimums, ramp times, Task layer, SCORE
  statistics. If any step needs a frozen item changed, stop and report
  — that is a separate batch.
- Rollback at any step: reflash the score8 rollback firmware
  (`f493399d…`), verify with `debug:1` + a short `seg:` smoke, and
  report which step failed and why.

## Phase 3 — GREEN verification

### 3.1 L1 re-run (host, no board)

- Re-run `tools/replay_gated.py` against the flashed firmware's
  recorded decisions — the C code must match `logic_new` on R1–R9.
  Any divergence stops the phase.

### 3.2 L2 on-board injection (TEMP hook build)

- Run the two negative controls FIRST on the TEMP-hook-only
  back-port build of score8 (hook + no fix): cases I4 and I7 must
  reproduce done at glitch + 3 ticks and V output 0 for the rest of
  the segment. Then flash the fixed firmware and run cases I1–I14.
- Each case in its own TF segment (`log.rotate` first); extract per
  AGENTS.md §9 item 8. Per-case pass/fail table in the report.
- **Exit gate:** all of I1–I7, I10–I14 pass; I8 recovers as
  specified (amended 2026-12-08); I9 ends in FAULT as specified.
  Any failure stops the phase — fix the code (new commit,
  re-run the failing cases plus the previously passing ones), do not
  proceed to L4.

### 3.3 L3 edge cases

- Run E1–E5 per §1.3. E4's verdict was already filed in Phase 2
  step 0; E5's method is stated in the report.
- **Exit gate:** E1, E2, E3 pass (false-accept 0 in E3); E5 recorded.

### 3.4 L4 — panel preliminary, then frozen screening acceptance

- Preliminary test FIRST on the user panel test trajectory (50/50,
  stand 10), per AGENTS.md §3. Report per-run data (same format as
  the round-6 report).
- Then the frozen 10-run screening acceptance (Chi50 ×3, panel ×3,
  Small-step ×2, Chi30 ×1, Chi100 ×1) by the **independent
  acceptance agent** (AGENTS.md §4: tests only, no code/flash/commit,
  no fix suggestions). Same oracle as the red rerun; report vs the
  red distribution and vs round 6.
- **V-smoothness non-regression guard (spec §5 L4):** whole-trajectory
  CV / jerk must not regress vs the round-6 distribution (CV 0.126 /
  0.338 / 0.127; jerk 241.5 / 900.4 / 216.9). Any regression is a
  FAIL even if the false done is fixed.
- **No green claim without the independent acceptance.** The
  implementer's L2/L3 passes and the panel preliminary are smoke /
  screening signals only (AGENTS.md §2).

### 3.5 Phase 3 report

- File: `docs/superpowers/measurements/2026-12-07-done-latch-glitch-verification.md`
  (commit + issue #4 comment). Contents, in Chinese, with per-run
  data lists: retention result (from Phase 0), L1 tables (R1–R9 per
  log), L2 per-case table with TF segments, L3 table, L4 panel +
  screening tables vs red / round-6 baselines, V-smoothness guard
  verdict, and any deviations with their evidence. Unparsed items
  marked as spot-check / unmeasured (AGENTS.md §5).

## Phase 4 — TEMP hook removal, close-out, SCORE relationship

### 4.1 Hook removal

- Remove the `glitch:` command and the hook struct entirely (not
  `#ifdef`d out — deleted). Dedicated commit, message stating the
  removal and referencing the TEMP commit it reverses.
- Rebuild, record the new SHA-256, reflash per AGENTS.md §6.

### 4.2 Re-verification after removal (exact scope)

Removal must not silently change control behaviour, so re-verify:
(a) build sizes (text/bss — bss must drop back by the hook's static
state; record both builds' sizes side by side);
(b) L1 replay R1–R9 re-run against the final binary's recorded
decisions (host harness, no board);
(c) one panel preliminary run (fresh TF segment) confirming no FAULT,
no spurious cut/done, and V smoothness within the round-6 band;
(d) `glitch:` command confirmed absent (sending it prints nothing /
is refused — record the observed response).
If any of (a)–(d) fails, stop and report; do not ship the
hook-removed build on the assumption that "removal cannot break
anything".

### 4.3 Close-out

- Final firmware SHA-256 recorded in an issue #4 comment, with the
  Phase 3 report link and the removal commit.
- The score8 rollback binary remains on file; the new shipping binary
  is saved as `/tmp/glitch_fix_final.bin` with its SHA-256 recorded.
- Open-issues index (`docs/superpowers/measurements/2026-12-04-open-issues.md`):
  update item 19 (down-segment V no-descent) with the fix commit and
  the verification outcome; item 18 (home-segment V no-descent) stays
  open unless the Phase 3 evidence shows the same fix resolves it —
  do not close it on assumption.
- **SCORE relationship:** no SCORE code changed in this batch. The
  next SCORE validation round (round 7, issue #5) runs on the fixed
  firmware so its control data is representative; leave a short note
  on issue #5 saying the control baseline has changed (fix commit +
  firmware SHA) and that round-7 mismatch counts are not comparable
  to round 6 without noting the firmware change. Do not re-run or
  re-score old SCORE rounds.

## Sequencing, dependencies, estimates

```
Phase 0 retention (no code) ──pass──▶ Phase 1 RED (harness + cases)
        │ fail → STOP, report to user (decision 3)
        ▼
Phase 1 RED ──R1–R9 green on logic_new──▶ Phase 2 GREEN (steps 0–7)
        │ R9 false-accept > 0 → revise constants, stay in Phase 1
        ▼
Phase 2 ──build/flash/smoke──▶ Phase 3 GREEN verification
        │ L2/L3 fail → fix, re-run affected cases
        ▼
Phase 3 ──L4 independent acceptance──▶ Phase 4 hook removal + re-verify + close-out
```

Estimated test counts: Phase 0: 3 dwells. Phase 1: 9 replay
assertions × 3 logs + 14 injection cases + 5 edge cases specified.
Phase 3 on-board: 2 negative controls + 14 injection cases + 5 edge
cases + 3 panel preliminary runs + 10 screening runs ≈ 34 runs.
Board time is dominated by TF extraction (~8 KB reads, AGENTS.md
§9 item 8) and the 10-run screening matrix, as in previous rounds;
no new time estimate is claimed — the implementer reports actual
times per run in the Phase 3 report.

## Evidence files to keep

- `tools/replay_gated.py`, `tools/test_replay_gated.py`
  (harness + assertions; committed).
- `/tmp/glitch_l1_red_old.json`, `/tmp/glitch_l1_green_new.json`
  (L1 RED proof and `logic_new` pass record).
- `/tmp/retention_empty.log` + report
  `docs/superpowers/measurements/2026-12-07-retention-empty-load.md`.
- `/tmp/glitch_l2_run<N>.log` (per injection case, one TF segment
  each) + negative-control logs.
- `/tmp/glitch_fix_final.bin` (+ SHA-256 record).
- `docs/superpowers/measurements/2026-12-07-done-latch-glitch-verification.md`
  (Phase 3 report).
- This plan: `docs/superpowers/plans/2026-12-07-done-latch-glitch-plan.md`.

## Rollback plan per phase

| Phase | Rollback |
|---|---|
| 0 | None needed (no code changed). If the board misbehaves during dwells, `stop:1` and report. |
| 1 | Harness files only — `git revert` the harness commit(s). No firmware touched. |
| 2 | Reflash score8 (`f493399d…`), smoke-test with `debug:1` + short `seg:`, report the failed step. Each step is its own commit, so a single step can also be reverted individually. |
| 3 | Reflash score8; the failing L2/L3/L4 evidence stays on file as the regression record. Do not delete failing logs. |
| 4 | Reflash the pre-removal fixed build (its SHA-256 is recorded in the Phase 3 report) and report the removal regression; the hook-removed build does not ship. |

## Decisions needed from the user

Only one item is genuinely pending, and only after its test:

1. **Retention-fail path (spec §7 Q3, user decision 3).** If Phase 0
   fails (or is marginal at 5–20 counts), the batch stops and the user
   decides whether holding duty / brake enters this batch or the work
   waits. Nothing in this plan authorises holding-duty implementation.

Genuinely undecidable until execution (recorded here, not asked now):

- The ambiguous-zone rule's false-accept rate on the three round-6
  logs can only be measured in Phase 1 (assertion R9). If it is > 0,
  the constants / consistency rule must be revised inside Phase 1;
  the plan does not pre-decide the revised values.
- The E4 wrap verdict depends on reading the encoder path in Phase 2
  step 0; if wrapping is possible, the gate arithmetic becomes
  modular and the implementer reports before writing the gate.
- The exact `GLITCH ...` / `FAULT ...` transition line formats are
  fixed by the implementer in Phase 2 and recorded in the step
  report, so the host verifier can grep them.

Everything else in the spec's §7 is already decided (retention:
empty load; retry exhaustion: FAULT; Modbus validation: deferred;
injection hook: TEMP accepted) and is baked into this plan.
