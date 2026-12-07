# Hybrid Score Spec: On-Device SCORE + Host Verifier

Date: 2026-12-04. Status: proposed, pending user approval to implement.
Baseline process evidence: 2026-12-04 15:32-16:28 HKT, seven panel
preliminary attempts (five complete, one safety stop, one cancelled).
Trajectory runtime is 1-2 minutes; each tuning cycle took 9-12 minutes,
dominated by TF log extraction, two separate host analyzers, manual
spot-checks, and long-form reporting.

## Problem

The tuning loop is evidence-heavy but feedback-slow:

- `tools/analyze_bm.py` computes smoothness only. Settle landing,
  intermediate advance errors, and validity live in a separate
  `score.py` outside the repo (`acceptance-rerun/`). Every run needs
  both, plus manual reconciliation.
- TF extraction is chunked at about 8 KB per `log.read`; a panel run
  is 160-240 KB, i.e. 20-30 reads before analysis can start.
- Each run is delegated to a fresh agent that re-reads the rules,
  re-derives the procedure, and writes a long report. Startup and
  reporting cost repeat every cycle.
- Single-run (n=1) panel results are noisy (whole-trajectory CV
  0.111 in tuning5 vs 0.230 in tuning6), so slow cycles also produce
  weak evidence.

## Goals

1. Segment-end feedback within seconds of motion ending, without
   extracting the full TF log.
2. One host command that reproduces the full frozen-oracle scoring
   from a TF log window and emits a compact data table.
3. Batch evidence: three panel repeats per firmware, reported as
   median and range, at lower total cost than three separate cycles.
4. No change to the frozen oracle, evidence chain, or acceptance
   authority. TF log BM rows remain the primary evidence; independent
   acceptance remains host-scored.

## Non-goals

- On-device SCORE never decides acceptance. It is advisory tuning
  feedback only; a SCORE/host mismatch always resolves to the host.
- No change to control behavior. Scoring code is read-only with
  respect to control state and is compiled in only under the existing
  debug gate (`Actuator_debug`).
- No Task layer, Motor, Encoder, panel, or BMS changes.

## Architecture

Two layers, one direction of authority:

- **STM32 (advisory):** accumulates per-segment metrics during
  `ActuatorSystem_Update` and prints one `SCORE` line per segment.
  The line is captured by the TF logger like BM rows, so it is
  available from a TF tail read or `log.search` without full
  extraction.
- **Host (authoritative):** `tools/panel_score.py` parses a TF log
  window, computes the frozen-oracle metrics (smoothness, settle
  landing, advance/closest errors, validity), cross-checks any
  `SCORE` lines against its own computation, and emits JSON plus a
  markdown data table. Acceptance verdicts come only from this layer
  (or the independent acceptance agent using it).

## On-device SCORE design

### Placement and gating

- All scoring state lives in `Core/Src/Actuator_Control.c` beside the
  batch-1 planner state. Accumulation runs only when
  `Actuator_debug != 0`, the same gate as BM printing.
- Scoring never writes control variables (`b1_*` planner state,
  actuator outputs, targets). It reads positions, targets, outputs,
  and tick only.
- Output is one line per segment, emitted at segment close (below).
  No per-tick printing is added; BM output is unchanged.

### Segment lifecycle

- A segment opens at `ActuatorSystem_SetTarget` /
  `ActuatorSystem_SetTarget_withoutInit` (the `b1_plan` point):
  accumulators reset, segment index increments, start positions and
  commanded/effective (clamped) targets recorded.
- A segment closes at the earliest of:
  1. all traveled axes settled (settle definition below), or
  2. the next segment opening, or
  3. 3000 ms after `FinishMotion` for the final segment.
- On close, one `SCORE` line is printed. Axes that have not settled
  by close are reported with `settled=0` and their last position;
  the host verifier recomputes settle from BM regardless.

### Metrics (per segment)

All fields are integers (scaled where fractional) to keep printf
cheap and parsing exact.

- `seg`: segment index within the run (resets on `wpclear`/new run
  is not visible to Actuator; the host re-indexes by `set target`
  events, so `seg` is a monotonic counter since boot is acceptable
  if the host treats it as opaque ordering only). Implementation
  choice: monotonic counter; host does not rely on its absolute value.
- `tgt_v/tgt_h/tgt_t`: effective (clamped) targets.
- `v_delay`: ms from segment open to first V position change of
  at least 3 counts; `-1` if V planned distance < V tolerance.
- V smoothness, matching `tools/analyze_bm.py` segment definitions:
  - velocity from a 300 ms sliding window over scoring positions
    (ring of the last 4 tick positions at the 100 ms control period);
  - cruise samples: traveled axis, progress 0.2-0.8 of segment
    distance, |err| > tolerance;
  - store up to 256 cruise velocities in a static buffer; at close,
    compute median, CV (`v_cv_x1000`), jerk RMS over consecutive
    cruise velocities (`v_jerk`), cruise sample count (`v_n`);
  - pauses: after motion start, |err| > tolerance and window
    velocity < 10% of cruise median for >= 300 ms; report
    `v_pauses` and `v_pause_ms` (total). Because the median is known
    only at close, pause detection runs over the stored velocity
    series at close, not online.
- Landing per axis: settle position and settle tick offset from
  segment open, using the frozen settle definition (position range
  within +/-2 counts sustained >= 500 ms; settle time is the start
  of the stable interval). Report `err_v/err_h/err_t` =
  settle position - effective target, and `settle_v/h/t` ms.
- `spread`: max-min settle tick over traveled axes (planned
  distance >= 5x tolerance); `-1` if fewer than two traveled axes
  settled.
- `fin_err_v/h/t`: FinishMotion position minus effective target,
  recorded when `FinishMotion` fires (coast after FinishMotion is
  settle minus fin, host-derivable; not printed separately).
- `glitch`: count of scoring samples rejected by the glitch filter.

### Scoring position filter

- Scoring positions use a 3-sample median of raw encoder positions
  per axis, plus rejection of |delta| >= 600 counts between ticks
  (the existing `b1_vel` guard). Control continues to use raw
  positions exactly as today; the filter affects SCORE only.
- The known V glitch value 1671 is handled by the median filter; no
  special-case constant is required on device. The host verifier
  keeps its bracket/despike rules and remains authoritative.

### Resource budget

- Static RAM: cruise velocity buffer 256 x 4 B = 1 KB, position
  rings and accumulators < 256 B. Current build: text 71,788 B of
  128 KB flash, bss 6,128 B of 20 KB SRAM (2026-12-04 tuning7
  build). Budget: +2 KB flash, +1.5 KB RAM maximum.
- CPU: per-tick work is a few float ops per axis; median/CV/pause
  computation runs once per segment over <= 256 samples. Segment
  close printing is one printf of < 200 bytes, comparable to the
  existing FinishMotion prints.

## Host verifier: tools/panel_score.py

- Inputs: TF log file (JSON lines), trajectory definition (JSON
  list of waypoints), run name. Outputs: JSON result and a markdown
  table with per-segment and per-anchor rows.
- Computes, in one pass:
  - validity: BM tick monotonicity, motion-period row gaps > 200 ms,
    BUILD line presence, bad JSON lines (frozen-oracle rules);
  - smoothness: whole-trajectory normalized CV (pooled per-segment
    normalized cruise velocities), jerk RMS, pauses, V start delays,
    reusing `analyze_bm.py` algorithms (import or port; one code
    path, not two);
  - landing: settle errors (effective and commanded bases),
    FinishMotion errors, coast after FinishMotion, settle spreads
    (traveled and all-axis), intermediate advance and closest
    errors, post-FinishMotion nonzero-output/reverse checks;
  - SCORE cross-check: each parsed `SCORE` line compared with the
    host computation for the same segment. Tolerances: errors
    within 3 counts, CV within 0.02, jerk within 10%, spread within
    200 ms, pause count equal. Any breach sets `score_mismatch`
    with field-level detail; host values win.
  - automatic spot-checks replacing manual ones: FinishMotion
    positions bracketed by adjacent BM rows, tail BM rows present,
    segment count equals `set target` event count.
- The existing `acceptance-rerun/score.py` logic is merged into this
  tool and the outside-repo copy retired, so there is one scorer.

## Process changes

0. **Segment-per-test:** open a fresh TF segment immediately before
   each test session so the segment file contains only that
   session's records. Extraction then reads the segment from offset
   0 with no start-offset bookkeeping, and the segment file itself
   is the archived evidence unit (seq, filename, and byte range go
   into the report as today). Current Geek firmware rolls segments
   only at 1 MB (`TFLOG_SEGMENT_MAX`) or on reboot; there is no
   rotate command. Interim method: reboot Geek before the session
   (closes the current segment, opens the next) and again after it
   (closing the test segment also avoids the intermittent
   current-segment `segment not found` read quirk). Preferred
   method: add a `log.rotate` command to Geek firmware that closes
   the current segment and opens the next without reboot. Note the
   limit of this measure: it removes locating reads and unrelated
   lines, but BM volume (~200 KB per panel run) dominates transfer
   either way; the large saving comes from item 1 (SCORE search)
   combined with this item. Long acceptance sessions that exceed
   1 MB still roll mid-session; rotate per run or record the seq
   range.
1. **Tuning loop:** after a panel run, read only the TF tail /
   `log.search SCORE` lines for immediate feedback. Full extraction
   plus `panel_score.py` runs when SCORE suggests a pass, at
   milestones, or on mismatch suspicion.
2. **Batch repeats:** one firmware gets three panel repeats in one
   test session; reporting is median and range per metric. Single
   runs remain allowed for smoke checks but cannot support a tuning
   conclusion.
3. **H targeted tests first:** when the open failure mode is H
   terminal landing, run short H-focused `seg:` diagnostics before
   any full panel trajectory (AGENTS.md section 8 rule, now the
   default path).
4. **Flash polling:** replace fixed sleeps with `flash_status`
   polling until `stage=done` (AGENTS.md section 9, item 3).
5. **Report tiers:** tuning reports are the SCORE table plus TF
   segment/byte reference and firmware SHA; full data-list reports
   (AGENTS.md section 5) are produced by `panel_score.py` output at
   milestones and acceptance.

## Validation plan

1. Host first: `panel_score.py` reproduces the tuning5 (TF 1170)
   and tuning6 (TF 1171) headline metrics from saved log windows
   within the cross-check tolerances above.
2. On-device SCORE vs host: three consecutive panel runs on the
   same firmware; all segments within tolerance, no
   `score_mismatch`.
3. No-behavior-change check: BM row count and trajectory duration
   with SCORE enabled vs the pre-SCORE firmware differ only within
   run-to-run variance; BM gaps > 200 ms remain zero.
4. Loop-time check: segment feedback (SCORE lines) readable within
   30 s of `repeat finish` without full TF extraction.
5. Only after 1-4: tuning loop adopts SCORE-first feedback;
   acceptance continues to require host scoring on TF evidence.

## Risks and mitigations

- **Scorer/control coupling:** scoring reads control state; a bug
  could corrupt motion. Mitigation: scoring state is separate,
  writes are confined to it, and the no-behavior-change check is a
  gate.
- **Definition drift:** on-device approximations (median filter,
  300 ms window from tick positions) may diverge from the host
  oracle. Mitigation: cross-check tolerances with mismatch flags;
  host remains authoritative; SCORE is never quoted as an
  acceptance number.
- **Settle at look-ahead advance:** intermediate segments may close
  before settle. Mitigation: `settled=0` reporting; host recomputes
  from BM; intermediate anchors are scored on advance/closest
  errors by the host, not by SCORE.
- **Printf blocking:** one short line per segment at close, after
  outputs are already zero or replanned; BM already prints every
  tick under the same gate.

### Caliber alignment (2026-12-07, after validation round 3)

Round 3 (firmware `f549bbce`, TF 1205/1207/1209) had 3/6/5
mismatches. Offline reproduction on the saved logs showed the causes
were start/window definitions, not the control:

- Segment start is the median of the first 3 cleaned samples
  (`panel_score.seg_start`, device `sc_med3`), on both sides. The
  previous host start (first BM row) was corrupted when the first row
  was a glitch (V=1671, seg 3 run 2: host n=24 vs device n=17), and
  the previous device start (plan-time position) differed from the
  first BM row by up to a tick of travel on look-ahead segments
  (seg 9: one cruise sample flipped CV 0.076 to 0.111).
- `v_delay` is measured from the first history sample on both sides.
- Landing `err` is the settle position when settled (frozen settle
  definition), not the final sample at emit. The device closes a
  segment only on trailing stability (the stable run must reach the
  last sample and span >= 500 ms); an earlier stable run no longer
  closes the segment before later creep (H crept -21 counts after
  FinishMotion in seg 0, runs 2-3).
- FinishMotion glitch check uses the despiked BM series around the
  fin event, not raw before/after rows (a 1671 glitch spanning
  several BM rows defeated the bracket; fin V=-12287 unmarked).
  Settle finals use the same FinishMotion anchor for a short
  trailing glitch run. Predicted result on the three round-3 logs:
  zero mismatches; to be confirmed on the new firmware.
- `analyze_bm.py` keeps its own edge behaviour (its
  whole-trajectory headline numbers are unchanged by this fix);
  only `panel_score.py` and the device SCORE changed.

### Caliber alignment, round 2 (2026-12-07, after validation round 4)

Round 4 (firmware `df562966`, TF 1212/1215/1219) still had 3/4/3
mismatches. Offline reproduction on the saved round-3 and round-4
logs located four further causes, all in the SCORE statistics, not
the control:

- Interior glitch-run cap 4 -> 16, both sides (`sc_clean`,
  `panel_score.despiked`). The V encoder returns 1671 for up to 9
  consecutive samples (~900 ms), so the <=4 cap left 5-16 sample
  glitch runs uncleaned: a fake terminal pause (host counted a
  401 ms pause that was the glitch run itself, run 1 seg 5) and seg
  4 v_jerk off by 13-19% in both directions. The real guard is the
  flank-consistency test, not the length cap: a genuine run
  deviating >tolerance from agreeing flanks would require the axis
  to teleport away and back.
- Trailing glitch anchor, both sides (device `sc_clean` trailing
  fixup using `sc_fin_pos`, host `panel_score.anchor_clean`).
  A trailing run (<=16 samples) that deviates from the
  FinishMotion position by >1 tolerance while the run before it
  agrees with FinishMotion within tolerance is a glitch (run 2
  seg 5: 9-sample 1671 run became final_pos and a fake settle,
  err -12287; run 1 seg 10 err -207). The discriminator is the fin
  anchor, not the deviation size: 1671 sits only ~200-300 counts
  from positions near 1900, so a glitch-scale threshold misses it.
  Genuine post-fin creep observed so far is <=76 counts
  (<1 tolerance) and never trips the rule. Only when FinishMotion
  fired; next-open emits without FinishMotion have no anchor.
- No-traveled-axis segments no longer emit at FinishMotion or on
  the 3000 ms timeout (device `sc_update`): the home segment
  emitted 62 ms after FinishMotion in round 4 (vacuous
  all-settled: every planned distance below 5x tolerance), before
  the H creep finished, so err used the pre-creep value. The
  timeout instant is also arbitrary against stale-read excursions
  (run 3 seg 0: H blipped back to its pre-creep value 6061 for
  ~400 ms straddling fin+3000 ms). Such segments now emit at the
  next segment open, with the same full stand history the host
  window sees. The 3000 ms timeout applies only when at least one
  axis traveled (the terminal segment).
- FinishMotion glitch check now uses the median raw value in +-10
  BM rows around the fin row, not a single cleaned value: the fin
  can fire inside a glitch burst (run 3 seg 0 opened on a V=1671
  burst, and the burst even pulled the interior cleaning so the
  cleaned rows at the fin read 1671), and the old check then
  "corrected" a good fin value (1892) into the glitch value
  (1671). A burst lasts <=9 rows and cannot dominate a 21-row
  median. This also keeps the host fin anchor identical to the
  device's raw FinishMotion reading.
- Predicted result on all six saved logs (round 3 + round 4, new
  device algorithm simulated on host windows, new host): zero
  mismatches; to be confirmed on the new firmware.

## Rollout

1. `tools/panel_score.py` + validation on saved logs (no firmware
   change). Segment-per-test starts immediately using the Geek
   reboot workaround; `log.rotate` in Geek firmware replaces it
   when available.
2. On-device SCORE in `Actuator_Control.c` (debug-gated), flash,
   three-run cross-check.
3. Adopt SCORE-first tuning loop and batch repeats; update
   AGENTS.md section 9 with measured cycle times.
4. Independent screening acceptance remains unchanged and is run
   only when preliminary evidence supports it.
