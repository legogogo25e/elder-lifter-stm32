"""L1 offline replay harness for the done-latch glitch fix (Phase 1, RED).

Replays TF logs (round-6 runs 1-3, TF segments 1233/1235/1236) through a
Python replica of the device decision logic in Core/Src/Actuator_Control.c
and evaluates the RED assertions R1-R9 from
docs/superpowers/plans/2026-12-07-done-latch-glitch-plan.md section 1.1.

Two logic modules:
  * logic_old -- faithful replica of the CURRENT code (b1_plan, b1_axis_duty,
    IsTargetReached, ActuatorSystem_Update), consuming RAW positions.
  * logic_new -- the same structure consuming the GATED position defined by
    the plan section 1 constants (slew gate D0(dt), known-bad-value rule,
    ambiguous-zone consistency rule, age-scaled allowance capped at 2*D0,
    candidate resync, N_FAULT=15, power-up INIT N_INIT=5).  This is the
    test oracle for the C implementation in Phase 2.  Two Phase 1
    revisions (both inside Phase 1, both recorded where they are made):
    REVISION 1 -- the consistency rule applies only to samples within
    +-10 counts of 1671 (the plan-literal form rejected genuine
    stale-read recovery jumps; see the rule's comment in Gate.update).
    REVISION 2 -- the re-drive test is rem_along > tolerance (plan
    section 3.4), not the old code's rem_along > tol*1.5/2.5 (see the
    comment in Replica.axis_duty).  The 1671-specific rules are V-only:
    H genuinely passes through 1661-1681 and H/T never read 1671.

Host-side only.  No C code is touched, nothing is flashed.

Verified against the C code (line numbers re-read 2026-12-07):
  * b1_plan            :533-546  (raw ReadPositionSensor start/dist, cruise
                                 tables, seg_T, cruise duties, b1_v_ramp0)
  * b1_axis_duty       :549-575  (cut / still / done / re-drive, V ramp,
                                 approach cap, per-motor minimums)
  * IsTargetReached    :657-...  (raw tolerance / overshoot, all-PAUSE or
                                 all-outputs-0 -> FinishMotion)
  * ActuatorSystem_Update :898-900 (per-tick read, |dv|>=600 vel rejection,
                                 b1_vel = dv*10, BM print)
  * cruise tables      :320-322  (V 780/1400/2700 up, 1100/1600/2900 down;
                                 H 550/900/1700; T 20/35/60)
  * tolerances         :259/277/294 (V 100 / H 30 / T 20)
  * SetActuatorSpeed   :207-...  (clamp to +-100, prev_output = speed: the
                                 BM vout/hout/tout fields ARE the duty
                                 replica outputs, so replica duty is checked
                                 tick-by-tick against the log)

Replay conventions (approximations, stated openly):
  * A `set target` line falls between two BM rows.  Its STM32 tick is
    interpolated from the bracketing BM rows' (uptime_ms, tick) pairs, and
    the plan-time raw position is the position of the last BM row before
    the line in file order (the Modbus value current at plan time).  This
    is validated by the logged outputs in the failure window: the 3391
    plan reads 8069 (vout 0.0 at tick 149006 proves a 1671 start would
    have driven +10) and the 2042 plan reads 1671 (vout +10.0 at ticks
    149154/149243 proves it).
  * The 100 ms control tick is the BM row spacing; dt for the gate is the
    ACTUAL tick gap (median 100 ms, max 160 ms in these logs).
  * b1_vel is computed from the RAW reads with the existing |dv|>=600
    rejection (dv*10), unchanged, in both logics -- the plan says the
    velocity rejection is unchanged, and the raw read is what the device
    measures.  Only POSITION decisions switch to the gated value.
  * Open-loop replay: the recorded positions are the plant's response to
    the OLD firmware's outputs.  The replica's duties do not move the
    recorded plant, so "the axis reaches the target" (R5) cannot be shown
    by recorded positions inside the failed segment (in run 1 the recorded
    V never enters 2042+-100 after the glitch).  R5 is therefore evaluated
    as: re-drive within 3 ticks of the first accepted post-glitch sample
    AND sustained non-zero drive with no done latch for the rest of the
    segment.  Arrival itself is a closed-loop property, verified on board
    in L2 (Phase 3).
  * The host run-based cleaner (tools/analyze_bm._clean_glitches) is the
    R8/R9 reference, extended in two documented ways (see
    reference_glitch_mask): the cleaner's <=4-sample run cap is lifted
    for the flank test (long 1671 bursts are glitches too -- R1/R6 demand
    the gate reject them), and constant runs frozen during commanded
    motion are treated as suspect (the cleaner is provably fooled when a
    frozen run straddles the trajectory, e.g. run-2 H=1662 x3 while H
    moves 1362->1936).  The strict cleaner-as-is count is also reported.

L2/L3 case definitions (frozen, plan section 1.2/1.3) are NOT changed here;
see the module docstring of test_replay_gated.py for the confirmation
note.  No ambiguities in the frozen cases were found except the ones
recorded in the Phase 1 report-back (R1 count, R5 reach wording, R8
reference cap interaction).
"""

import json
import math
import os
import sys

# ---------------------------------------------------------------------------
# Constants (plan section 1, spec section 1.4 -- measured, not invented)
# ---------------------------------------------------------------------------

AXES = ("V", "H", "T")
TOL = (100.0, 30.0, 20.0)          # target tolerance per axis
LIM = (14733.0, 6023.0, 369.0)     # clamped target upper limits
MIN_POS = (0.0, 0.0, 75.0)         # clamped target lower limits
MAX_LEGIT_DELTA = (235.0, 318.0, 8.0)   # max legitimate per-tick |d| (100 ms)
VMAX = (2900.0, 1700.0, 90.0)      # fastest speed, counts/s: V down 2900,
# H 1700 (cruise tables :320-322); T 90 = MEASURED peak ~90 counts/s
# (AGENTS.md section 8), not the cruise-table 60 -- the plan's D0 table
# uses 180*dt for T, i.e. 2*v_max = 180.
GLITCH_VALUE = 1671.0              # known glitch value (V encoder only, see below)
KNOWN_BAD_HALF_WINDOW = 10.0       # |raw - 1671| <= 10
KNOWN_BAD_DIST = 100.0             # |last_good - 1671| > 100
N_FAULT = 15                       # ticks with no valid sample -> FAULT
KB_CONST_N = 10                    # spec Sec.46 known-bad constant exit ticks
N_INIT = 5                         # power-up consistent samples before motion
REDRIVE_BUDGET = 2                 # bounded re-drives per segment
STILL_TICKS = 3                    # still verdict after 3 ticks
SETTLE_MS = 500.0                  # post-cut settle: <=2 counts for >=500 ms
FROZEN_RUN_TICKS = 3               # constant-value run length that is suspect
FROZEN_DELTA = 2.0                 # |d| <= 2 counts counts as near-identical

# The 1671-specific rules (known-bad value, ambiguous-zone consistency) are
# scoped to the V axis ONLY.  Evidence (measured 2026-12-07 on the three
# round-6 logs + the retention log): H/T never read 1671 (0 samples in
# 5,857 + 4,641 BM rows), while H genuinely passes through 1661-1681
# (run 2: H=1662 x3 at ticks 556814-557014; run 3: H=1675 x2 at ticks
# 731637-731737).  Applying the known-bad rule to H would false-reject
# those genuine H samples.  The 1671 glitch is a V-encoder phenomenon.
GLITCH_AXES = (0,)

DEFAULT_LOGS = {
    "run1": "/tmp/score8_run1.log",   # TF 1233, 1878 BM rows
    "run2": "/tmp/score8_run2.log",   # TF 1235
    "run3": "/tmp/score8_run3.log",   # TF 1236
}
RETENTION_LOG = "/tmp/retention_empty.log"   # TF 1246, gate calibration extra


def d0(axis, dt_s):
    """Slew-gate half-width D0(dt) = max(1.5*max legit |d|, 2*v_max*dt)."""
    return max(1.5 * MAX_LEGIT_DELTA[axis], 2.0 * VMAX[axis] * dt_s)


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def v_cruise(pct, up):
    if pct <= 30:
        return 780.0 if up else 1100.0
    if pct >= 100:
        return 2700.0 if up else 2900.0
    return 1400.0 if up else 1600.0


def h_cruise(pct):
    if pct <= 30:
        return 550.0
    if pct >= 100:
        return 1700.0
    return 900.0


def t_cruise(pct):
    if pct <= 30:
        return 20.0
    if pct >= 100:
        return 60.0
    return 35.0


# ---------------------------------------------------------------------------
# Log parsing
# ---------------------------------------------------------------------------

class BMRow(object):
    __slots__ = ("tick", "pos", "tgt", "out")

    def __init__(self, tick, pos, tgt, out):
        self.tick = tick
        self.pos = pos      # raw V/H/T (ints)
        self.tgt = tgt      # logged target V/H/T (ints)
        self.out = out      # logged prev_output vout/hout/tout (floats)


class PlanEvent(object):
    __slots__ = ("row_index", "tick", "tgt", "speed")

    def __init__(self, row_index, tick, tgt, speed):
        self.row_index = row_index  # BM rows seen before this line
        self.tick = tick            # interpolated STM32 tick (float)
        self.tgt = tgt              # (ver, hor, tilt) requested
        self.speed = speed          # total_speed_factor (0.5 -> 50%)


class LogData(object):
    def __init__(self, path):
        self.path = path
        self.rows = []
        self.plans = []
        self.segment = None
        self._parse()

    def _parse(self):
        # First pass: collect BM rows (with uptime) and set-target lines.
        bm = []          # (uptime_ms, tick, pos, tgt, out)
        raw_plans = []   # (row_index, uptime_ms, tgt, speed)
        n_bm = 0
        with open(self.path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if obj.get("type") == "segment_start":
                    self.segment = obj.get("segment")
                    continue
                if obj.get("type") != "rx":
                    continue
                text = obj.get("text", "")
                uptime = obj.get("uptime_ms")
                if text.startswith("BM,"):
                    p = text.split(",")
                    # BM,tick,ver,vtgt,vout,verr,hor,htgt,hout,herr,tilt,ttgt,tout,terr
                    tick = int(p[1])
                    pos = (int(p[2]), int(p[6]), int(p[10]))
                    tgt = (int(p[3]), int(p[7]), int(p[11]))
                    out = (float(p[4]), float(p[8]), float(p[12]))
                    bm.append((uptime, tick, pos, tgt, out))
                    n_bm += 1
                elif text.startswith("set target "):
                    # set target ver:1878, hor:6086, tilt:154, speed:0.5
                    try:
                        rest = text[len("set target "):]
                        kv = dict(kv.split(":") for kv in rest.split(", "))
                        tgt = (int(kv["ver"]), int(kv["hor"]), int(kv["tilt"]))
                        speed = float(kv["speed"])
                    except (KeyError, ValueError):
                        continue
                    raw_plans.append((n_bm, uptime, tgt, speed))
        # Second pass: interpolate each plan's STM32 tick from the
        # bracketing BM rows' (uptime_ms, tick) pairs.
        for (row_index, uptime, tgt, speed) in raw_plans:
            tick = self._interp_tick(bm, row_index, uptime)
            self.plans.append(PlanEvent(row_index, tick, tgt, speed))
        for (_, tick, pos, tgt, out) in bm:
            self.rows.append(BMRow(tick, pos, tgt, out))

    @staticmethod
    def _interp_tick(bm, row_index, uptime):
        if not bm:
            return 0.0
        if row_index <= 0:
            return float(bm[0][1])
        if row_index >= len(bm):
            return float(bm[-1][1])
        # bracketing rows: row_index-1 (before) and row_index (after)
        (u0, t0, _, _, _) = bm[row_index - 1]
        (u1, t1, _, _, _) = bm[row_index]
        if uptime is None or u0 is None or u1 is None or u1 == u0:
            return float(t0) + (float(t1) - float(t0)) / 2.0
        frac = (uptime - u0) / float(u1 - u0)
        frac = min(1.0, max(0.0, frac))
        return float(t0) + frac * (float(t1) - float(t0))

    def plan_time_raw(self, plan):
        """Raw position at plan time = last BM row before the plan line."""
        if plan.row_index <= 0:
            return self.rows[0].pos if self.rows else (0, 0, 0)
        return self.rows[plan.row_index - 1].pos


# ---------------------------------------------------------------------------
# Reference: host run-based cleaner (tools/analyze_bm.py) + documented
# extensions.  See module docstring.
# ---------------------------------------------------------------------------

def _load_cleaner():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import analyze_bm
    return analyze_bm._clean_glitches


def _preclean_long_1671(pos):
    """Pre-clean constant 1671 runs of length >= 5 in a raw V series.

    The flank-based cleaner caps at <= 4 samples, so a 5-9 sample
    burst is left raw and then poisons the flank test of its
    neighbours (see reference_glitch_mask).  This repairs such runs
    first, with the cleaner's own flank test and linear interpolation,
    only without the <= 4 cap.  Runs are processed left to right; the
    left flank is the (already repaired) working value, the right
    flank is the raw next value.  Returns a new list; the input is
    untouched.  V axis only (TOL[0]).
    """
    pc = list(pos)
    n = len(pc)
    i = 0
    while i < n:
        if pc[i] == int(GLITCH_VALUE):
            j = i
            while j + 1 < n and pc[j + 1] == int(GLITCH_VALUE):
                j += 1
            if j - i + 1 >= 5 and i > 0 and j + 1 < n:
                a = pc[i - 1]
                b = pos[j + 1]
                dev_mid = abs(GLITCH_VALUE - (a + b) / 2.0)
                if (dev_mid > TOL[0]
                        and abs(b - a) <= max(2 * TOL[0], dev_mid)):
                    for k in range(i, j + 1):
                        frac = (k - (i - 1)) / (j - i + 2)
                        pc[k] = a + (b - a) * frac
            i = j + 1
        else:
            i += 1
    return pc


def reference_glitch_mask(log):
    """Per-axis list[bool] is_glitch for every BM row (reference truth).

    Reference = whole-log _clean_glitches (flank test), PLUS:
      (a) V samples equal to 1671 in a constant run of length >= 3 are
          glitches (the cleaner's <=4-sample cap misses the 5-9 sample
          bursts that R1/R6 require the gate to reject);
      (b) samples in a constant run (len >= 3, |d| <= 2) that overlaps a
          travelled segment with non-zero logged output for that axis are
          suspect (frozen reading during commanded motion -- the cleaner
          is fooled when the frozen run straddles the trajectory, e.g.
          run-2 H=1662 x3 while H moves 1362 -> 1936).
    The returned `cleaned` series is likewise EXTENDED: constant 1671
    runs of length 5-9 that pass the cleaner's flank test are replaced
    by the same linear interpolation _clean_glitches uses.  The
    extension is applied BEFORE the flank-based cleaner (pre-clean of
    the raw series), not after it: a 5-9 sample burst left uncleaned
    poisons the flank test of its neighbours -- the good run sandwiched
    between two 1671 bursts gets "cleaned" TO 1671, and the following
    short burst then escapes cleaning entirely (run 1 ticks 101833 /
    101933: a genuine 2-sample 1671 burst the reference called clean,
    so the gate's correct known_bad rejections counted as R8 false
    rejects).  Pre-cleaning makes the reference self-consistent.
    Without this the reference-true position inside an 8-sample burst
    is 1671 itself, which mis-flags correct dones as false (run 1
    tick 100832: the replica correctly settles V at 13997 vs target
    13958, but the unextended cleaner-true reads 1671, i.e. -12287
    from target).
    Returns (mask, cleaned) with mask[axis][i] and cleaned[axis][i].
    """
    clean_fn = _load_cleaner()
    n = len(log.rows)
    mask = [[False] * n for _ in range(3)]
    cleaned = []
    for ax in range(3):
        pos = [r.pos[ax] for r in log.rows]
        if ax == 0:
            pos = _preclean_long_1671(pos)
        cl, _removed = clean_fn(pos, ax + 1)  # analyze_bm TOL keys are 1-based
        cleaned.append(cl)
        for i in range(n):
            if cl[i] != log.rows[i].pos[ax]:  # vs ORIGINAL raw: a
                # pre-cleaned burst sample is a glitch even though the
                # cleaner saw the repaired series
                mask[ax][i] = True
    # (a) constant 1671 runs >= 3 on V.
    # The mask flags the whole run (including a >= 5 run whose flank
    # test failed and which therefore keeps the raw 1671 as its cleaned
    # value); the cleaned values for runs that pass the flank test were
    # already repaired by the pre-clean above.
    for ax in (0,):
        i = 0
        while i < n:
            if log.rows[i].pos[ax] == int(GLITCH_VALUE):
                j = i
                while j + 1 < n and log.rows[j + 1].pos[ax] == int(GLITCH_VALUE):
                    j += 1
                if j - i + 1 >= 3:
                    for k in range(i, j + 1):
                        mask[ax][k] = True
                i = j + 1
            else:
                i += 1
    # (b) frozen runs during commanded motion (any axis).
    # Segment v_plan from the log's own plan structure (raw starts).
    seg_vplan = _segment_vplan(log)
    for ax in range(3):
        i = 0
        while i < n:
            j = i
            while (j + 1 < n
                   and abs(log.rows[j + 1].pos[ax] - log.rows[i].pos[ax]) <= FROZEN_DELTA):
                j += 1
            if j - i + 1 >= FROZEN_RUN_TICKS:
                for k in range(i, j + 1):
                    vplan = seg_vplan[ax][k]
                    dt = _row_dt(log, k)
                    if (vplan * dt > TOL[ax]
                            and abs(log.rows[k].out[ax]) > 0):
                        mask[ax][k] = True
            i = j + 1
    return mask, cleaned


def _row_dt(log, k):
    if k == 0:
        return 0.1
    return max(0.001, (log.rows[k].tick - log.rows[k - 1].tick) / 1000.0)


def _segment_vplan(log):
    """Per-axis planned speed (counts/s) per BM row, from the log's plans.

    Uses the same cruise-table formula as b1_plan, with the raw plan-time
    start.  Only used to decide 'expected motion > tolerance' for the
    reference mask; 0 outside any plan.
    """
    n = len(log.rows)
    vplan = [[0.0] * n for _ in range(3)]
    for pi, plan in enumerate(log.plans):
        start = log.plan_time_raw(plan)
        pct = clamp(plan.speed * 100.0, 30.0, 100.0)
        dist = []
        for ax in range(3):
            tgt = clamp(plan.tgt[ax], MIN_POS[ax], LIM[ax])
            dist.append(tgt - start[ax])
        tv = abs(dist[0]) / v_cruise(pct, dist[0] >= 0) * 1000.0
        th = abs(dist[1]) / h_cruise(pct) * 1000.0
        tt = abs(dist[2]) / t_cruise(pct) * 1000.0
        seg_t = max(tv, th, tt, 800.0) / 1000.0
        end = log.plans[pi + 1].row_index if pi + 1 < len(log.plans) else n
        for k in range(plan.row_index, end):
            for ax in range(3):
                vplan[ax][k] = abs(dist[ax]) / seg_t if seg_t > 0 else 0.0
    return vplan


# ---------------------------------------------------------------------------
# Gated position layer (plan section 1 constants; logic_new oracle)
# ---------------------------------------------------------------------------

class Gate(object):
    """One gated position per axis.  Returns (gated, accepted, reason)."""

    def __init__(self, axis):
        self.axis = axis
        self.last_good = None
        self.prev_good = None
        self.age = 0
        self.init_samples = []
        self.init_done = False
        self.init_tick = None
        self.fault = False
        self.fault_tick = None
        self.cand = None        # candidate resync value
        self.cand_prev = None   # candidate value before the current one
        self.cand_run = 0
        self.kb_val = None      # known-bad constant-exit run (Sec.46)
        self.kb_run = 0
        self.prev_raw = None
        self.frozen_run = 0
        self.reject_count = 0
        self.accept_count = 0
        self.reject_reasons = {}

    def _note_reject(self, reason):
        self.reject_count += 1
        self.reject_reasons[reason] = self.reject_reasons.get(reason, 0) + 1

    def update(self, raw, tick, dt_s, v_plan, dir_plan, duty_prev,
               expected_motion):
        """Feed one raw sample; return (gated, accepted, reason)."""
        ax = self.axis
        # --- frozen-run tracking on the raw stream (any axis) ---
        if self.prev_raw is not None and abs(raw - self.prev_raw) <= FROZEN_DELTA:
            self.frozen_run += 1
        else:
            self.frozen_run = 1
        self.prev_raw = raw

        # --- power-up INIT (N_INIT mutually consistent samples) ---
        if not self.init_done:
            if not self.init_samples:
                self.init_samples = [raw]
            else:
                prev = self.init_samples[-1]
                first = self.init_samples[0]
                if abs(raw - prev) <= d0(ax, dt_s) and abs(raw - first) <= 2.0:
                    self.init_samples.append(raw)
                else:
                    self.init_samples = [raw]
            if len(self.init_samples) >= N_INIT:
                self.init_done = True
                self.init_tick = tick
                self.prev_good = self.init_samples[-2]
                self.last_good = self.init_samples[-1]
                self.age = 0
            return (None, False, "init")

        if self.fault:
            return (self.last_good, False, "fault_latched")

        d0v = d0(ax, dt_s)
        allowance = min(d0v + v_plan * self.age * dt_s, 2.0 * d0v)
        reason = None

        # --- known-bad-value rule (V axis only; see header note) ---
        if ax in GLITCH_AXES:
            if (abs(raw - GLITCH_VALUE) <= KNOWN_BAD_HALF_WINDOW
                    and abs(self.last_good - GLITCH_VALUE) > KNOWN_BAD_DIST):
                reason = "known_bad"
        # --- slew gate ---
        if reason is None and abs(raw - self.last_good) > allowance:
            reason = "slew"
        # --- ambiguous-zone consistency rule (V axis only) ---
        # REVISION 1 (Phase 1, after the first replay run): the rule
        # applies ONLY to samples within +-10 counts of 1671.  The
        # plan-literal form (every sample while |last_good-1671| <= D0)
        # rejected genuine stale-read recovery jumps: run 1, V 1928->1814
        # at tick 51169 was rejected because the extrapolation was built
        # from frozen goods (delta 0), so the gate rejected 15 consecutive
        # genuine samples and faulted at tick 52570.  The ambiguity the
        # rule addresses only concerns 1671-valued samples; non-1671
        # samples in the zone are decided by the slew gate (+ age scaling
        # + candidate resync).  The known-bad rule (checked first) already
        # covers |last_good-1671| > 100, so the consistency rule is only
        # reached for |last_good-1671| <= 100.
        if reason is None and ax in GLITCH_AXES \
                and abs(raw - GLITCH_VALUE) <= KNOWN_BAD_HALF_WINDOW \
                and abs(self.last_good - GLITCH_VALUE) <= d0v:
            pred = self.last_good
            if self.prev_good is not None:
                pred = self.last_good + (self.last_good - self.prev_good)
            if abs(raw - pred) > TOL[ax]:
                reason = "consistency"
        # --- constant-value suspect rule ---
        # REVISION 3 (Phase 1, after the second replay run): the rule is
        # scoped to the ambiguous zone (|last_good - 1671| <= D0).  The
        # rule sits in the plan's ambiguous-zone bullet and its stated
        # purpose is the constant GLITCH value looking like stillness
        # (bug 4).  Scoped globally it faulted the open-loop replay:
        # after logic_new re-drives V toward 2042, the RECORDED V stays
        # frozen at 8069 (the recording cannot respond to the re-drive),
        # so the global rule rejected genuine 8069 samples for 15 ticks
        # and faulted at tick 151797.  Zone-scoped, the rule still covers
        # frozen readings near 1671 (e.g. run-2 H=1662 x3 while H moves
        # 1362 -> 1936).  Outside the zone a frozen reading is treated
        # as genuine stillness by the stall detector -- which is the
        # plan's stall design anyway (a non-moving axis under duty IS a
        # stall verdict; FAULT after retries is the specified outcome).
        # Note the stall path itself still fires on the unresponsive
        # recorded plant after a re-drive (correct diagnosis of the
        # recording); R5 accounts for that, see _eval_r5.
        if reason is None and self.frozen_run >= FROZEN_RUN_TICKS \
                and duty_prev != 0 and expected_motion > TOL[ax] \
                and abs(self.last_good - GLITCH_VALUE) <= d0v:
            reason = "frozen"

        if reason is not None:
            # Known-bad constant exit (spec Sec.46, mirrors C rule 7b):
            # genuine coast landing inside 1671+-10 at duty 0, constant
            # within +-2 and slew-plausible for KB_CONST_N ticks
            # re-anchors last_good instead of faulting at N_FAULT.
            if (reason == "known_bad" and duty_prev == 0
                    and abs(raw - self.last_good) <= d0v):
                if self.kb_run == 0 or abs(raw - self.kb_val) > 2.0:
                    self.kb_val = float(raw)
                    self.kb_run = 1
                else:
                    self.kb_run += 1
                if self.kb_run >= KB_CONST_N:
                    self.prev_good = float(raw)
                    self.last_good = float(raw)
                    self.age = 0
                    self.cand = None
                    self.cand_prev = None
                    self.cand_run = 0
                    self.kb_run = 0
                    self.accept_count += 1
                    return (self.last_good, True, "kb_resync")
            else:
                self.kb_run = 0
            self.age += 1
            self._note_reject(reason)
            resynced = self._track_candidate(raw, d0v, dir_plan, tick)
            if self.age >= N_FAULT and not self.fault:
                self.fault = True
                self.fault_tick = tick
            if resynced == "resync":
                return (self.last_good, True, "resync")
            return (self.last_good, False, reason)

        # --- accept ---
        self.prev_good = self.last_good
        self.last_good = float(raw)
        self.age = 0
        self.cand = None
        self.cand_prev = None
        self.cand_run = 0
        self.kb_run = 0
        self.accept_count += 1
        return (self.last_good, True, "ok")

    def _track_candidate(self, raw, d0v, dir_plan, tick):
        """Candidate resync: 3 consecutive trajectory-consistent rejected
        samples (each step <= D0 from the previous candidate, moving in
        the planned direction) become the new last_good.  A constant
        1671 run fails (zero step, no planned-direction motion)."""
        if self.cand is None:
            self.cand = float(raw)
            self.cand_prev = None
            self.cand_run = 1
            return None
        step = raw - self.cand
        if (abs(step) <= d0v and dir_plan != 0
                and step * dir_plan > 0):
            self.cand_prev = self.cand
            self.cand = float(raw)
            self.cand_run += 1
            if self.cand_run >= 3:
                if self.cand_prev is not None:
                    self.prev_good = self.cand_prev
                self.last_good = self.cand
                self.age = 0
                self.cand = None
                self.cand_prev = None
                self.cand_run = 0
                self.accept_count += 1
                return "resync"
            return None
        # inconsistent step: restart the candidate run at this sample
        self.cand = float(raw)
        self.cand_prev = None
        self.cand_run = 1
        return None


# ---------------------------------------------------------------------------
# Device-logic replica (b1_plan / b1_axis_duty / IsTargetReached / Update)
# ---------------------------------------------------------------------------

class Replica(object):
    """Replays one log through logic_old (raw) or logic_new (gated)."""

    def __init__(self, log, logic):
        assert logic in ("old", "new")
        self.log = log
        self.logic = logic
        self.gates = [Gate(ax) for ax in range(3)] if logic == "new" else None
        # plan state
        self.plan_active = False
        self.plan_start = [0.0, 0.0, 0.0]
        self.plan_dist = [0.0, 0.0, 0.0]
        self.plan_tgt = [0.0, 0.0, 0.0]
        self.plan_dir = [0, 0, 0]        # plan direction per axis (+1/-1/0)
        self.plan_cur_dir = [0, 0, 0]    # InitActuator current_direction (0/1)
        self.seg_T = 800.0               # ms
        self.seg_start = 0.0             # tick (float)
        self.cruise_duty = [0.0, 0.0, 0.0]
        self.v_ramp0 = 0.0
        self.speed_pct = 50.0
        self.v_plan = [0.0, 0.0, 0.0]    # |dist| / seg_T seconds
        # per-axis runtime state
        self.done = [False, False, False]
        self.cut = [False, False, False]
        self.still = [0, 0, 0]
        self.redrive_budget = [REDRIVE_BUDGET] * 3
        self.redrive_flag = [False] * 3   # old-logic single redrive
        self.last_pos = [0.0, 0.0, 0.0]  # consumed position, previous tick
        self.vel = [0.0, 0.0, 0.0]
        self.prev_raw = [None, None, None]
        self.state = ["MOVING"] * 3      # MOVING / PAUSE (axis state)
        self.prev_output = [0.0, 0.0, 0.0]
        self.duty_prev_cmd = [0.0, 0.0, 0.0]  # duty commanded last tick
        self.v_duty_prev = 0.0
        self.settle_ms = [0.0, 0.0, 0.0]
        self.settle_ref = [0.0, 0.0, 0.0]
        self.fault = [False, False, False]
        self.plan_refused = []           # (tick, reason)
        # observations
        self.plans_seen = []             # dicts per plan event
        self.transitions = []            # (tick, axis, kind, detail)
        self.finish_ticks = []            # FinishMotion ticks
        self.duty_rows = []              # (tick, (duty0, duty1, duty2))
        self.sample_verdicts = []        # per row: [(gated, accepted, reason) x3]
        self.vel_hist = {}               # tick -> (vel0, vel1, vel2)
        self.dir_hist = {}               # tick -> plan_dir per axis
        self.cur_plan_index = -1

    # -- plan -------------------------------------------------------------
    def do_plan(self, plan):
        log = self.log
        raw_at_plan = log.plan_time_raw(plan)
        pct = clamp(plan.speed * 100.0, 30.0, 100.0)
        self.speed_pct = pct
        if self.logic == "new":
            starts = []
            ages = []
            for ax in range(3):
                g = self.gates[ax]
                starts.append(g.last_good)
                ages.append(g.age)
            if not all(g.init_done for g in self.gates):
                self.plan_refused.append((plan.tick, "no gated start (INIT)"))
                self.plans_seen.append({"tick": plan.tick, "tgt": plan.tgt,
                                        "refused": "INIT", "start": None,
                                        "dist": None})
                return
            if max(ages) > 2:
                self.plan_refused.append(
                    (plan.tick, "stale gated start age=%d" % max(ages)))
                self.plans_seen.append({"tick": plan.tick, "tgt": plan.tgt,
                                        "refused": "stale age=%d" % max(ages),
                                        "start": None, "dist": None})
                return
            start = [float(s) for s in starts]
            self.plans_seen.append({"tick": plan.tick, "tgt": plan.tgt,
                                    "refused": None, "start": list(start),
                                    "age": list(ages), "dist": None})
        else:
            start = [float(v) for v in raw_at_plan]
            self.plans_seen.append({"tick": plan.tick, "tgt": plan.tgt,
                                    "refused": None, "start": list(start),
                                    "dist": None})
        dist = []
        for ax in range(3):
            tgt = clamp(plan.tgt[ax], MIN_POS[ax], LIM[ax])
            self.plan_tgt[ax] = tgt
            self.plan_start[ax] = start[ax]
            self.plan_dist[ax] = tgt - start[ax]
            dist.append(tgt - start[ax])
            self.plan_dir[ax] = 1 if dist[ax] >= 0 else -1
            if dist[ax] == 0:
                self.plan_dir[ax] = 0
            self.plan_cur_dir[ax] = 1 if dist[ax] >= 0 else 0
            self.done[ax] = abs(dist[ax]) <= TOL[ax]
            self.cut[ax] = False
            self.still[ax] = 0
            self.redrive_budget[ax] = REDRIVE_BUDGET
            self.redrive_flag[ax] = False
            self.last_pos[ax] = start[ax]
            self.vel[ax] = 0.0
            self.state[ax] = "MOVING"
            self.settle_ms[ax] = 0.0
            self.settle_ref[ax] = start[ax]
            self.fault[ax] = False
            self.prev_raw[ax] = start[ax]
        self.plans_seen[-1]["dist"] = list(dist)
        tv = abs(dist[0]) / v_cruise(pct, dist[0] >= 0) * 1000.0
        th = abs(dist[1]) / h_cruise(pct) * 1000.0
        tt = abs(dist[2]) / t_cruise(pct) * 1000.0
        seg_t = max(tv, th, tt)
        if seg_t < 800.0:
            seg_t = 800.0
        self.seg_T = seg_t
        self.seg_start = plan.tick
        vv = abs(dist[0]) / (seg_t / 1000.0)
        self.cruise_duty[0] = clamp(8.0 + vv * 0.03, 12.0, 95.0)
        vh = abs(dist[1]) / (seg_t / 1000.0)
        self.cruise_duty[1] = clamp(15.0 + vh * 0.045, 18.0, 95.0)
        vt = abs(dist[2]) / (seg_t / 1000.0)
        self.cruise_duty[2] = clamp(20.0 + vt * 0.8, 24.0, 95.0)
        self.v_ramp0 = (abs(self.v_duty_prev)
                        if ((self.v_duty_prev > 0) == (dist[0] >= 0)) else 0.0)
        for ax in range(3):
            self.v_plan[ax] = abs(dist[ax]) / (seg_t / 1000.0) if seg_t > 0 else 0.0
        self.plan_active = True

    # -- per-tick duty (b1_axis_duty, :549-575) ---------------------------
    def axis_duty(self, ax, tick, progress, pos, accepted):
        """pos = consumed position (raw for old, gated for new).
        Returns signed duty.  Records transitions."""
        tgt = self.plan_tgt[ax]
        tol = TOL[ax]
        mult = 2.5 if ax == 1 else 1.5
        if self.logic == "old":
            return self._axis_duty_old(ax, tick, progress, pos)
        # ---- logic_new ----
        # Redrive test (plan section 3.4): signed undershoot on the gated
        # position, rem_along > tolerance.  NOTE: this is the plan's test,
        # NOT the old code's rem_along > tol*1.5 (V/T) / tol*2.5 (H).  The
        # old code's wider band accepts marginal dones (e.g. H 72 short
        # with tol 30); under the plan's test those re-drive instead, so
        # no out-of-tolerance done can latch while budget remains.
        if self.fault[ax]:
            return 0.0
        if self.done[ax]:
            # recoverable done: keep evaluating the gated position
            rem = tgt - pos
            rem_along = rem * self.plan_dir[ax] if self.plan_dir[ax] != 0 else rem
            if abs(rem) > tol:
                if rem_along > tol and self.redrive_budget[ax] > 0:
                    self.redrive_budget[ax] -= 1
                    self.done[ax] = False
                    self.cut[ax] = False
                    self.still[ax] = 0
                    self.settle_ms[ax] = 0.0
                    self.transitions.append(
                        (tick, ax, "redrive",
                         "done-reeval rem=%.0f budget_left=%d"
                         % (rem, self.redrive_budget[ax])))
                    # fall through to the drive computation below
                elif rem_along > tol:
                    # retry budget exhausted, still out of tolerance
                    self.fault[ax] = True
                    self.transitions.append(
                        (tick, ax, "fault",
                         "done-reeval retry-exhausted rem=%.0f" % rem))
                    return 0.0
                else:  # rem_along < -tol: genuine overshoot
                    self.fault[ax] = True
                    self.transitions.append(
                        (tick, ax, "fault", "overshoot rem=%.0f" % rem))
                    return 0.0
            else:
                return 0.0
        rem = tgt - pos
        direction = self.plan_dir[ax] if self.plan_dir[ax] != 0 else 1
        rem_along = rem * direction
        v_along = self.vel[ax] * direction
        if v_along < 0:
            v_along = 0.0
        coast_t = (0.05 if direction > 0 else 0.12) if ax == 0 else (
            0.70 if ax == 1 else 0.15)
        bias = 30.0 if ax == 0 else (20.0 if ax == 1 else 3.0)
        # predictive cut on the gated position; requires freshness age<=2
        gate_age = self.gates[ax].age
        if (not self.cut[ax] and (ax == 0 or v_along <= 220)
                and rem_along <= v_along * coast_t + bias
                and gate_age <= 2):
            self.cut[ax] = True
            self.settle_ms[ax] = 0.0
            self.settle_ref[ax] = pos
            self.transitions.append(
                (tick, ax, "cut", "rem_along=%.0f v_along=%.0f age=%d"
                 % (rem_along, v_along, gate_age)))
        if self.cut[ax]:
            # post-cut settle: gated change <=2 counts sustained >=500 ms
            dt_ms = self._tick_dt_ms(tick)
            if abs(pos - self.settle_ref[ax]) <= 2.0:
                self.settle_ms[ax] += dt_ms
            else:
                self.settle_ms[ax] = 0.0
                self.settle_ref[ax] = pos
            if self.settle_ms[ax] >= SETTLE_MS:
                if abs(rem) <= tol:
                    self.done[ax] = True
                    self.transitions.append(
                        (tick, ax, "done",
                         "settled rem=%.0f" % rem))
                elif rem_along > tol and self.redrive_budget[ax] > 0:
                    self.redrive_budget[ax] -= 1
                    self.cut[ax] = False
                    self.still[ax] = 0
                    self.settle_ms[ax] = 0.0
                    self.transitions.append(
                        (tick, ax, "redrive",
                         "settle rem=%.0f rem_along=%.0f budget_left=%d"
                         % (rem, rem_along, self.redrive_budget[ax])))
                elif rem_along < -tol:
                    self.fault[ax] = True
                    self.transitions.append(
                        (tick, ax, "fault", "overshoot rem=%.0f" % rem))
                elif self.redrive_budget[ax] <= 0:
                    self.fault[ax] = True
                    self.transitions.append(
                        (tick, ax, "fault",
                         "retry-exhausted rem=%.0f" % rem))
                # else: unreachable -- |rem| > tol implies |rem_along| > tol,
                # so one of the branches above always fires.
            return 0.0
        # drive path (same formulas as the old code, gated position)
        duty = self._drive_duty(ax, tick, progress, pos, rem_along)
        # stall detection: only on ticks with non-zero duty commanded,
        # frozen (not reset, not incremented) on a rejected sample
        if duty != 0.0 and accepted:
            if abs(pos - self.last_pos[ax]) <= 2.0:
                self.still[ax] += 1
            else:
                self.still[ax] = 0
            if self.still[ax] >= STILL_TICKS:
                if abs(rem) <= tol:
                    self.done[ax] = True
                    self.transitions.append(
                        (tick, ax, "done",
                         "still-at-target rem=%.0f" % rem))
                elif self.redrive_budget[ax] > 0:
                    self.redrive_budget[ax] -= 1
                    self.cut[ax] = False
                    self.still[ax] = 0
                    self.settle_ms[ax] = 0.0
                    self.transitions.append(
                        (tick, ax, "stall-retry",
                         "still=%d rem=%.0f budget_left=%d"
                         % (self.still[ax], rem, self.redrive_budget[ax])))
                else:
                    self.fault[ax] = True
                    self.transitions.append(
                        (tick, ax, "fault",
                         "stall-retry-exhausted rem=%.0f" % rem))
                    return 0.0
        if ax == 0:
            self.v_duty_prev = duty * direction
        return duty * direction

    def _axis_duty_old(self, ax, tick, progress, pos):
        """Verbatim structure of b1_axis_duty :549-575 on raw positions."""
        tgt = self.plan_tgt[ax]
        tol = TOL[ax]
        mult = 2.5 if ax == 1 else 1.5
        if self.done[ax]:
            return 0.0
        rem = tgt - pos
        direction = self.plan_dir[ax] if self.plan_dir[ax] != 0 else 1
        rem_along = rem * direction
        v_along = self.vel[ax] * direction
        if v_along < 0:
            v_along = 0.0
        coast_t = (0.05 if direction > 0 else 0.12) if ax == 0 else (
            0.70 if ax == 1 else 0.15)
        bias = 30.0 if ax == 0 else (20.0 if ax == 1 else 3.0)
        if (not self.cut[ax] and (ax == 0 or v_along <= 220)
                and rem_along <= v_along * coast_t + bias):
            self.cut[ax] = True
            self.transitions.append(
                (tick, ax, "cut", "rem_along=%.0f v_along=%.0f"
                 % (rem_along, v_along)))
        if self.cut[ax]:
            if abs(pos - self.last_pos[ax]) <= 2.0:
                self.still[ax] += 1
            else:
                self.still[ax] = 0
            if self.still[ax] >= 3:
                if abs(rem) <= tol:
                    self.done[ax] = True
                    self.transitions.append(
                        (tick, ax, "done", "rem=%.0f" % rem))
                elif (not self.redrive_flag[ax]
                        and rem_along > tol * mult):
                    self.redrive_flag[ax] = True
                    self.cut[ax] = False
                    self.still[ax] = 0
                    self.transitions.append(
                        (tick, ax, "redrive", "rem=%.0f" % rem))
                else:
                    self.done[ax] = True
                    self.transitions.append(
                        (tick, ax, "done", "no-redrive rem=%.0f" % rem))
            return 0.0
        duty = self._drive_duty(ax, tick, progress, pos, rem_along)
        if ax == 0:
            self.v_duty_prev = duty * direction
        return duty * direction

    def _drive_duty(self, ax, tick, progress, pos, rem_along):
        if ax == 0:
            ramp_t = 300.0 if self.plan_dist[0] >= 0 else 600.0
            ramp = (tick - self.seg_start) / ramp_t
            if ramp > 1.0:
                ramp = 1.0
            if ramp < 0.0:
                ramp = 0.0
            ref = self.plan_start[0] + progress * self.plan_dist[0]
            err = ref - pos
            duty = (self.v_ramp0
                    + (self.cruise_duty[0] - self.v_ramp0) * ramp
                    + clamp(err * 0.006, -6.0, 6.0))
            if duty < 0.0:
                duty = 0.0
        else:
            ref = self.plan_start[ax] + progress * self.plan_dist[ax]
            err = ref - pos
            duty = self.cruise_duty[ax] + clamp(err * 0.05, -10.0, 10.0)
        low = 30.0 if ax == 0 else (18.0 if ax == 1 else 28.0)
        cap = low + rem_along * 0.03
        if rem_along < 700.0 and duty > cap:
            duty = cap
        mind = 10.0 if ax == 0 else (15.0 if ax == 1 else 20.0)
        if 0.0 < duty < mind:
            duty = mind
        if duty > 95.0:
            duty = 95.0
        return duty

    def _tick_dt_ms(self, tick):
        # dt of the most recent BM gap (used for the settle clock); the
        # replica stores the last processed tick.
        return getattr(self, "_last_dt_ms", 100.0)

    # -- IsTargetReached --------------------------------------------------
    def _is_target_reached_old(self, pos):
        # :657-... raw positions; axis PAUSE on tolerance or overshoot
        # (current_direction is 0/1, so the direction<0 clause never fires)
        for ax in range(3):
            if self.state[ax] == "MOVING":
                if (abs(pos[ax] - self.plan_tgt[ax]) < TOL[ax]
                        or (self.plan_cur_dir[ax] > 0
                            and pos[ax] > self.plan_tgt[ax])):
                    self.prev_output[ax] = 0.0
                    self.state[ax] = "PAUSE"
        if all(s == "PAUSE" for s in self.state):
            return True
        if all(o == 0.0 for o in self.prev_output):
            return True
        return False

    def _is_target_reached_new(self, pos):
        # gated positions; all three done-via-gated-tolerance; no
        # all-outputs-0 clause (it would mask FAULT / retry states).
        return all(self.done[ax] and abs(pos[ax] - self.plan_tgt[ax]) <= TOL[ax]
                   for ax in range(3))

    # -- main loop ---------------------------------------------------------
    def run(self):
        log = self.log
        plan_by_row = {}
        for plan in log.plans:
            plan_by_row.setdefault(plan.row_index, []).append(plan)
        prev_tick = None
        for idx, row in enumerate(log.rows):
            tick = float(row.tick)
            dt_s = 0.1 if prev_tick is None else max(
                0.001, (tick - prev_tick) / 1000.0)
            self._last_dt_ms = dt_s * 1000.0
            # plans whose line precedes this row
            for plan in plan_by_row.get(idx, []):
                self.cur_plan_index += 1
                self.do_plan(plan)
            # per-tick read + velocity (raw, |dv|>=600 rejection, dv*10)
            consumed = [0.0, 0.0, 0.0]
            accepted = [True, True, True]
            reasons = [None, None, None]
            for ax in range(3):
                raw = float(row.pos[ax])
                if self.prev_raw[ax] is not None:
                    dv = raw - self.prev_raw[ax]
                    if abs(dv) < 600.0:
                        self.vel[ax] = dv * 10.0
                self.prev_raw[ax] = raw
                if self.logic == "new":
                    gated, ok, why = self.gates[ax].update(
                        raw, tick, dt_s, self.v_plan[ax], self.plan_dir[ax],
                        self.duty_prev_cmd[ax],
                        self.v_plan[ax] * dt_s)
                    consumed[ax] = (gated if gated is not None else raw)
                    accepted[ax] = ok
                    reasons[ax] = why
                else:
                    consumed[ax] = raw
            self.sample_verdicts.append(
                [(consumed[ax], accepted[ax], reasons[ax]) for ax in range(3)])
            self.vel_hist[tick] = tuple(self.vel)
            self.dir_hist[tick] = tuple(self.plan_dir)
            # progress + duty loop
            if self.plan_active:
                el = tick - self.seg_start
                progress = el / self.seg_T if self.seg_T > 0 else 1.0
                if progress > 1.0:
                    progress = 1.0
                if progress < 0.0:
                    progress = 0.0
                duties = [0.0, 0.0, 0.0]
                for ax in range(3):
                    d = self.axis_duty(ax, tick, progress, consumed[ax],
                                       accepted[ax])
                    duties[ax] = clamp(d, -100.0, 100.0)
                    self.prev_output[ax] = duties[ax]
                    if self.done[ax]:
                        self.state[ax] = "PAUSE"
                self.duty_prev_cmd = list(duties)
                for ax in range(3):
                    self.last_pos[ax] = consumed[ax]
                self.duty_rows.append((tick, tuple(duties)))
                # IsTargetReached -> FinishMotion
                if self.logic == "old":
                    finished = self._is_target_reached_old(consumed)
                else:
                    finished = self._is_target_reached_new(consumed)
                if finished:
                    self.finish_ticks.append(tick)
            else:
                self.duty_rows.append((tick, (0.0, 0.0, 0.0)))
                self.duty_prev_cmd = [0.0, 0.0, 0.0]
                for ax in range(3):
                    self.last_pos[ax] = consumed[ax]
            prev_tick = tick
        return self


# ---------------------------------------------------------------------------
# Assertion evaluation (R1-R9)
# ---------------------------------------------------------------------------

def _rows_in_window(log, t0, t1):
    return [i for i, r in enumerate(log.rows) if t0 <= r.tick <= t1]


def evaluate(log, replica, ref_mask, ref_cleaned):
    """Evaluate R1-R9 for one log + one replica.  Returns dict."""
    out = {}
    rows = log.rows
    n = len(rows)
    # ---- duty agreement with the log (replica fidelity, logic_old only) --
    agree = [0, 0, 0]
    total = [0, 0, 0]
    exact = [0, 0, 0]
    for idx, row in enumerate(rows):
        if idx >= len(replica.duty_rows):
            break
        _tick, duties = replica.duty_rows[idx]
        for ax in range(3):
            total[ax] += 1
            if abs(duties[ax] - row.out[ax]) <= 0.6:
                agree[ax] += 1
            if abs(duties[ax] - row.out[ax]) < 0.05:
                exact[ax] += 1
    out["duty_agreement"] = {
        AXES[ax]: {"agree_le_0.6": agree[ax], "exact": exact[ax],
                   "total": total[ax],
                   "agree_rate": (agree[ax] / total[ax] if total[ax] else 0.0)}
        for ax in range(3)}
    out["plan_refused"] = replica.plan_refused
    out["fault_ticks"] = {AXES[ax]: (replica.gates[ax].fault_tick
                                    if replica.logic == "new" else None)
                         for ax in range(3)}
    out["plans"] = replica.plans_seen
    out["finish_ticks"] = replica.finish_ticks
    # ---- transitions grouped ----
    trans = replica.transitions
    out["transitions"] = [{"tick": t, "axis": AXES[ax], "kind": k, "detail": d}
                          for (t, ax, k, d) in trans]
    return out


def _true_plan(log, ref_cleaned, plan):
    """Plan recomputed from the reference-true position at plan time."""
    idx = plan.row_index
    if idx <= 0:
        start = [ref_cleaned[ax][0] for ax in range(3)]
    else:
        start = [ref_cleaned[ax][idx - 1] for ax in range(3)]
    dist = []
    for ax in range(3):
        tgt = clamp(plan.tgt[ax], MIN_POS[ax], LIM[ax])
        dist.append(tgt - start[ax])
    return start, dist


def false_cut_done(replica, log, ref_cleaned):
    """False cut/done transitions (R6/R7).

    A transition is FALSE if the reference-true position at that tick
    does not satisfy the transition's condition under the TRUE plan
    (start = reference-true position at plan time), using the replica's
    own velocity for the cut threshold (cut fires when rem_along <=
    v_along*coast_t + bias, exactly as in b1_axis_duty).  This catches
    cuts fired only because a glitch corrupted the plan start/direction
    (the 149394 cut: true rem_along is +6027 under the true down-plan,
    so the cut condition is not met), as well as dones fired while the
    true position is out of tolerance.  Under logic_new a done can only
    latch with |rem| <= tol (the plan section 3.4 re-drive test is
    rem_along > tol, so any out-of-tolerance settle re-drives or
    faults instead of latching done), so an out-of-tolerance done is
    false by construction of the new logic.
    """
    false_list = []
    # 1671 burst windows (for attribution): [start_tick, end_tick + 500 ms]
    bursts = []
    i = 0
    rows = log.rows
    while i < len(rows):
        if rows[i].pos[0] == int(GLITCH_VALUE):
            j = i
            while j + 1 < len(rows) and rows[j + 1].pos[0] == int(GLITCH_VALUE):
                j += 1
            bursts.append((rows[i].tick, rows[j].tick + 500))
            i = j + 1
        else:
            i += 1
    plan_starts = [(plan.row_index, plan) for plan in log.plans]
    for (tick, ax, kind, detail) in replica.transitions:
        if kind not in ("cut", "done"):
            continue
        row_idx = next((i for i, r in enumerate(rows) if r.tick >= tick),
                       len(rows) - 1)
        active = None
        for (ri, plan) in plan_starts:
            if ri <= row_idx:
                active = plan
            else:
                break
        if active is None:
            continue
        _start, dist = _true_plan(log, ref_cleaned, active)
        true_pos = ref_cleaned[ax][row_idx]
        tgt = clamp(active.tgt[ax], MIN_POS[ax], LIM[ax])
        direction = 1 if dist[ax] >= 0 else -1
        if direction == 0:
            continue
        rem_along = (tgt - true_pos) * direction
        bias = 30.0 if ax == 0 else (20.0 if ax == 1 else 3.0)
        in_burst = any(t0 <= tick <= t1 for (t0, t1) in bursts)
        if kind == "cut":
            # replica's velocity/direction at this tick (the values the
            # device used in the cut condition)
            vel = replica.vel_hist.get(tick, (0.0, 0.0, 0.0))[ax]
            rep_dir = replica.dir_hist.get(tick, (0, 0, 0))[ax]
            if rep_dir == 0:
                rep_dir = direction
            v_along = vel * rep_dir
            if v_along < 0:
                v_along = 0.0
            if ax == 0:
                coast_t = 0.05 if rep_dir > 0 else 0.12
            elif ax == 1:
                coast_t = 0.70
            else:
                coast_t = 0.15
            if rem_along > v_along * coast_t + bias:
                false_list.append({"tick": tick, "axis": AXES[ax],
                                   "kind": kind,
                                   "true_rem_along": round(rem_along, 1),
                                   "threshold": round(v_along * coast_t + bias, 1),
                                   "in_burst_window": in_burst,
                                   "detail": detail})
        else:  # done
            if abs(true_pos - tgt) > TOL[ax]:
                false_list.append({"tick": tick, "axis": AXES[ax],
                                   "kind": kind,
                                   "true_err": round(true_pos - tgt, 1),
                                   "in_burst_window": in_burst,
                                   "detail": detail})
    return false_list


def _gate_stats(replica, log, ref_mask, ref_cleaned):
    """Per-log gate statistics (R8/R9).

    R8 false_reject: gate rejected a sample the reference calls clean.
    R9 false_accept (plan section 1.1): 1671 samples accepted while the
    true position was within D0 of 1671.  Two counts are reported:
      * operational -- accepted 1671-valued samples whose reference-true
        position differs from 1671 by MORE than one tolerance (a genuine
        glitch that got accepted).  This is the gate: > 0 = STOP.
      * literal -- accepted 1671-valued samples whose reference-true
        position is within D0 of 1671 (the plan's literal wording).  It
        also counts acceptances that are within tolerance of the truth
        (harmless, e.g. a 1671 blip accepted while the axis dwells at
        1700); those are reported, not gated on.
    Only the V axis carries the 1671 glitch (H/T never read 1671 in
    these logs), so H/T false_accept is 0 by definition; H/T
    acceptances of cleaner-flagged frozen reads are reported separately
    as a diagnostic (the gate is not designed to reject them -- the
    constant-value rule only rejects from the 3rd frozen sample).
    """
    stats = {"false_reject": {}, "false_accept": {},
             "false_accept_literal": {}, "rejected_total": {},
             "cleaner_flagged_accepted": {}}
    for ax in range(3):
        fr = 0
        fa = 0
        fa_lit = 0
        rej = 0
        cfa = 0
        for i, row in enumerate(log.rows):
            _gated, accepted, _why = replica.sample_verdicts[i][ax]
            if not accepted:
                rej += 1
                # INIT-phase samples (first N_INIT rows, gate not yet
                # armed) and fault_latched samples are not gate
                # decisions on live data; counting them as false
                # rejects would fail R8 by construction (5 per axis
                # per log from INIT alone).
                if _why in ("init", "fault_latched"):
                    continue
                if not ref_mask[ax][i]:
                    fr += 1
            else:
                if ref_mask[ax][i]:
                    cfa += 1
                    if ax == 0 and row.pos[ax] == int(GLITCH_VALUE):
                        true_pos = ref_cleaned[ax][i]
                        dt = _row_dt(log, i)
                        if abs(true_pos - GLITCH_VALUE) <= d0(ax, dt):
                            fa_lit += 1
                        if abs(true_pos - GLITCH_VALUE) > TOL[ax]:
                            fa += 1
        stats["false_reject"][AXES[ax]] = fr
        stats["false_accept"][AXES[ax]] = fa
        stats["false_accept_literal"][AXES[ax]] = fa_lit
        stats["rejected_total"][AXES[ax]] = rej
        stats["cleaner_flagged_accepted"][AXES[ax]] = cfa
    if replica.logic != "new":
        # logic_old consumes every raw sample: its false-accept is every
        # reference-glitch 1671 sample it consumed (all of them).
        for ax in range(3):
            stats["false_accept"][AXES[ax]] = sum(
                1 for i in range(len(log.rows))
                if ref_mask[ax][i] and ax == 0
                and log.rows[i].pos[ax] == int(GLITCH_VALUE))
            stats["false_accept_literal"][AXES[ax]] = stats["false_accept"][AXES[ax]]
            stats["false_reject"][AXES[ax]] = 0
            stats["rejected_total"][AXES[ax]] = 0
    return stats


def _assertions(results, logs, logic):
    """R1-R9 across logs for one logic.  Each entry: {pass, details}."""
    A = {}
    per = results["logics"][logic]
    run1 = logs["run1"]
    per1 = per["run1"]

    # ---- R1: both 1671 bursts in ticks 149006-149243 rejected (run 1) --
    win = _rows_in_window(run1, 149006, 149243)
    n_1671 = sum(1 for i in win if run1.rows[i].pos[0] == int(GLITCH_VALUE))
    rej = 0
    acc = 0
    rep1 = _REGISTRY.get((logic, "run1"))
    for i in win:
        _g, ok, _w = rep1.sample_verdicts[i][0]
        if run1.rows[i].pos[0] == int(GLITCH_VALUE):
            if ok:
                acc += 1
            else:
                rej += 1
    # NOTE: the plan states "rejected-sample count = 8 in that window".
    # The log contains exactly 4 BM rows in [149006,149243], all V=1671,
    # so the measured count is 4, not 8.  The assertion is evaluated on
    # the intent (both bursts fully rejected, 0 accepted); the plan's
    # "8" is recorded as a discrepancy, not silently redefined.
    A["R1"] = {
        "pass": bool(acc == 0 and rej == n_1671 and n_1671 > 0),
        "window": [149006, 149243],
        "bm_rows_in_window": len(win),
        "glitch_samples_in_window": n_1671,
        "rejected": rej,
        "accepted": acc,
        "plan_stated_rejected_count": 8,
        "count_discrepancy": "plan states 8; log has 4 BM rows in window",
    }

    # ---- R2/R3: 2042 plan start ~8069, distance 6027 (run 1) ------------
    plan2042 = None
    for p in per1["plans"]:
        if p["tgt"] == (2042, 0, 224) and p["start"] is not None:
            plan2042 = p
    if plan2042 is not None:
        start_v = plan2042["start"][0]
        dist_v = plan2042["dist"][0]
    else:
        start_v, dist_v = None, None
    A["R2"] = {
        "pass": bool(start_v is not None and abs(start_v - 8069) <= 10),
        "plan_start_V": start_v,
        "expected": 8069,
        "tolerance": 10,
        "plan_tick": plan2042["tick"] if plan2042 else None,
    }
    A["R3"] = {
        "pass": bool(dist_v is not None and abs(abs(dist_v) - 6027) <= 10),
        "distance_V": dist_v,
        "expected_abs": 6027,
    }

    # ---- R4: no cut / no done during ticks 149006-149394 (run 1) --------
    bad = [t for t in per1["transitions"]
           if 149006 <= t["tick"] <= 149394 and t["axis"] == "V"
           and t["kind"] in ("cut", "done")]
    A["R4"] = {
        "pass": len(bad) == 0,
        "window": [149006, 149394],
        "v_cut_done_in_window": bad,
        "all_axes_cut_done_in_window": [
            t for t in per1["transitions"]
            if 149006 <= t["tick"] <= 149394
            and t["kind"] in ("cut", "done")],
    }

    # ---- R5: re-drive within 3 ticks of first accepted post-glitch -----
    # sample; sustained drive, no done latch, rest of the 2042 segment.
    r5 = _eval_r5(run1, per1, logic)
    A["R5"] = r5

    # ---- R6: zero false cuts/dones on any 1671 burst, full run 1 -------
    A["R6"] = {
        "pass": len(per1["false_cut_done"]) == 0,
        "false_cut_done": per1["false_cut_done"],
        "log": "run1",
        "bm_rows": len(run1.rows),
    }
    # ---- R7: same over runs 2 and 3 -------------------------------------
    r7 = {}
    ok7 = True
    for name in ("run2", "run3"):
        fcd = per[name]["false_cut_done"]
        r7[name] = {"false_cut_done": fcd, "pass": len(fcd) == 0}
        ok7 = ok7 and len(fcd) == 0
    A["R7"] = {"pass": ok7, "per_log": r7}

    # ---- R8: false-reject count 0 on non-glitch samples -----------------
    r8 = {}
    ok8 = True
    for name in ("run1", "run2", "run3"):
        fr = per[name]["gate_stats"]["false_reject"]
        total = sum(fr.values())
        r8[name] = {"false_reject_per_axis": fr, "total": total,
                    "pass": total == 0}
        ok8 = ok8 and total == 0
    if logic == "old":
        # vacuously 0: logic_old has no gate and rejects nothing.
        r8["note"] = "vacuous for logic_old (no gate, nothing rejected)"
    A["R8"] = {"pass": ok8, "per_log": r8}

    # ---- R9: ambiguous-zone false-accept rate ---------------------------
    # Gate on the operational count (accepted 1671 whose true position
    # differs by > 1 tolerance); the plan-literal count is reported
    # alongside.  See _gate_stats for the two definitions.
    r9 = {}
    ok9 = True
    for name in ("run1", "run2", "run3"):
        fa = per[name]["gate_stats"]["false_accept"]
        fa_lit = per[name]["gate_stats"]["false_accept_literal"]
        total = sum(fa.values())
        total_lit = sum(fa_lit.values())
        r9[name] = {"false_accept_per_axis": fa, "total": total,
                    "false_accept_literal_per_axis": fa_lit,
                    "total_literal": total_lit,
                    "pass": total == 0}
        ok9 = ok9 and total == 0
    A["R9"] = {"pass": ok9, "per_log": r9,
               "gate": "false-accept > 0 on any log = STOP, revise constants"}
    return A


def _eval_r5(log, ev, logic):
    """R5 for run 1 / logic_new.  Uses the replica via a re-run hook.

    The caller passes the evaluated log dict; the replica itself is
    recovered from the module-level registry (see run_all)."""
    rep = _REGISTRY.get((logic, "run1"))
    if rep is None:
        return {"pass": False, "error": "replica not registered"}
    rows = log.rows
    # first accepted post-glitch V sample after tick 149243
    first_ok = None
    for i, row in enumerate(rows):
        if row.tick <= 149243:
            continue
        _g, ok, _w = rep.sample_verdicts[i][0]
        if ok:
            first_ok = (i, row.tick)
            break
    if first_ok is None:
        return {"pass": False, "error": "no accepted post-glitch V sample"}
    k, t0 = first_ok
    # non-zero V duty within 3 ticks (rows k..k+3)
    first_drive = None
    for j in range(k, min(k + 4, len(rep.duty_rows))):
        _t, duties = rep.duty_rows[j]
        if duties[0] != 0.0:
            first_drive = (j, _t, duties[0])
            break
    # end of the 2042 segment = next plan after the LAST 2042 plan
    # (the failure one).  There are two 2042 plans; taking the first
    # (break at first match) measures the wrong segment.
    seg_end_tick = None
    plans = ev["plans"]
    last2042 = None
    for pi, p in enumerate(plans):
        if p["tgt"] == (2042, 0, 224) and p["start"] is not None:
            last2042 = pi
    if last2042 is not None and last2042 + 1 < len(plans):
        seg_end_tick = plans[last2042 + 1]["tick"]
    if seg_end_tick is None:
        seg_end_tick = rows[-1].tick
    # sustained drive: no V done latch, zero-duty V ticks in (t0, seg_end]
    # -- except zero duty AFTER a V fault transition.  In open-loop
    # replay the recorded plant never moves (V frozen at 8069: the old
    # firmware gave it 0 duty), so the stall detector correctly fires:
    # stall-retry at 149594 (budget 2->1) and 150195 (1->0), then a
    # stall-retry-exhausted FAULT at 150495, after which duty is 0 by
    # the faulted state.  That fault is the expected open-loop outcome
    # for a frozen plant, not a failure to drive: the axis re-drove
    # (non-zero duty 149394-150395) and never latched done.  In closed
    # loop (L2 on board) the plant moves under the re-drive, the still
    # counter resets, and no fault occurs -- arrival is a closed-loop
    # property.  So R5 fails only on zero-duty ticks BEFORE the first
    # V fault, or on a done latch.
    done_latch = [t for t in ev["transitions"]
                  if t["axis"] == "V" and t["kind"] == "done"
                  and t0 < t["tick"] <= seg_end_tick]
    fault_ticks = [t for t in ev["transitions"]
                  if t["axis"] == "V" and t["kind"] == "fault"
                  and t0 < t["tick"] <= seg_end_tick]
    first_fault = fault_ticks[0]["tick"] if fault_ticks else None
    zero_duty = []
    for j in range(k, len(rows)):
        if rows[j].tick > seg_end_tick:
            break
        if first_fault is not None and rows[j].tick >= first_fault:
            break
        _t, duties = rep.duty_rows[j]
        if duties[0] == 0.0:
            zero_duty.append(_t)
    # recorded-position reach (open-loop limitation, reported, not gated):
    # the recorded V never enters 2042+-100 after the glitch in run 1.
    reach = [r.tick for r in rows
             if r.tick > t0 and abs(r.pos[0] - 2042) <= 100]
    return {
        "pass": bool(first_drive is not None and not done_latch
                     and len(zero_duty) == 0),
        "first_accepted_post_glitch_tick": t0,
        "first_nonzero_v_duty": (first_drive[1] if first_drive else None),
        "first_nonzero_v_duty_value": (first_drive[2] if first_drive else None),
        "ticks_after_accepted_sample": ((first_drive[0] - k)
                                        if first_drive else None),
        "segment_end_tick": seg_end_tick,
        "v_done_latch_in_segment": done_latch,
        "first_v_fault_tick": first_fault,
        "v_fault_in_segment": fault_ticks,
        "fault_note": ("open-loop stall fault: the recorded plant is "
                       "frozen at 8069, so the stall detector spends "
                       "the retry budget and faults; zero duty after "
                       "the fault is the faulted state, not a failure "
                       "to drive.  Closed-loop (L2) arrival is "
                       "separate."),
        "zero_v_duty_ticks_in_segment": zero_duty,
        "recorded_v_reaches_2042_pm100_after_glitch": (
            reach[0] if reach else None),
        "reach_note": ("open-loop replay: recorded positions are the "
                       "plant's response to the OLD firmware; in run 1 "
                       "the recorded V never enters 2042+-100 after the "
                       "glitch, so arrival cannot be shown from recorded "
                       "positions.  R5 is evaluated as re-drive + "
                       "sustained drive + no done latch; arrival is a "
                       "closed-loop property for L2 on board."),
    }


_REGISTRY = {}


def run_all(log_paths=None):
    """Load logs, run both logics, evaluate R1-R9. Returns result dict."""
    paths = dict(DEFAULT_LOGS)
    if log_paths:
        paths.update(log_paths)
    logs = {}
    for name, path in paths.items():
        logs[name] = LogData(path)
    results = {"logics": {}}
    for logic in ("old", "new"):
        per_log = {}
        for name, log in logs.items():
            replica = Replica(log, logic).run()
            _REGISTRY[(logic, name)] = replica
            ref_mask, ref_cleaned = reference_glitch_mask(log)
            ev = evaluate(log, replica, ref_mask, ref_cleaned)
            ev["false_cut_done"] = false_cut_done(replica, log, ref_cleaned)
            ev["gate_stats"] = _gate_stats(replica, log, ref_mask, ref_cleaned)
            per_log[name] = ev
        results["logics"][logic] = per_log
    results["assertions"] = {"old": _assertions(results, logs, "old"),
                             "new": _assertions(results, logs, "new")}
    return results


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="L1 offline replay harness")
    ap.add_argument("--out", default=None,
                    help="write full JSON result to this path")
    ap.add_argument("--logic", default="both", choices=["old", "new", "both"])
    args = ap.parse_args(argv)
    results = run_all()
    if args.logic != "both":
        keep = args.logic
        results = {"logics": {keep: results["logics"][keep]},
                   "assertions": results["assertions"]}
    text = json.dumps(results, indent=2, default=str)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        print("wrote %s" % args.out)
    else:
        print(text)
    return results


if __name__ == "__main__":
    main()
