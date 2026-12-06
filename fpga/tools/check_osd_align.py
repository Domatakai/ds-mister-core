#!/usr/bin/env python3
"""Where the OSD's line starts, and whether the cut moves it.

`tb/tb_osd_align.sv` drives frames into a tree `osd` and prints, per output
line, how many pixels the OSD covered and the first and last column it landed
on. This builds two variants of `sys/osd.v` from one source:

  head   the file as the tree has it
  stage  the same file plus docs/osd-cut.patch, which registers the compare
         that starts the line against `h_osd_start - 1` so the one added flop
         delays the register and not the pixel

and requires their traces to be identical at two line widths. The widths are
what makes the second claim checkable: the OSD's edge follows the module's own
arithmetic, `((dsp_width - osd_w) >> 1) - 2`, so 128 more active pixels must
move it by 64. A cut that shifted the picture would still draw 256 pixels on
every line, so the per-line checks in the bench cannot see it -- the trace
comparison is what does.

Two wrong cuts are built the same way and must fail that comparison: one that
compares against `h_osd_start` (a pixel late) and one against
`h_osd_start - 2` (a pixel early). A check that passes them proves nothing.

The last pair is the one the ladder needs and the trace comparison cannot
carry: ascal's output stage delays every port by one enabled clock, so the
whole stream `osd` sees is one clock late. The bench runs the tree twice more
with a register in front of the module's inputs -- once on all four signals,
which must leave every line's drawn columns and the picture where they were,
and once on the data alone, which must move them. The data runs are the
control, and there are three of them: one, two and three registers, each one
column further from the overlay.

The module has no reset. `osd_en`, `f1`, `osd_de` and (in the stage)
`osd_start` are X in simulation and a device powers up with them at zero, so
every variant gets the same power-up rewrite before it is compiled. `osd_de`
is there because while it is X the first three drawn lines come out X, which
the video runs used to lose by accident: their composite value prints as
letters and the row pattern skips them. It is applied to all of them, which
is why it cannot hide a difference between them; the bench also has to disable
the OSD before enabling it, because `osd_enable` is only written by a command.

The last group is the picture. Every run above drives `din` at zero, so it
cannot tell an overlay drawn over video from one drawn over nothing. A bar of
white on black goes in on every line, and the bench prints what survived: the
bar stays exactly the bar, the rest of the line is still the background, and
the overlay's pixels are the one composite value the module's own rule gives
(`{1, 1, OSD_COLOR[n], din[7:3]}` per channel, read from the source here).
A second bar starts inside the overlay, so the composite and the video meet
within one bar: what the overlay covers is the composite, what it does not
is still the bar. A third, at column 200, is wholly inside the overlay and
must leave no picture pixel at all. The picture's one-column lag is `PIC_LAG`
in the bench, printed once per run and read here, so the two files cannot
drift apart. The rows are asked too: the bench runs at 60, 128, 129, 260,
319, 320, 480, 639, 640, 960, 1279 and 1280 lines, and the overlay must
cover one contiguous centred run, half as many rows at two per line in a
frame no taller than twice its height and all of them one per line above
that -- so 128/129 pin the `half` comparison, 319/320 pin `v_cnt < 320`,
639/640 the third, and 1279/1280 the branch above all four thresholds, at
five lines per row. 480 and 960 sit inside the ladder at two and four. The
rows depend on `v_cnt`, not on the line width, so they run at 320 wide.
`--quick` asks only 60, 319 and 320 -- the `half` branch and both sides of
`v_cnt < 320` -- and cannot see 129, 260, 480, 639/640, 960, 1279/1280 or
any step above the first, so it is not the release gate. `--rows` asks the
row frames and the enable's parity and nothing else; `--pictures` asks the
picture runs and their controls and nothing else. Neither mode is the
release gate: a release needs the whole file, since the two halves share
the tree they are asked of. Asking for both modes runs both, on one build.
The module's height and its `v_cnt` ladder are recorded here as the shipped
design, so a change to either is a failure and not a quiet move of every
expectation with it -- that check runs before the first build, and the run
stops if it fails. The
drawn frames are asserted too: the last two of the bench's
`SETTLE + FRAMES`, and with one settle frame more exactly one, at
`SETTLE + FRAMES + 1` in that run's numbering -- `f1`'s parity showing
itself, since the enable only shifts on
the frames where the old `f1` is low. The ladder's file draws the same rows
at 260 and at 128, and `OSD_COLOR` is swept over all eight values on a dark
level, where each value has its own composite, so every colour bit is
checked on its own. The
distance between the bar and the overlay is the claim: it is the same in the
tree, in the tree one clock late -- which is the ladder's shape -- and in the
ladder's own file, so the whole-stream delay leaves it where the tree has it.
A control that delays the picture alone must move it: one, two and three bench
registers on the picture are walked in turn, and each must move the bar one
column further from the overlay. The bench gives `din` half a clock of setup
before the edge that samples it, which is what makes a register one column.
A variant that masks the picture's low bits is the second control and must be
rejected, or the check is not looking at the pixels.

  python tools/check_osd_align.py
  python tools/check_osd_align.py --keep      # leave the build tree behind
  python tools/check_osd_align.py --quick     # three row frames, not twelve
  python tools/check_osd_align.py --rows      # the rows and the parity
  python tools/check_osd_align.py --pictures  # the picture runs only
"""

import functools
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

FPGA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OSD = os.path.join(FPGA, "sys", "osd.v")
PATCH = os.path.join(FPGA, "docs", "osd-cut.patch")
TB = os.path.join(FPGA, "tb", "tb_osd_align.sv")

WIDTHS = [512, 640]
SHIFT = (WIDTHS[1] - WIDTHS[0]) // 2
LINES = 60            # the frame the bench runs unless a check needs taller
TALL = 260            # tall enough for one OSD row per line, 64 of them
WIDE = 480            # tall enough to take the multiscan 1 branch
ROWS_WIDTH = 320      # the rows do not depend on the line width, and 320
                      # wide is a third less simulation than 512
ROWS = (LINES, 128, 129, TALL, 319, 320, WIDE, 639, 640, 960, 1279, 1280)
QUICK_ROWS = (LINES, 319, 320)    # what --quick still asks of the rows: the
                                  # `half` branch and both sides of the
                                  # first threshold, for less than 960 alone
SETTLE = 1            # frames before the menu is enabled, in the bench
FRAMES = 4            # frames the menu registers run for, in the bench


VIDEO = 0xFFFFFF      # the bar the video runs drive into din
MARK_AT = 40          # where it starts in the line, left of the overlay
MARK_W = 32           # and how many pixels it is
EDGE_AT = 376         # a second bar, this one starting inside the overlay
BAND_AT = 200         # a bar wholly inside it: none of it survives as video
GROUND = 0x000000     # what the overlay is drawn over in the bar runs
DIM = 0x080808        # a dark level for the colour sweep: every OSD_COLOR
                      # value gives it a different composite

POWER_UP = [
    ("\treg  [1:0] osd_en;", "\treg  [1:0] osd_en = 2'b00;"),
    ("\treg        f1;", "\treg        f1 = 1'b0;"),
    ("\treg        osd_start;", "\treg        osd_start = 1'b0;"),
    ("reg  [2:0] osd_de;", "reg  [2:0] osd_de = 3'b000;"),
]

CONTROL = [
    ("one pixel late", ("- 1'd1;", "- 1'd0;")),
    ("one pixel early", ("- 1'd1;", "- 2'd2;")),
]

ROW = re.compile(r"^line (\d+) de (\d+) osd (\d+) first (-?\d+) last (-?\d+)$")
EDGE = re.compile(r"^left_edge (-?\d+) width (\d+) drawn (\d+)$")
VROW = re.compile(
    r"^video line (\d+) de (\d+) mk (\d+) bg (\d+) osd (\d+) mfirst"
    r" (-?\d+) mlast (-?\d+) first (-?\d+) last (-?\d+) oval ([0-9a-f]+)"
    r" vary (\d+)$")


def osd_colour():
    """The module's OSD_COLOR, as the number the mixing rule uses."""
    found = re.search(r"parameter\s+OSD_COLOR\s*=\s*3'd(\d+)",
                      osd_source())
    if not found:
        sys.exit("check_osd_align: no OSD_COLOR in %s" % OSD)
    return int(found.group(1))


@functools.lru_cache(maxsize=None)
def osd_source():
    """`sys/osd.v`, read once: it cannot change while a run is going."""
    return read(OSD)


def osd_height():
    """The module's OSD_HEIGHT, the number of rows the overlay has."""
    found = re.search(r"localparam\s+OSD_HEIGHT\s*=\s*12'd(\d+)",
                      osd_source())
    if not found:
        sys.exit("check_osd_align: no OSD_HEIGHT in %s" % OSD)
    return int(found.group(1))


def osd_thresholds():
    """The module's `v_cnt` comparison points, which pick the multiscan."""
    return [int(x) for x in re.findall(r"\bv_cnt\s*<\s*(\d+)", osd_source())]


# The shipped design's own numbers: `OSD_HEIGHT` and the four `v_cnt`
# comparisons in sys/osd.v. Every height these rows are checked against is
# derived from them, so moving one moves the expectation with it and nothing
# would fail. They are recorded here as well: the shipped ladder is a claim
# of the design, and a change to it has to be made twice, once in the module
# and once in this file.
HEIGHT = 64
LADDER = [320, 640, 960, 1280]


def check_shipped(problems):
    """The module is the shipped design: its overlay height and its ladder.

    Called before the first build. Every height below is derived from these
    same two values, so a threshold that moves would move the expectations
    with it and pass; asking here means the run stops before it spends a
    minute simulating a design it already knows is not the shipped one.
    """
    height, ladder = osd_height(), osd_thresholds()
    if (height, ladder) != (HEIGHT, LADDER):
        problems.append("the module's overlay is %d rows on the ladder %r,"
                        " not the shipped %d on %r"
                        % (height, ladder, HEIGHT, LADDER))
        return False
    say("ok   the module is the shipped design: %d rows, `v_cnt` at %s"
        % (height, "/".join(str(t) for t in ladder)))
    return True


def composite(video, colour):
    """What the module makes of a picture pixel under the overlay.

    `nrdout1` is `{osd_pixel, osd_pixel, OSD_COLOR[n], din[..]}` per channel:
    the overlay keeps the top five bits of the video, drops the low three and
    forces the two top bits. Keeping the low bits is not a detail -- it is
    what makes this a picture and not a fill.
    """
    out = 0
    for i in range(3):
        src = (video >> (16 - 8 * i)) & 0xFF
        bit = (colour >> (2 - i)) & 1
        out |= (0xC0 | (bit << 5) | (src >> 3)) << (16 - 8 * i)
    return out


def picture(trace):
    """The video run's lines, as dictionaries."""
    out = []
    for line in trace.splitlines():
        found = VROW.match(line.strip())
        if found:
            out.append({
                "de": int(found.group(2)), "mk": int(found.group(3)),
                "bg": int(found.group(4)), "osd": int(found.group(5)),
                "mfirst": int(found.group(6)), "mlast": int(found.group(7)),
                "first": int(found.group(8)), "last": int(found.group(9)),
                "oval": int(found.group(10), 16),
                "vary": int(found.group(11))})
    return out


def picture_fill(result, expected, what, problems, level=VIDEO):
    """A line of one video value under the overlay: is the video kept?

    The picture trails the harness's window by the run's own lag, so the
    line's first columns still carry the blank's last `din` and the line's
    own last pixel lands past `de_out`. The lag is the bench's number,
    printed once per run; this is the only check that consumes it as a
    position rather than a distance.
    """
    lag = result["lag"]
    rows = [r for r in picture(result["out"]) if r["osd"]]
    if not rows:
        problems.append("%s: no line drew the overlay" % what)
        say("FAIL %s: no line drew the overlay" % what)
        return
    if lag is None:
        problems.append("%s: the run does not report the picture's lag" % what)
        say("FAIL %s: no lag in the trace" % what)
        return
    bad = [r for r in rows
           if r["osd"] != 256 or r["vary"] or r["oval"] != expected
           or r["bg"] != lag or r["mk"] != r["de"] - r["osd"] - r["bg"]
           or r["mfirst"] != lag or r["mlast"] != r["de"] - 1]
    if bad:
        problems.append("%s: %d line(s) disagree with the composite"
                        % (what, len(bad)))
        say("FAIL %s: %r" % (what, bad[0]))
        return
    say("ok   %s: outside the overlay every pixel is still %06x -- but the"
        " %d column(s) before the line's first picture pixel -- inside it"
        " every pixel is %06x, so the low five bits of the picture survive"
        % (what, level, lag, expected))


def picture_bar(result, expected, what, problems, mark_at=MARK_AT, taps=0):
    """A bar of video under the overlay: the line's counts and the distance.

    The bar's output columns are `mark_at + lag + taps` for `MARK_W` columns,
    so a bar that starts left of the overlay and one that starts inside it
    are the same check. `overlap` is how much of the bar the overlay covers:
    that many of its pixels carry `expected` instead of the video, which is
    what the bench's `vary` counts, and the rest of the bar is still the bar.
    Returns overlay start minus bar start, or None if the line disagrees.
    """
    lag = result["lag"]
    rows = [r for r in picture(result["out"]) if r["osd"]]
    if not rows:
        problems.append("%s: no line drew the overlay" % what)
        say("FAIL %s: no line drew the overlay" % what)
        return None
    if lag is None:
        problems.append("%s: the run does not report the picture's lag" % what)
        say("FAIL %s: no lag in the trace" % what)
        return None
    lo = mark_at + lag + taps
    hi = lo + MARK_W - 1

    def overlap(r):
        return max(0, min(hi, r["last"]) - max(lo, r["first"]) + 1)

    def first_mark(r):
        # the bar's start unless the overlay covers it, in which case the
        # first MARK pixel is the one past the overlay's right edge
        return lo if lo < r["first"] else r["last"] + 1

    def disagrees(r):
        over = overlap(r)
        if (r["osd"] != 256 or r["mk"] != MARK_W - over
                or r["vary"] != over or r["oval"] != expected
                or r["bg"] != r["de"] - r["osd"] - r["mk"]):
            return True
        if over == MARK_W:
            # the whole bar is under the overlay: nothing survives as video
            return r["mfirst"] != -1 or r["mlast"] != -1
        return r["mfirst"] != first_mark(r) or r["mlast"] != hi

    bad = [r for r in rows if disagrees(r)]
    if bad:
        problems.append("%s: %d line(s) disagree with the composite"
                        % (what, len(bad)))
        say("FAIL %s: %r" % (what, bad[0]))
        return None
    gaps = sorted({r["first"] - r["mfirst"] for r in rows})
    if len(gaps) != 1:
        problems.append("%s: the overlay's distance from the picture moves"
                        % what)
        return None
    return gaps[0]


def rows_model(lines):
    """How many lines the overlay covers and where its run starts.

    `half` makes `osd_vcnt` step by two, so a frame no taller than twice
    `OSD_HEIGHT` carries half as many lines; above that, multiscan k repeats
    each OSD row over k+1 lines. The start is the module's own
    `(v_cnt - osd_h) >> 1` read as a line index. Both come from the module:
    `osd_height()` and `osd_thresholds()` parse it.
    """
    rows_h = osd_height()
    if lines <= 2 * rows_h:
        height = rows_h // 2
    else:
        step = len([t for t in osd_thresholds() if t <= lines])
        height = rows_h * (step + 1)
    return (lines - height) // 2, height


def osd_rows(result, lines, what, problems):
    """Which output lines the overlay covers: one centred contiguous run.

    The module doubles the OSD up when the frame is no taller than twice
    `OSD_HEIGHT` -- `half` makes `osd_vcnt` step by two -- so such a frame
    carries half as many rows at two OSD rows per line, and a taller one
    carries all of them one per line. In both cases the run starts at
    `(lines - height) >> 1`, which is the module's own `(v_cnt - osd_h) >> 1`
    read as a line index, and no line outside a run carries the overlay.
    """
    rows = row_list(result)
    drawn = [r for r in rows if r[1]]
    if not drawn:
        problems.append("%s: no line carried the overlay" % what)
        say("FAIL %s: no line carried the overlay" % what)
        return
    start, height = rows_model(lines)
    runs, begin, prev = [], drawn[0][0], drawn[0][0]
    for li, _, _, _ in drawn[1:]:
        if li != prev + 1:
            runs.append((begin, prev))
            begin = li
        prev = li
    runs.append((begin, prev))
    # row 0 is the single line the bench runs before the first frame, so a
    # frame's first active line is li = 1 + k * lines
    bad = [r for r in runs if r[1] - r[0] + 1 != height
           or (r[0] - 1) % lines != start]
    if bad:
        problems.append("%s: a run is not %d rows from line %d of the frame"
                        % (what, height, start))
        say("FAIL %s: runs %r" % (what, bad[:2]))
        return
    drawn_frames = frames_of(drawn, lines)
    # the bench enables the OSD one frame before its last FRAMES, so the
    # frames above are the bench's own arithmetic as well
    want = [SETTLE + FRAMES - 1, SETTLE + FRAMES]
    if drawn_frames != want:
        problems.append("%s: the bench's own last two frames are %r, the"
                        " overlay is drawn on %r" % (what, want, drawn_frames))
        say("FAIL %s: frames %r, the bench expects %r"
            % (what, drawn_frames, want))
        return
    shapes = {(r[1], r[2], r[3]) for r in drawn}
    if len(shapes) != 1 or list(shapes)[0][0] != 256:
        problems.append("%s: the drawn rows do not all cover 256 pixels" % what)
        say("FAIL %s: rows differ: %r" % (what, sorted(shapes)[:3]))
        return
    lit, first, last = list(shapes)[0]
    say("ok   %s: %d run(s) of %d rows from line %d, %d..%d on each, drawn"
        " on frames %r where the enable is high"
        % (what, len(runs), height, start, first, last, drawn_frames))


def bench_ok(result, what, problems):
    """The bench's own verdict: a run that fails itself is not evidence."""
    if result["pass"]:
        return
    problems.append("%s: the bench itself fails" % what)
    say("FAIL %s: the bench itself fails" % what)


def row_list(result):
    """The trace's rows as (line, osd, first, last) tuples."""
    out = []
    for line in result["rows"]:
        found = ROW.match(line.strip())
        if found:
            out.append((int(found.group(1)), int(found.group(3)),
                        int(found.group(4)), int(found.group(5))))
    return out


def frames_of(rows, lines):
    """The frame each row belongs to, in order and without repeats."""
    out = []
    for r in rows:
        f = ((r[0] - 1) // lines) + 1
        if not out or out[-1] != f:
            out.append(f)
    return out


def columns(trace):
    """What the overlay covered on each line: (osd, first, last).

    The `de` count is left out on purpose: where the overlay drew is the
    claim, and how many clocks the harness counted to say so is not.
    """
    out = []
    for line in trace:
        found = ROW.match(line)
        if found:
            out.append(tuple(int(found.group(i)) for i in (3, 4, 5)))
    return out


def read(path):
    with io.open(path, "r", newline="") as f:
        return f.read()


def write(path, text):
    with io.open(path, "w", newline="") as f:
        f.write(text)


def cut_hunks():
    """The osd.v section of the unshipped patch, header and hunks."""
    text = read(PATCH).replace("\r\n", "\n").split("\n")
    out, inside = [], False
    for line in text:
        if line.startswith("diff --git "):
            inside = line.endswith("a/fpga/sys/osd.v b/fpga/sys/osd.v")
        if inside:
            out.append(line)
    if not out:
        sys.exit("check_osd_align: no osd.v section in %s" % PATCH)
    return out


def build(work, name, hunks=None, mutate=None):
    """Lay out one variant and return its osd.v path."""
    tree = os.path.join(work, name)
    os.makedirs(os.path.join(tree, "fpga", "sys"))
    src = os.path.join(tree, "fpga", "sys", "osd.v")
    text = read(OSD)
    write(src, text)
    if hunks:
        diff = os.path.join(work, name + ".diff")
        write(diff, "\n".join(hunks) + "\n")
        cmd = ["patch", "-p1", "-d", tree, "-i", diff,
               "--no-backup-if-mismatch"]
        done = subprocess.run(cmd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        if done.returncode != 0:
            sys.exit("patch failed for %s:\n%s" % (name, done.stdout))
        if "osd_start" not in read(src):
            sys.exit("%s: patch applied but the cut is not in it" % name)
    out = read(src)
    for old, new in mutate or []:
        if old not in out:
            sys.exit("%s: control marker %r not found" % (name, old))
        out = out.replace(old, new, 1)
    for old, new in POWER_UP:
        out = out.replace(old.replace("\n", "\r\n"), new.replace("\n", "\r\n"))
        out = out.replace(old, new)
    write(src, out)
    return src


def run(work, name, src, width, delay=0, video=0, taps=0, fill=0,
        mark_at=MARK_AT, lines=LINES, settle=SETTLE):
    """Compile and run one variant at one line width."""
    binary = os.path.join(work, "%s-%d-%d-%d-%d-%d-%d-%d-%d"
                          % (name, width, delay, video, taps, lines,
                             mark_at, fill, settle))
    params = ["-Ptb_osd_align.LINE=%d" % width,
              "-Ptb_osd_align.LINES=%d" % lines,
              "-Ptb_osd_align.SETTLE=%d" % settle,
              "-Ptb_osd_align.FRAMES=%d" % FRAMES,
              "-Ptb_osd_align.DELAY=%d" % delay]
    if video:
        params += ["-Ptb_osd_align.MARK=%d" % video,
                   "-Ptb_osd_align.MARK_AT=%d" % mark_at,
                   "-Ptb_osd_align.MARK_W=%d" % MARK_W]
    if taps:
        params.append("-Ptb_osd_align.TAPS=%d" % taps)
    if fill:
        params.append("-Ptb_osd_align.FILL=1")
    cc = subprocess.run(
        ["iverilog", "-g2012"] + params + ["-o", binary, TB, src],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if cc.returncode != 0:
        bad = [l for l in cc.stdout.splitlines()
               if "Static variable" not in l]
        sys.exit("%s: does not compile\n%s" % (name, "\n".join(bad[:8])))
    done = subprocess.run(["vvp", binary], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    rows, edge, drawn, passed, started, lag = [], -1, 0, False, None, None
    for line in done.stdout.splitlines():
        line = line.strip()
        if line.startswith("start "):
            started = int(line.split()[1])
            continue
        if line.startswith("lag "):
            lag = int(line.split()[1])
            continue
        m = ROW.match(line)
        if m:
            rows.append(line)
            continue
        m = EDGE.match(line)
        if m:
            edge, drawn = int(m.group(1)), int(m.group(3))
            continue
        if line.startswith("tb_osd_align("):
            passed = "PASS" in line
    return {"rows": rows, "edge": edge, "drawn": drawn, "pass": passed,
            "start": started, "lag": lag, "out": done.stdout}


def say(line):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def check_rows(work, head_src, stage_src, rows, problems):
    """The height model, at every frame height in `rows` and on both trees."""
    for lines in rows:
        frame = run(work, "rows-%d" % lines, head_src, ROWS_WIDTH,
                    lines=lines)
        bench_ok(frame, "a %d-line frame" % lines, problems)
        osd_rows(frame, lines, "a %d-line frame" % lines, problems)
    # the same rows on the ladder's file, where the cut adds one flop: the
    # tall frame and the last frame that doubles the OSD up
    for lines in (TALL, 2 * osd_height()):
        what = "the ladder's rows at %d" % lines
        stage_rows = run(work, "stage-rows-%d" % lines, stage_src,
                         ROWS_WIDTH, lines=lines)
        bench_ok(stage_rows, what, problems)
        osd_rows(stage_rows, lines, what, problems)


def check_enable_parity(work, head_src, problems):
    """Why the last two frames draw: `f1` gives the enable every other frame.

    `f1` flips at every frame end and the module shifts the enable only on
    the frames where the old `f1` is low, so an enable can reach the pixels
    on every other frame at most. One settle frame puts the command on the
    qualifying parity and two put it on the other, so the same bench with
    one settle frame more must draw exactly one frame, and that frame is
    named rather than counted. The parity is the claim; the count is its
    symptom -- which is why this is not part of the height model.
    """
    odd = run(work, "rows-settle2", head_src, ROWS_WIDTH, lines=LINES,
              settle=SETTLE + 1)
    bench_ok(odd, "one frame of settle more", problems)
    drawn = frames_of([r for r in row_list(odd) if r[1]], LINES)
    want = [SETTLE + 1 + FRAMES]
    if drawn != want:
        problems.append("one frame of settle more draws %r, not the frame"
                        " the enable's parity leaves, %r" % (drawn, want))
        say("FAIL one frame of settle more: draws %r, expected %r"
            % (drawn, want))
    else:
        say("ok   one frame of settle more draws only frame %d, because the"
            " enable only shifts on every other frame" % drawn[0])


def finish(problems):
    """The verdict, from the problems every check appended to."""
    if problems:
        for p in problems:
            say("check_osd_align: %s" % p)
        say("check_osd_align: FAIL")
        return 1
    say("check_osd_align: PASS")
    return 0




def check_pictures(work, head, head_src, stage_src, hunks, problems):
    """The picture under the overlay: its place, colour, taps, and fill.

    Every run above drives `din` at zero, which cannot tell an overlay
    drawn over video from one drawn over nothing. These runs supply a
    picture; the checks read the bench's own counts back and compare the
    distance each keeps from the overlay across sources, since that is
    the one number here that the cut must not move. The controls at the
    end reject a stage that must fail the comparison, a picture with its
    low bits masked, and a compare a pixel early -- without them the
    comparisons would pass a tree that agreed with itself.
    """
    # the picture under the overlay: every run above drives din at zero,
    # which cannot tell an overlay drawn over video from one drawn over
    # nothing the harness supplied.
    colour = osd_colour()
    wanted = composite(GROUND, colour)
    still = run(work, "video", head_src, WIDTHS[0], video=VIDEO)
    bench_ok(still, "the picture under the overlay", problems)
    gap = picture_bar(still, wanted, "the picture under the overlay",
                      problems)
    if gap is not None:
        grid = [(r["osd"], r["first"], r["last"])
                for r in picture(still["out"]) if r["osd"]]
        zeros = [row for row in columns(head["rows"]) if row[0] == 256]
        if grid != zeros:
            problems.append("the overlay moved when the picture was not"
                            " zero")
            say("FAIL the picture moved the overlay")
        else:
            say("ok   the picture sits under the overlay: a %d-wide bar,"
                " the same %d drawn lines, %06x per overlay pixel"
                % (MARK_W, len(grid), wanted))

    late_video = run(work, "video-late", head_src, WIDTHS[0], delay=1,
                     video=VIDEO)
    bench_ok(late_video, "the whole stream late", problems)
    gap_late = picture_bar(late_video, wanted, "the whole stream late",
                           problems)
    stage_video = run(work, "stage-video", stage_src, WIDTHS[0],
                      video=VIDEO)
    bench_ok(stage_video, "the ladder's tree", problems)
    gap_stage = picture_bar(stage_video, wanted, "the ladder's tree",
                            problems)
    if None not in (gap, gap_late):
        # The whole stream one clock late is the ladder's shape: the
        # picture and `de_out` move together, so the distance between the
        # bar and the overlay is the one the tree has. That is a claim the
        # bench could not make while `din` was driven on the sampling
        # edge, when the delay also moved the picture's index by one.
        if gap_late == gap:
            say("ok   one clock late: the picture holds its %d-pixel"
                " distance from the overlay" % gap)
        else:
            problems.append("the whole-stream delay moved the picture"
                            " %d columns against the overlay"
                            % (gap - gap_late))
            say("FAIL the picture's distance under a whole-stream"
                " delay")
    if None not in (gap, gap_stage):
        if gap_stage == gap:
            say("ok   the cut leaves the picture where it was: %d pixels"
                " from the overlay" % gap_stage)
        else:
            problems.append("the cut moved the picture relative to the"
                            " overlay: %d, was %d" % (gap_stage, gap))
            say("FAIL the cut moved the picture relative to the overlay")

    # a bar that starts inside the overlay and a band wholly inside it:
    # what the overlay covers is the composite, what it does not is still
    # video, and the band leaves no video at all -- which is the one case
    # where the bench must report no MARK pixel rather than a bar
    # narrower than MARK_W. Both are asked of the tree and of the ladder's
    # file, and the distance each keeps from the overlay is the one number
    # here that crosses sources, so the cut must not move it.
    pictures = {}
    start_edge = None
    for src, prefix, owner in ((head_src, "video", "a "),
                               (stage_src, "stage", "the ladder's ")):
        for tag, at, what in (
                ("edge", EDGE_AT, "bar across the overlay's right edge"),
                ("band", BAND_AT, "band inside the overlay")):
            label = owner + what
            row = run(work, "%s-%s" % (prefix, tag), src, WIDTHS[0],
                      video=VIDEO, mark_at=at)
            bench_ok(row, label, problems)
            got = picture_bar(row, wanted, label, problems, mark_at=at)
            if got is None:
                continue
            if tag in pictures and got != pictures[tag]:
                problems.append("%s: the cut moved the picture %d columns"
                                " against the overlay; the tree has %d"
                                % (label, got - pictures[tag],
                                   pictures[tag]))
                say("FAIL %s: the cut moved the picture against the"
                    " overlay" % label)
                continue
            pictures[tag] = got
            drawn = [r for r in picture(row["out"]) if r["osd"]]
            if tag == "edge":
                start_edge = drawn[0]["first"]
            lo = at + row["lag"]
            over = max(0, min(lo + MARK_W - 1, drawn[0]["last"])
                       - max(lo, drawn[0]["first"]) + 1)
            if over == MARK_W:
                say("ok   %s: all %d of its pixels are %06x and none"
                    " survives as video" % (label, MARK_W, wanted))
            else:
                say("ok   %s: %d of its %d pixels are %06x under the"
                    " overlay, the other %d are still %06x"
                    % (label, over, MARK_W, wanted, MARK_W - over,
                       VIDEO))

    # the comparison above is an assertion, so it needs a stage that must
    # fail it: the cut with the compare a pixel early. One that compared a
    # run with itself would pass both this and the line above.
    early = [m for what, m in CONTROL if what == "one pixel early"][0]
    early_src = build(work, "stage-early", hunks, [early])
    early_edge = run(work, "stage-early", early_src, WIDTHS[0],
                     video=VIDEO, mark_at=EDGE_AT)
    early_rows = [r for r in picture(early_edge["out"]) if r["osd"]]
    if not early_rows or early_rows[0]["first"] == start_edge:
        problems.append("control (the stage a pixel early): its overlay"
                        " starts where the tree's does, so the comparison"
                        " has no bite")
        say("FAIL control (the stage one pixel early): the gap did not"
            " move")
    else:
        say("ok   control (the stage one pixel early): its overlay starts"
            " at column %d, not %d"
            % (early_rows[0]["first"], start_edge))

    # a picture level under the whole overlay, on the tree and on the
    # ladder's file: the low five bits of the picture survive inside the
    # overlay and every pixel outside it is still the level
    for src, name, what in (
            (head_src, "video-fill",
             "a picture level under the whole overlay"),
            (stage_src, "stage-fill",
             "the same level under the ladder's overlay")):
        filled = run(work, name, src, WIDTHS[0], video=VIDEO, fill=1)
        bench_ok(filled, what, problems)
        picture_fill(filled, composite(VIDEO, colour), what, problems)

    # the colour bits: `OSD_COLOR` is three bits, one per channel, so all
    # eight values must give a dark picture eight different composites.
    # A white picture cannot tell 7 from no overlay at all -- all three
    # bits set makes the composite the picture -- so the sweep uses `DIM`.
    def sweep(n):
        src = build(work, "colour-%d" % n, None,
                    [("parameter  OSD_COLOR    =  3'd%d;" % colour,
                      "parameter  OSD_COLOR    =  3'd%d;" % n)])
        return run(work, "colour-%d" % n, src, WIDTHS[0], video=DIM,
                   fill=1)

    with ThreadPoolExecutor(max_workers=4) as pool:
        swept = list(pool.map(sweep, range(8)))
    for n, row in enumerate(swept):
        what = "OSD_COLOR %d" % n
        bench_ok(row, what, problems)
        picture_fill(row, composite(DIM, n), what, problems, level=DIM)

    # the control is a ladder, not a single step: `din` has half a clock
    # of setup, so one register is one column and the second and third
    # must each be one more. Before that setup the first register moved
    # the bar two columns and there was nothing to check but "changed".
    def tap(taps):
        return run(work, "video-taps-%d" % taps, head_src, WIDTHS[0],
                   video=VIDEO, taps=taps)

    ladder = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        tapped = list(pool.map(tap, (1, 2, 3)))
    for taps, row in zip((1, 2, 3), tapped):
        what = ("the picture %d register%s late"
                % (taps, "" if taps == 1 else "s"))
        bench_ok(row, what, problems)
        moved = picture_bar(row, wanted, what, problems, taps=taps)
        if moved is not None:
            ladder[taps] = moved
    for taps in sorted(ladder):
        moved = None if gap is None else gap - ladder[taps]
        if moved == taps:
            say("ok   control: %d register(s) on the picture put the bar"
                " %d column(s) further from the overlay (%d -> %d)"
                % (taps, taps, gap, ladder[taps]))
        else:
            problems.append("control: %d register(s) on the picture"
                            " moved the bar %s column(s), not %d"
                            % (taps, "no" if moved is None else moved,
                               taps))
            say("FAIL control: the taps ladder")

    masked = build(work, "control-mask", None,
                   [("\tnrdout1 <= din;",
                     "\tnrdout1 <= {din[23:4], 4'b0000};")])
    masked_rows = picture(run(work, "control-mask", masked, WIDTHS[0],
                              video=VIDEO)["out"])
    if any(r["mk"] == MARK_W for r in masked_rows if r["osd"]):
        problems.append("control (a masked picture) was not rejected")
        say("FAIL control (a masked picture) passed the comparison")
    else:
        say("ok   control (a masked picture): the pixels outside the"
            " overlay are checked")


def main():
    keep = "--keep" in sys.argv
    rows_only = "--rows" in sys.argv
    pictures_only = "--pictures" in sys.argv
    rows = QUICK_ROWS if "--quick" in sys.argv else ROWS
    work = tempfile.mkdtemp(prefix="osd-align-")
    say("work: %s" % work)
    problems = []
    try:
        hunks = cut_hunks()
        if not check_shipped(problems):
            return finish(problems)
        head_src = build(work, "head")
        stage_src = build(work, "stage", hunks)

        if rows_only or pictures_only:
            # each mode is a half of this file, and both halves are asked of
            # the same two trees, so asking for both costs one build rather
            # than the two separate runs' worth
            if rows_only:
                check_rows(work, head_src, stage_src, rows, problems)
                check_enable_parity(work, head_src, problems)
            if pictures_only:
                head = run(work, "head", head_src, WIDTHS[0])
                bench_ok(head, "the tree at the picture's width", problems)
                check_pictures(work, head, head_src, stage_src, hunks,
                               problems)
            return finish(problems)

        edges = {}
        head512 = None
        for width in WIDTHS:
            head = run(work, "head", head_src, width)
            stage = run(work, "stage", stage_src, width)
            if width == WIDTHS[0]:
                head512 = head

            if not head["pass"]:
                problems.append("head, %d wide: the bench itself fails" % width)
                say("FAIL head, %d wide: the bench itself fails" % width)
                continue
            if head["drawn"] < 1:
                problems.append("head, %d wide: no line drew the OSD" % width)
                say("FAIL head, %d wide: no line drew the OSD" % width)
                continue

            # only a run that drew something contributes an edge: a failed
            # bench's left_edge is -1, and -1 moving to -1 is not the width
            # check finding what it looks for
            edges[width] = head["edge"]
            if not stage["pass"]:
                problems.append("stage, %d wide: the bench itself fails"
                                % width)
                say("FAIL stage, %d wide: the cut does not draw the OSD"
                    % width)
            elif stage["rows"] != head["rows"]:
                first = next((i for i, (a, b) in
                              enumerate(zip(head["rows"], stage["rows"]))
                              if a != b), None)
                detail = ""
                if first is not None:
                    detail = ("\n  first at %d: head=%r stage=%r"
                              % (first, head["rows"][first],
                                 stage["rows"][first]))
                problems.append("%d wide: the cut moves the picture" % width)
                say("FAIL %d wide: the cut moves the picture%s"
                    % (width, detail))
            else:
                say("ok   %d wide: the cut prints the same %d rows, edge %d"
                    % (width, len(head["rows"]), head["edge"]))

        if len(edges) == len(WIDTHS):
            moved = edges[WIDTHS[1]] - edges[WIDTHS[0]]
            if moved == SHIFT:
                say("ok   the edge follows the line width: %d -> %d as %d more"
                    " pixels halve" % (edges[WIDTHS[0]], edges[WIDTHS[1]],
                                       WIDTHS[1] - WIDTHS[0]))
            else:
                problems.append("the edge moved %d, not %d" % (moved, SHIFT))
                say("FAIL the edge moved %d between %d and %d, not %d"
                    % (moved, WIDTHS[0], WIDTHS[1], SHIFT))

        head = head512       # the width loop already ran this source here
        late = run(work, "late", head_src, WIDTHS[0], delay=1)
        # the late trace is byte-identical to the tree's once the columns are
        # equal, so it has to be shown to be late: the first de_out rise is
        # one clk_video later, measured in clocks, and a DELAY that did
        # nothing would fail here.
        if head["start"] is not None and late["start"] is not None:
            shift = late["start"] - head["start"]
            if shift == 1:
                say("ok   the delay is real: the first de_out rises one clock"
                    " later (%d -> %d)" % (head["start"], late["start"]))
            else:
                problems.append("the delay moved the first de_out by %d"
                                " clocks, not one" % shift)
                say("FAIL the delay is not in the trace")
        if not late["pass"]:
            problems.append("a one-clock-late stream: the bench itself fails")
            say("FAIL one-clock-late stream: the bench itself fails")
        elif columns(late["rows"]) != columns(head["rows"]):
            problems.append("the overlay moved when the whole stream was late")
            say("FAIL one-clock-late stream: the overlay moved")
        else:
            say("ok   one-clock-late stream: the same %d rows, the same"
                " columns" % len(columns(head["rows"])))

        # the overlay's height: nothing above asks which lines it covers.
        # 128 is the last frame that takes the module's `half` branch and 129
        # the first that does not, so the pair pins the comparison itself and
        # not only the two states on either side of it.
        check_rows(work, head_src, stage_src, rows, problems)
        check_enable_parity(work, head_src, problems)

        check_pictures(work, head, head_src, stage_src, hunks,
                        problems)
        for what, mutation in CONTROL:
            bad_src = build(work, "control-" + what.split()[-1], hunks,
                            [mutation])
            bad = run(work, "control", bad_src, WIDTHS[0])
            if bad["rows"] == head["rows"]:
                problems.append("control (%s) was not rejected" % what)
                say("FAIL control (%s) passed the comparison" % what)
                continue
            say("ok   control (%s): the trace differs from the tree's"
                % what)

            # the same wrong tree behind the same one-clock delay: if the
            # delay made the comparison blind, this run would match. It is
            # the reason the late run above is evidence and not a tautology.
            bad_late = run(work, "control-late", bad_src, WIDTHS[0], delay=1)
            if columns(bad_late["rows"]) == columns(late["rows"]):
                problems.append("control (%s) under the delay: not rejected"
                                % what)
                say("FAIL control (%s), one clock late: the columns did not"
                    " move" % what)
            else:
                say("ok   control (%s), one clock late: still rejected"
                    % what)
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)

    return finish(problems)


if __name__ == "__main__":
    sys.exit(main())
