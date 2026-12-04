# Elder Lifter motion-control problem summary — 2026-12-03

## Project goal

Optimize the Elder Lifter sit-to-stand trainer STM32 motion control so the three axes (vertical, horizontal, tilt) move as one coordinated motion:

- Simultaneous arrival: visually indistinguishable (internal metric: stop-time spread <= 500 ms).
- No reverse rebound and no post-stop drive: after stop, outputs are zero and the axis does not move backward.
- Landing inside existing tolerances: V ±100, H ±30, T ±20 counts.
- Continuous motion: no discontinuous mid-trajectory pauses. After an axis starts moving, an encoder-unchanged interval >= 300 ms while error is still outside tolerance and before cut/stop is a failure. All-axis stop > 300 ms at an intermediate waypoint (stand excepted) is a failure.
- Intermediate anchors pass smoothly; final anchor settles.
- Vertical axis speed should feel smooth, not stop-start; horizontal/tilt follow.
- Empty-load tuning first; acceptance speeds 30%, 50%, 100%.
- User decisions: slowing down for steadier sync is allowed (G1). Post-stop trim pulses are not accepted (D1); terminal landing must be one-shot with zero micro-movement after stop, conservative aim (prefer stopping short/failing over overshoot).

## Hard constraints

- Scope: first change only `Actuator_Control.c/.h`; `Debug_Serial.c` was later authorized for UART test triggers. Motor min duty 30% is the pushrod start threshold; below 30% the actuator cannot start normally. Zero duty coasts (no dynamic braking).
- Encoders: three Modbus absolute encoders polled round-robin; each axis refreshes about every 150 ms. Control period is 100 ms. No encoder timestamp API; freshness must be inferred from value changes.
- Task layer: repeat mode uses `ActuatorSystem_SetTarget_withoutInit` for all waypoints and advances on `SYSTEM_FINISH` or look-ahead reach. The actuator layer cannot know whether a withoutInit segment will be superseded; every segment must pass smoothly if superseded and settle if not.
- Real Chi trajectory: (89,4594,128) -> (88,26,128) -> (863,23,336) -> (4010,23,336), ver/hor/tilt counts.

## Measured plant facts

- Cruise speeds: V up 780/1400/2030/2700 counts/s at duty 30/50/70/100; V down 1100/1600/2270/2900. H about 550 at duty30 (extrapolated), 1600-1800 at duty90-100. T up about 20/90/100; T down about 21/50/60.
- Terminal creep speeds v30: V 780 up / 1100 down, H about 550, T about 20.
- Coast after cut: V up mean 67 (sigma about 19), V down mean 144 (sigma about 47), H up +706 and H down -489 in single samples with large scatter, T about 10.
- Baseline old control: home arrival spread 5703 ms; H final overshoot +249 vs ±30 tolerance; WP3->WP4 spread 1702 ms. No reverse outputs after stops; failure mode was coast overshoot after tolerance-entry cut.

## Current firmware under test

Board firmware `21b3c191...` (75,316 B): segment planner with trapezoid profiles ending at v30, master = longest minimum duration (vertical wins ties within 5%), follower peak-speed search plus delayed start, position PI + feedforward duty tables, predictive cut with linear coast model, one pre-stop redrive, bang-bang terminal creep for axes whose coast at v30 exceeds twice tolerance, 3-sample encoder glitch confirmation, velocity decay when encoder unchanged.

## Independent acceptance results (strict neutral tester)

### Landing/sync run — verdict FAIL

- Repeat down WP1: V STOP err -328 FAIL (V stopped at 417, target 89), SPREAD 1702 ms.
- Repeat intermediate segments advanced before reaching target (up WP2 H still 333 away; up WP3 V still 207 away; down WP2 V still 331 away).
- Stand tilt 378 vs target 336 (err -42 FAIL); nonzero BM outputs near FinishMotion.
- H long travel: 50% seg1 err -134 FAIL; 100% seg1 err -83 FAIL; repeat home err -94 FAIL.
- SPREAD over 500 ms in multiple segments (2352/1651/801/1702 ms); V started 3-5 s after tilt in seg3 (sync-feel failure).
- SPREAD 0 in some segments does not prove multi-axis sync when only one axis produced a STOP.

### Continuity run — verdict FAIL

Pause events >=300 ms after an axis had started, with error outside tolerance:

- Repeat up WP3: H fixed at 200 (err -177, output 0) for 4305 ms.
- Repeat down WP2: V fixed at 1067 (err -979, output 0) for 7158 ms.
- Repeat down WP1: V fixed at 491 (err -402, output 0) for 6157 ms while H moved.
- Seg3 at 30/50/100%: tilt fixed for 600-1702 ms in multiple intervals; V start delay 3.3-8.5 s.
- Seg1 50%: tilt fixed 2103 ms; H encoder fixed 500 ms mid-travel then jumped.
- Repeat final tilt stopped at 67 vs target 128 (err +61) with tilt output -33 at FinishMotion and no STOP3.

## Code-level root-cause candidates (to be audited)

1. **Done/small-D axis output residue.** `StartSegment` resets `done=0`/`cut_done=0` for every axis on replan and does not zero `prev_output` when `replan=1`. `PlanAxis` marks `plan_D <= tolerance` axes `done=1` but does not call `SetActuatorSpeed(0)`. `UpdateAxis` returns immediately when `done` without forcing output 0. A previous segment output can therefore persist and drive a done axis away.
2. **Delayed-axis false cut.** Cut logic uses `vel_along = max(vel_raw*dir, |planned_vel|)` and age extrapolation `remaining = err*dir - vel_along*age` (age up to 0.3 s). For a delayed or not-yet-moving axis, planned velocity can make remaining collapse and trigger CUT before the axis has actually driven to the target.
3. **Long follower delay breaks continuity and sync-feel.** `PlanAxis` sets `plan_delay = T_seg - lag - plan_T`. When tilt is master, V can wait seconds. On replan, an axis that was already moving can be assigned a new delay, producing a visible mid-trajectory pause.
4. **H terminal coast still too large.** H cuts at vel 363-458 still coast 117-138 counts. The creep cut uses `rem_raw - v_along*0.15 <= 15`; approach speed into the creep zone is not capped tightly enough, and linear coast prediction underestimates high-speed coast scatter.
5. **Tilt stiction/start lag.** Tilt shows output 43-48 with encoder unchanged for 0.6-1.7 s. Start boost forces duty 45 only until `has_moved`; after any encoder change, low-duty tilt motion can stall again without anti-stall boost.
6. **Look-ahead advancement interacts with replans.** `Actuator_Reach_Look_Ahead_Distance` only compares current position error with per-axis look-ahead distances. It does not check predicted stop position, done-axis output state, or whether an axis is in a delayed/paused state. Task advancement therefore triggers replans in states the planner does not handle continuously.

## Fix directions to audit

- Replan state machine: on every segment start, classify each axis as done (zero output immediately, latch), continuing (already moving: delay 0, initial velocity = measured velocity), or starting (delay allowed only before first motion of the trajectory and capped). Done branch forces output 0 every tick.
- Cut gating: predictive cut only when the axis has started and has a fresh velocity estimate; use raw remaining (no planned-velocity age extrapolation) for delayed/creep states; coast prediction = max(linear, quadratic) with per-axis coefficients.
- Continuity-first planning: eliminate multi-second follower delays. Slow followers by pulse/sigma-delta average speed below v30 instead of delaying the vertical axis; cap any start delay to <=300 ms after trajectory start; on replan, moving axes keep moving.
- Terminal landing: cap approach speed before the creep zone (H <= about 180 counts/s inside 300 counts), cut on quadratic coast prediction, include creep time in segment duration so creep does not create late arrival.
- Anti-stall: if output >=30 and encoder unchanged >=300 ms with error outside tolerance, boost duty stepwise (bounded) until motion resumes; log the event.
- Acceptance: independent tester re-runs UART repeat + seg 30/50/100 with landing, sync, no-rebound, and continuity gates. Multi-cycle consistency and loaded tests remain later phases.

## Perplexity review audit notes (2026-12-03)

Perplexity thread: https://www.perplexity.ai/session/ef1635f7-0a32-45af-b911-2fd45416c058 (Pro, incognito, standard Search, Sonnet 5.5 selected; quota banner "No more advanced AI model uses remaining this week" appeared after Round 1, no explicit fallback label shown).

Claims accepted after audit:
- Done-axis output residue and planned-velocity age extrapolation are proven code defects matching the observed tilt residue and V -328 cut.
- Look-ahead reach ignoring velocity/coast/sample age is a real defect.
- Stop spread must be aligned on stop times, not cut times, because coast durations differ per axis.
- H landing needs an explicit error budget; cutting H at vel 363-458 coasted 117-138 counts, outside ±30.

Claims corrected or rejected:
- "Sustain duty below 30%" is unavailable in scope: `Motor_Set_Output` clamps nonzero duty to minimum 30%. Sub-v30 average speed requires pulse trains.
- Tilt high-duty speed is measured (up about 90/100 counts/s at duty 50/100; down about 50/60), not unknown.
- V start delays came from the planner delay formula on 2-7 s segments, not from tilt duration error over 20-50 s.
- Encoder sampling is phase-locked (fixed 3-row BM pattern), so sample age is deterministic by poll order; fresh-sample-only cut decisions can reduce timing error below the random-age estimate.
- Perplexity's joint confidence (landing 54%, spread 35%, pauses 50%, repeat 70%) answers a statistical-guarantee question across unmeasured conditions. The acceptance scope here is the empty-load Chi trajectory; confidence must be re-estimated per failure mode after the corrections above.

## Round 5/6 audit and remaining confidence gaps

Perplexity Round 5/6 revised confidence: repeat correctness 72%, delay pauses eliminated 85%, H seg1 ±30 at 50% 60%, at 100% 52%, all criteria jointly 8%.

Audit corrections to Round 5/6:
- Tilt planner peak speed is underestimated: planner uses `vmax * speed_factor * 0.85` (42.5 counts/s at 50%), but measured tilt speed at duty 50 is about 90 counts/s up. Peak speed must be duty-scaled from the measured duty-speed table, not vmax-scaled. With duty-scaled tilt peak, seg3 at 50/100% needs only about 1 s V start offset for simultaneous arrival, not 5.4x stretch.
- H approach speeds of 150-250 counts/s average are reachable by pulse duty-cycle control; Round 6 conflated cruise/cut speed with approach average. The open variable is H coast sigma at the creep cycle, which needs n>=20 measurement.
- Seg3 at 30% has a genuine criteria conflict: V distance 775 vs tilt 208; tilt at duty30 moves 20 counts/s (10.4 s), V at duty30 moves 780 counts/s (1.0 s). Simultaneous arrival + continuous smooth V + no pause cannot all hold; one of delayed V start, early V arrival, or V pulse-slow stepping must be chosen.
- Repeat correctness fixes (done-axis zeroing, fresh-sample cut gating, progress gate) are deterministic code fixes; confidence is high once implemented and regression-tested. The remaining below-90% items are H coast sigma and the seg3-30% tradeoff.

Measurements needed to raise confidence: H coast sigma at creep approach (n>=20 per direction), tilt duty-scaled planner seg3 runs at 30/50/100%, V-down pulse approach landings (n>=20), repeat runs with Motor_Set_Output logging.

## Recorded viewpoint: speed percent is V speed, tilt/hor follow V

Recorded 2026-12-03 at the user's request (not yet implemented):

- Training speed 30/50/100% primarily denotes V up/down speed. Tilt and horizontal follow V speed/progress across the whole training phase.
- Under this interpretation the seg3 conflict largely disappears: across the whole up phase tilt needs only about 39-85 counts/s average to follow V, so continuous motion and final simultaneous arrival can both hold.
- Anchor following error at WP3 expands for tilt: when V reaches 863, proportional-follow tilt is about 169, about 167 counts short of the WP3 target 336. Final stand still returns within ±20. Horizontal at WP3 remains about 23 counts error, inside ±30.
- WP3 must therefore be treated as an intermediate pass-through stage, not an exact simultaneous anchor. Tilt continues following to 336 during the later rise and settles with V at stand.

## Open questions for expert review

- With 150 ms encoder refresh and coast-only stopping, is H ±30 reliably achievable at 100% speed without post-stop trim? What terminal speed and cut prediction give enough margin?
- What is the safest replan policy when Task advances on look-ahead while an axis is still coasting or delayed?
- How should follower slow-down below v30 be implemented without visible stop-start (pulse period vs encoder sampling)?
- Which failures are control-law defects vs encoder/plant observability limits (e.g. H encoder fixed 500 ms then jumping)?
