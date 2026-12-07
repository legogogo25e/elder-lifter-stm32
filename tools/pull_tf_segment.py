#!/usr/bin/env python3
"""Pull one Geek TF log segment to a local file, page by page, and verify it.

TRANSPORT — READ THIS FIRST (honest finding, 2026-12-07)
--------------------------------------------------------
There is NO direct / bulk transport for TF log segments on this system:

* Board side (Geek firmware 1.0.3-beta.4e3b554, ``main/geek_tflog.c``):
  the only read path is the ``log.read`` Link command, capped board-side
  by ``TFLOG_REPLY_CAP 8192`` (``geek_tflog.c:45``) and paged by byte
  ``offset``. It returns whole lines only, plus ``next_offset``,
  ``file_size`` and ``eof``. There is no ``log.download`` / file-fetch
  command for TF segments, and ``log.list`` returns only the newest 16
  segments (and reads at most 64 directory entries, so on a card with
  hundreds of segments it may not even contain the segment you want).
* VM side: there is no CLI that invokes Link commands. ``/opt/hatch/bin``
  has no link/geek/device CLI; the daemon websocket
  (``ws://198.19.0.1:18789/``) is unreachable from the exec sandbox
  (TCP blocked, ``Operation not permitted``) and unauthenticated there
  (no ``JARVIS_JWT_TOKEN``); the daemon HTTP-API socket path from the
  environment does not exist inside the sandbox mount namespace; the
  sandbox API socket answers ``route not allowed`` for every device
  route probed. The production relay (``rsp_bridge.py``) carries only
  the live UART stream (mux channel 2) and GDB RSP (channel 1) — TF
  log (mux type 0x03) is explicitly reserved and refused, and it is a
  live stream anyway, not the on-card segment files.

So the ONLY transport is the agent's ``device.invoke log.read`` — the
same paged channel as the old method. This script does NOT fake a
direct pull: it is a pull *driver + verifier* that makes the paged
transport mechanical, parallelisable and code-verified:

* Pages may arrive in ANY order and may OVERLAP. The driver writes
  each page's bytes at its absolute file offset, checks overlapping
  bytes agree, tracks coverage, and only declares the pull complete
  when bytes ``[0, file_size)`` are fully covered. That is what makes
  parallel fetching safe: the agent can issue ``log.read`` for fixed
  stride offsets (default stride 8000 < the 8192 cap, so consecutive
  pages always overlap) in one parallel batch instead of chaining
  ``next_offset`` one page per agent turn.
* The agent never reads, parses or verifies page content: it relays
  each ``log.read`` result envelope verbatim to this script's stdin
  (one JSON object per line). All parsing, assembly and verification
  happen here, on disk.
* Expected size comes from the device itself (``file_size`` in every
  ``log.read`` reply; ``--expected-bytes`` may pin it from ``log.list``
  / ``log.rotate`` instead). Nothing is hardcoded.

Transcription warning (learned live, 2026-12-07): the agent relaying
page bytes by hand WILL eventually mistype a digit — same-length slips
(e.g. writing an ``err`` value copied from the neighbouring line) pass
the byte-length check, the overlap check (they sit mid-page) and even
JSON/monotonicity validation. Two defences are built in: (1) the
overlap check still catches any slip inside the ~90-190 bytes where
two pages overlap, and a re-fed page can repair a bad one with
``--repair`` (the differing ranges are logged); (2) the verifier checks
the firmware's structural invariant ``err == tgt - pos`` on every BM
row and every axis, which catches slips in 9 of the 13 BM fields
(tick/uptime monotonicity covers 2 more; only the 3 ``out`` fields have
no hard invariant — a residual risk, stated, not hidden).

Usage (agent loop)::

    # 1. keep the board alive first (see repo AGENTS.md section 9 item 9):
    #    device.invoke serial.write {"data": "debug:1\\n"}
    # 2. confirm the segment is closed (log.status -> current segment seq):
    #    only CLOSED segments are reliably readable; this script refuses
    #    the currently-writing segment unless --allow-open is given.
    # 3. fetch pages in parallel batches, e.g. offsets 0,8000,16000,...
    #    device.invoke log.read {"seq": 1246, "offset": <off>}
    # 4. feed every result envelope verbatim to this script:
    #    python3 tools/pull_tf_segment.py --seq 1246 --out /tmp/seg1246.log \\
    #        --current-seq 1252 < envelopes.jsonl
    #    Repeat step 3-4 until the script reports coverage complete.
    #    State is kept in <out>.pull-state.json, so an interrupted pull
    #    resumes from the missing ranges (the script prints them).

Verification (runs automatically on completion, or standalone with
``--verify-only``): total bytes == expected size; every non-empty line
is valid JSON; record ``uptime_ms`` monotonic non-decreasing; BM tick
monotonic non-decreasing; every ``BM,`` line matches the full 13-field
pattern; no ``dropped`` records; at most one boot id. Prints a
PASS/FAIL summary and exits non-zero on any failure. Also prints a
short summary (lines, BM rows, time range) so the agent can check the
pull without reading the file.

Exit codes: 0 PASS (pull complete + verified); 1 verification FAILED;
2 refused (open segment, or bad arguments); 3 incomplete pull
(missing ranges printed, resumable).
"""

import argparse
import json
import os
import re
import sys
import time

PAGE_STRIDE_DEFAULT = 8000
REPLY_CAP = 8192  # board-side TFLOG_REPLY_CAP; stride must stay below it
BM_RE = re.compile(
    r"BM,(\d+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),"
    r"([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+),"
    r"([\d.\-]+)"
)


def log_msg(msg):
    print(msg, flush=True)


# --------------------------------------------------------------------------
# coverage tracking
# --------------------------------------------------------------------------

def merge_intervals(intervals):
    """Merge a list of [start, end) intervals; return sorted, disjoint list."""
    if not intervals:
        return []
    ivs = sorted((int(a), int(b)) for a, b in intervals if b > a)
    out = [list(ivs[0])]
    for a, b in ivs[1:]:
        if a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def missing_ranges(intervals, total):
    """Ranges of [0, total) not covered by intervals."""
    missing = []
    cur = 0
    for a, b in merge_intervals(intervals):
        if a > cur:
            missing.append([cur, a])
        cur = max(cur, b)
    if cur < total:
        missing.append([cur, total])
    return missing


# --------------------------------------------------------------------------
# verification
# --------------------------------------------------------------------------

def verify_file(path, expected_bytes):
    """Verify an assembled segment file. Returns (ok, report_dict)."""
    checks = {}
    report = {"path": path, "expected_bytes": expected_bytes}
    size = os.path.getsize(path)
    report["bytes"] = size
    checks["bytes_match"] = (size == expected_bytes)

    lines = 0
    bm_rows = 0
    malformed_bm = 0
    bm_err_bad = 0
    first_bm_err_line = None
    dropped = 0
    first_bad_json = None
    uptimes = []
    bm_ticks = []
    first_wall = last_wall = None
    first_uptime = last_uptime = None
    boot_ids = set()
    segment_starts = 0
    bad_uptime_order = 0
    bad_bm_order = 0
    prev_uptime = None
    prev_tick = None

    with open(path, encoding="utf-8", errors="strict") as f:
        for lineno, raw in enumerate(f, 1):
            line = raw.strip()
            if not line:
                continue
            lines += 1
            try:
                rec = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                if first_bad_json is None:
                    first_bad_json = lineno
                continue
            if not isinstance(rec, dict):
                if first_bad_json is None:
                    first_bad_json = lineno
                continue
            rtype = rec.get("type")
            if rtype == "segment_start":
                segment_starts += 1
                if rec.get("boot_id") is not None:
                    boot_ids.add(rec.get("boot_id"))
            if rtype == "dropped":
                dropped += 1
            up = rec.get("uptime_ms")
            if isinstance(up, (int, float)):
                if prev_uptime is not None and up < prev_uptime:
                    bad_uptime_order += 1
                prev_uptime = up
                if first_uptime is None:
                    first_uptime = up
                last_uptime = up
                uptimes.append(up)
            wall = rec.get("wall_time")
            if isinstance(wall, str):
                if first_wall is None:
                    first_wall = wall
                last_wall = wall
            text = rec.get("text", "")
            if isinstance(text, str) and "BM," in text:
                m = BM_RE.search(text)
                if m:
                    tick = int(m.group(1))
                    if prev_tick is not None and tick < prev_tick:
                        bad_bm_order += 1
                    prev_tick = tick
                    bm_rows += 1
                    # Structural invariant of the firmware's BM output:
                    # err == tgt - pos on every axis. Catches same-length
                    # transcription slips in pos/tgt/err that byte counts
                    # and monotonicity cannot see.
                    v = [float(x) for x in m.groups()]
                    for ax in range(3):
                        pos, tgt, err = v[1 + 4 * ax], v[2 + 4 * ax], v[4 + 4 * ax]
                        if abs(err - (tgt - pos)) > 0.05:
                            bm_err_bad += 1
                            if first_bm_err_line is None:
                                first_bm_err_line = lineno
                            break
                else:
                    malformed_bm += 1

    report.update({
        "lines": lines,
        "bm_rows": bm_rows,
        "malformed_bm_lines": malformed_bm,
        "bm_err_inconsistent": bm_err_bad,
        "first_bm_err_line": first_bm_err_line,
        "dropped_records": dropped,
        "segment_starts": segment_starts,
        "distinct_boot_ids": len(boot_ids),
        "first_bad_json_line": first_bad_json,
        "uptime_nonmonotonic": bad_uptime_order,
        "bm_tick_nonmonotonic": bad_bm_order,
        "first_wall_time": first_wall,
        "last_wall_time": last_wall,
        "first_uptime_ms": first_uptime,
        "last_uptime_ms": last_uptime,
    })
    checks["all_json_valid"] = first_bad_json is None
    checks["uptime_monotonic"] = bad_uptime_order == 0
    checks["bm_tick_monotonic"] = bad_bm_order == 0
    checks["bm_fields_complete"] = malformed_bm == 0
    checks["bm_err_consistent"] = bm_err_bad == 0
    checks["no_dropped_records"] = dropped == 0
    checks["single_boot"] = len(boot_ids) <= 1
    report["checks"] = checks
    ok = all(checks.values())
    report["verdict"] = "PASS" if ok else "FAIL"
    return ok, report


def print_report(report):
    c = report["checks"]
    log_msg(f"verdict: {report['verdict']}")
    log_msg(f"  bytes: {report['bytes']} (expected {report['expected_bytes']})"
            f"  [{'ok' if c['bytes_match'] else 'FAIL'}]")
    log_msg(f"  lines: {report['lines']}  BM rows: {report['bm_rows']}")
    log_msg(f"  time range: uptime_ms {report['first_uptime_ms']}.."
            f"{report['last_uptime_ms']}  wall {report['first_wall_time']}.."
            f"{report['last_wall_time']}")
    log_msg(f"  all lines valid JSON: {'ok' if c['all_json_valid'] else 'FAIL'}"
            + ("" if c['all_json_valid']
               else f" (first bad line {report['first_bad_json_line']})"))
    log_msg(f"  uptime monotonic: {'ok' if c['uptime_monotonic'] else 'FAIL'}"
            f" ({report['uptime_nonmonotonic']} reversals)")
    log_msg(f"  BM tick monotonic: {'ok' if c['bm_tick_monotonic'] else 'FAIL'}"
            f" ({report['bm_tick_nonmonotonic']} reversals)")
    log_msg(f"  BM fields complete: {'ok' if c['bm_fields_complete'] else 'FAIL'}"
            f" ({report['malformed_bm_lines']} malformed)")
    log_msg(f"  BM err == tgt-pos: {'ok' if c['bm_err_consistent'] else 'FAIL'}"
            f" ({report['bm_err_inconsistent']} inconsistent"
            + ("" if c['bm_err_consistent']
               else f", first at line {report['first_bm_err_line']}") + ")")
    log_msg(f"  no dropped records: {'ok' if c['no_dropped_records'] else 'FAIL'}"
            f" ({report['dropped_records']} dropped)")
    log_msg(f"  single boot: {'ok' if c['single_boot'] else 'FAIL'}"
            f" ({report['distinct_boot_ids']} boot ids,"
            f" {report['segment_starts']} segment_start records)")


# --------------------------------------------------------------------------
# pull driver
# --------------------------------------------------------------------------

def load_state(state_path, seq):
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            st = json.load(f)
        if st.get("seq") != seq:
            raise ValueError(
                f"state file {state_path} is for seq {st.get('seq')}, "
                f"not {seq}; delete it or use a different --state")
        return st
    return {"seq": seq, "file_size": None, "expected_bytes": None,
            "pages": 0, "intervals": [], "started_at": time.time()}


def save_state(state_path, st):
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=2)
    os.replace(tmp, state_path)


def diff_ranges(a, b, base):
    """Ranges (absolute offsets) where equal-length bytes a, b differ."""
    out = []
    start = None
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            if start is None:
                start = i
        elif start is not None:
            out.append([base + start, base + i])
            start = None
    if start is not None:
        out.append([base + start, base + len(a)])
    return out


def feed_page(st, out_f, env, repair=False):
    """Write one log.read result envelope into the output file at its offset.

    Returns (page_bytes, eof). Raises ValueError on any inconsistency.
    With repair=True, a re-fetched page (fresh from the device, the
    ground truth) may overwrite bytes already on disk; the differing
    ranges are recorded in the state. Use it ONLY to fix a page that a
    previous feed mangled in transit — never as the default path, or a
    mangled re-feed could overwrite good bytes.
    """
    if not isinstance(env, dict):
        raise ValueError("envelope is not a JSON object")
    if env.get("ok") is not True:
        raise ValueError(f"device returned an error envelope: {env}")
    if env.get("seq") != st["seq"]:
        raise ValueError(f"envelope seq {env.get('seq')} != {st['seq']}")
    offset = env.get("offset")
    next_offset = env.get("next_offset")
    file_size = env.get("file_size")
    text = env.get("text")
    if not isinstance(offset, (int, float)) or not isinstance(next_offset, (int, float)):
        raise ValueError(f"envelope lacks numeric offset/next_offset: {env}")
    if not isinstance(file_size, (int, float)) or not isinstance(text, str):
        raise ValueError("envelope lacks file_size/text")
    offset, next_offset, file_size = int(offset), int(next_offset), int(file_size)
    if next_offset < offset:
        raise ValueError(f"next_offset {next_offset} < offset {offset}")
    if st["file_size"] is None:
        st["file_size"] = file_size
    elif st["file_size"] != file_size:
        raise ValueError(
            f"file_size changed mid-pull: {st['file_size']} -> {file_size}"
            " (segment still being written? refuse to mix sizes)")
    if st["expected_bytes"] is not None and file_size != st["expected_bytes"]:
        raise ValueError(
            f"device file_size {file_size} != expected {st['expected_bytes']}")
    data = text.encode("utf-8")
    if offset + len(data) != next_offset:
        raise ValueError(
            f"page byte length {len(data)} != next_offset-offset "
            f"{next_offset - offset} at offset {offset} "
            "(envelope text was mangled in transit; re-fetch this page)")
    # Overlap check: bytes already on disk in the intersection of this
    # page with previously covered intervals must agree exactly.
    already_covered = any(a <= offset and next_offset <= b
                          for a, b in st["intervals"])
    for a, b in st["intervals"]:
        lo = max(a, offset)
        hi = min(b, next_offset)
        if lo < hi:
            out_f.seek(lo)
            existing = out_f.read(hi - lo)
            new = data[lo - offset:hi - offset]
            if existing != new:
                diffs = diff_ranges(existing, new, lo)
                if not repair:
                    raise ValueError(
                        f"overlapping page at offset {offset} disagrees "
                        f"with bytes already on disk; differing ranges: "
                        f"{diffs} (first diff at {diffs[0][0]}). One of "
                        "the two feeds was mangled in transit: re-fetch "
                        "the suspect page fresh from the device and "
                        "re-feed it with --repair")
                log_msg(f"REPAIR: overwriting differing ranges {diffs} "
                        f"in [{lo}, {hi}) with freshly re-fetched bytes")
                st.setdefault("repairs", []).append(
                    {"offset": offset, "ranges": diffs})
    out_f.seek(offset)
    out_f.write(data)
    out_f.flush()
    st["intervals"] = merge_intervals(st["intervals"] + [[offset, next_offset]])
    if not already_covered:
        st["pages"] += 1
    return len(data), bool(env.get("eof"))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pull a Geek TF log segment to disk (paged log.read "
                    "transport) and verify it.")
    ap.add_argument("--seq", type=int, required=True,
                    help="segment sequence number")
    ap.add_argument("--out", required=True, help="output file path")
    ap.add_argument("--expected-bytes", type=int, default=None,
                    help="expected total bytes (from log.list/log.rotate); "
                         "if omitted, taken from the first page's file_size")
    ap.add_argument("--current-seq", type=int, default=None,
                    help="currently-writing segment seq from log.status; "
                         "pulling it is refused unless --allow-open")
    ap.add_argument("--allow-open", action="store_true",
                    help="allow pulling the currently-writing segment "
                         "(UNRELIABLE: size is a moving target; the pull "
                         "can only be verified against the file_size seen "
                         "at pull time)")
    ap.add_argument("--repair", action="store_true",
                    help="allow a freshly re-fetched page to overwrite "
                         "bytes already on disk (only for fixing a page a "
                         "previous feed mangled in transit; the differing "
                         "ranges are logged and recorded in the state)")
    ap.add_argument("--state", default=None,
                    help="state file (default <out>.pull-state.json)")
    ap.add_argument("--stride", type=int, default=PAGE_STRIDE_DEFAULT,
                    help="fetch stride for parallel paging (default 8000; "
                         "must stay below the board 8192 reply cap)")
    ap.add_argument("--plan", action="store_true",
                    help="print the fetch plan (offsets) and exit; needs "
                         "--expected-bytes")
    ap.add_argument("--verify-only", default=None,
                    help="verify an already-assembled file and exit")
    args = ap.parse_args(argv)

    if args.verify_only:
        if args.expected_bytes is None:
            ap.error("--verify-only needs --expected-bytes")
        ok, report = verify_file(args.verify_only, args.expected_bytes)
        print_report(report)
        return 0 if ok else 1

    if args.stride >= REPLY_CAP or args.stride <= 0:
        ap.error(f"--stride must be in 1..{REPLY_CAP - 1}")

    if args.current_seq is not None and args.seq == args.current_seq \
            and not args.allow_open:
        log_msg(f"REFUSED: seq {args.seq} is the currently-writing segment "
                f"(log.status segment={args.current_seq}). Only closed "
                "segments are reliably readable: rotate first "
                "(log.rotate) or wait for it to close. Re-run with "
                "--allow-open only if you accept an unverifiable pull.")
        return 2
    if args.current_seq is not None and args.seq == args.current_seq:
        log_msg("WARNING: pulling the currently-writing segment "
                f"(seq {args.seq}); size is a moving target, verification "
                "is against the file_size seen during this pull only.")

    if args.plan:
        if args.expected_bytes is None:
            ap.error("--plan needs --expected-bytes")
        offs = list(range(0, args.expected_bytes, args.stride))
        log_msg(f"# fetch plan for seq {args.seq}, "
                f"{args.expected_bytes} bytes, stride {args.stride}")
        log_msg(f"# {len(offs)} pages; issue log.read for each offset in "
                "parallel batches, then feed the envelopes to this script")
        for o in offs:
            log_msg(str(o))
        return 0

    state_path = args.state or (args.out + ".pull-state.json")
    try:
        st = load_state(state_path, args.seq)
    except (ValueError, json.JSONDecodeError) as e:
        log_msg(f"ERROR: {e}")
        return 2
    if args.expected_bytes is not None:
        if st["expected_bytes"] is None:
            st["expected_bytes"] = args.expected_bytes
        elif st["expected_bytes"] != args.expected_bytes:
            log_msg(f"ERROR: --expected-bytes {args.expected_bytes} != "
                    f"state {st['expected_bytes']}")
            return 2
    if st["file_size"] is not None and st["expected_bytes"] is not None \
            and st["file_size"] != st["expected_bytes"]:
        log_msg(f"ERROR: device file_size {st['file_size']} != expected "
                f"{st['expected_bytes']}")
        return 2

    log_msg(f"transport: agent device.invoke log.read (paged, {REPLY_CAP} B "
            "cap, board-side) — no direct bulk API exists; see script header")
    log_msg(f"pull: seq {args.seq} -> {args.out} "
            f"(resuming at {st['pages']} pages, "
            f"{sum(b - a for a, b in st['intervals'])} bytes covered)"
            if st["pages"] else
            f"pull: seq {args.seq} -> {args.out}")
    t0 = time.time()
    n_env = 0
    try:
        # NB: "r+b"/"w+b", NOT "a+b": append mode forces every write to
        # EOF regardless of seek(), which would corrupt out-of-order pages.
        out_f = open(args.out, "r+b" if os.path.exists(args.out) else "w+b")
    except OSError as e:
        log_msg(f"ERROR: cannot open {args.out}: {e}")
        return 2
    try:
        for raw in sys.stdin:
            raw = raw.strip()
            if not raw:
                continue
            n_env += 1
            try:
                env = json.loads(raw)
            except json.JSONDecodeError as e:
                log_msg(f"ERROR: stdin line {n_env} is not valid JSON: {e}")
                return 2
            try:
                nbytes, _eof = feed_page(st, out_f, env, repair=args.repair)
            except ValueError as e:
                log_msg(f"ERROR: page {n_env}: {e}")
                return 2
            log_msg(f"page {st['pages']}: offset {env['offset']} "
                    f"+{nbytes} B -> next {env['next_offset']}")
            save_state(state_path, st)
    finally:
        out_f.close()

    total = st["file_size"]
    if total is None:
        log_msg("no pages fed; nothing to do (feed log.read envelopes on stdin)")
        return 3
    missing = missing_ranges(st["intervals"], total)
    covered = total - sum(b - a for a, b in missing)
    log_msg(f"fed {n_env} envelopes, {st['pages']} pages total; "
            f"covered {covered}/{total} bytes in "
            f"{time.time() - t0:.1f}s this run")
    if st.get("repairs"):
        log_msg(f"note: {len(st['repairs'])} repair overwrite(s) applied "
                f"(see state file): {st['repairs']}")
    if missing:
        log_msg(f"INCOMPLETE: {len(missing)} missing range(s):")
        for a, b in missing:
            log_msg(f"  missing [{a}, {b}) — fetch log.read offset {a} "
                    f"(stride {args.stride})")
        return 3
    expected = st["expected_bytes"] or total
    ok, report = verify_file(args.out, expected)
    print_report(report)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
