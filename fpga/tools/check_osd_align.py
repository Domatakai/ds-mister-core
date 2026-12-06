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
The module's height, width, colour and `v_cnt` ladder are recorded as the
shipped design, so a change to any of them is a failure and not a quiet
move of every expectation with it -- that check runs before the first
build, and the run stops if it fails. The drawn frames are asserted too:
the last two of the bench's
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

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

# the constants, the parsing and the claims: see osd_align_model.py.
# Named rather than starred, so a name the model stops exporting is an error
# here instead of a NameError somewhere inside a check.
from osd_align_model import (
    BAND_AT, DIM, EDGE, EDGE_AT, FRAMES, GROUND, LINES, MARK_AT, MARK_W, OSD,
    PATCH, QUICK_ROWS, ROW, ROWS, ROWS_WIDTH, SETTLE, SHIFT, TALL, TB,
    VIDEO, WIDTHS, bench_ok, check_shipped, columns, composite, frames_of,
    osd_colour, osd_height, osd_rows, osd_width, picture, picture_bar,
    picture_fill, read, row_list, say)

# the mutations the build applies: stimulus, not a fact about the trace, so
# they live with the runner that writes them into its own copies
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


def write(path, text):
    with open(path, "w", newline="") as f:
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
    """The picture under the overlay: where it sits, and what it
    keeps of the video.

    Every run above drives `din` at zero, which cannot tell an overlay
    drawn over video from one drawn over nothing. The three claims
    here supply a picture: where it sits against the overlay and how
    far the cut must not move it, what the overlay keeps of it, and
    what a delay or a mask does to it. Each has its own function.
    """
    if not head["pass"] or head["drawn"] < 1:
        # the tree's own run has no columns to compare a picture
        # against; going on would report "the overlay moved" on top
        # of the failure the trace check already recorded
        problems.append("the picture runs: the tree's own run failed")
        say("FAIL the picture runs: the tree's own run failed")
        return
    colour, wanted, gap = check_picture_place(work, head, head_src,
                                              stage_src, hunks,
                                              problems)
    check_picture_fill(work, head_src, stage_src, colour, problems)
    check_picture_taps(work, head_src, wanted, gap, problems)


def check_picture_place(work, head, head_src, stage_src, hunks,
                        problems):
    """Three claims about the picture, each with its own function.

    Where it sits and how far the cut keeps it, what the overlay
    keeps of it at its edges, and the stage that must fail the
    comparison. Returns the composite and the distance the fill
    and taps claims need.
    """
    colour = osd_colour()
    wanted = composite(GROUND, colour)
    gap = check_bar_distance(work, head, head_src, stage_src, wanted,
                             problems)
    start_edge = check_bar_shapes(work, head_src, stage_src, wanted,
                                  problems)
    check_early_control(work, head_src, hunks, start_edge, problems)
    return colour, wanted, gap


def check_bar_distance(work, head, head_src, stage_src, wanted,
                       problems):
    """How far the bar stays from the overlay, across sources.

    The bar under the overlay and the same bar one clock late -- the
    ladder's shape -- must keep the same distance from it, as must
    the cut's own file. The whole-stream delay moves the picture and
    `de_out` together, which the bench could not claim while `din` was
    driven on the sampling edge. Returns the tree's distance.
    """
    still = run(work, "video", head_src, WIDTHS[0], video=VIDEO)
    bench_ok(still, "the picture under the overlay", problems)
    gap = picture_bar(still, wanted, "the picture under the overlay",
                      problems)
    if gap is not None:
        grid = [(r["osd"], r["first"], r["last"])
                for r in picture(still["out"]) if r["osd"]]
        zeros = [row for row in columns(head["rows"])
                 if row[0] == osd_width()]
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

    return gap


def check_bar_shapes(work, head_src, stage_src, wanted, problems):
    """A bar across the overlay's edge, and a band wholly inside it.

    What the overlay covers is the composite and what it does not is
    still video; the band leaves no video at all, the one case where
    the bench must report no MARK pixel rather than a bar narrower
    than MARK_W. Both are asked of the tree and of the ladder's file,
    and the distance each keeps from the overlay is the one number
    here that crosses sources. Returns the tree's overlay start.
    """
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

    return start_edge


def check_early_control(work, head_src, hunks, start_edge, problems):
    """The stage that must fail the comparison, and does.

    The cut with the compare a pixel early: one that compared a run
    with itself would pass this and the claim above, so the overlay
    must start at 128 here and at 129 in the tree.
    """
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


def check_picture_fill(work, head_src, stage_src, colour, problems):
    """What the overlay keeps of a picture level, and of its colour.

    A level under the whole overlay: the low five bits of the picture
    survive inside it and every pixel outside it is still the level.
    Then `OSD_COLOR` is three bits, one per channel, so all eight values
    must give a dark picture eight different composites; the sweep uses
    `DIM` because a white picture cannot tell 7 from no overlay at all.
    """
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



def check_picture_taps(work, head_src, wanted, gap, problems):
    """What a delay and a mask do to the picture.

    The control is a ladder, not a single step: `din` has half a clock of
    setup, so one register is one column and the second and third must each
    be one more. Before that setup the first register moved the bar two
    columns and there was nothing to check but "changed". The mask is the
    second control: zeroing the picture's low bits must be rejected, or the
    check is not looking at the pixels. It runs whatever the ladder says,
    since it does not depend on the ladder's reference.
    """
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
    if ladder and gap is None:
        # a caller may hand this check no reference: the taps bar is measured
        # against its own column, so the ladder can stand while the tree's
        # bar has no distance. No tree reaches this through check_pictures --
        # a tree that moves the picture moves the still bar and the taps bars
        # by the same amount, and the taps' offset adds to that shift rather
        # than cancelling it -- but the contract allows it, so it is said
        # rather than subtracted. The mask below still runs: it is the other
        # control, and a tree that misbehaved here should be asked.
        problems.append("control: the taps ladder has no distance to read;"
                        " the tree's own bar did not report one")
        say("FAIL control: the taps ladder has no distance to read")
    else:
        for taps in sorted(ladder):
            moved = gap - ladder[taps]
            if moved == taps:
                say("ok   control: %d register(s) on the picture put the"
                    " bar %d column(s) further from the overlay (%d -> %d)"
                    % (taps, taps, gap, ladder[taps]))
            else:
                problems.append("control: %d register(s) on the picture"
                                " moved the bar %d column(s), not %d"
                                % (taps, moved, taps))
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

def check_trace(work, head_src, stage_src, hunks, problems):
    """The trace against the cut's, and the controls that must reject.

    Every run here drives the tree and the ladder's file at both widths
    and compares the rows they print, then does it again with the whole
    stream one clock late -- the ladder's shape -- and asks whether the
    first de_out moved by one clock and whether the overlay's columns
    followed it. The controls at the end are the reason those
    comparisons are evidence: a shifted picture and a border one pixel
    out must both be rejected, or a tree would agree with itself.

    Returns the tree's first run, which `check_pictures` asks about
    again at the same width.
    """
    edges = {}
    head512 = None
    for width in WIDTHS:
        head = run(work, "head", head_src, width)
        stage = run(work, "stage", stage_src, width)
        if width == WIDTHS[0]:
            head512 = head

        if not head["pass"]:
            problems.append("head, %d wide: the bench itself fails"
                            % width)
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

    return head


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

        head = check_trace(work, head_src, stage_src, hunks, problems)

        # the overlay's height: nothing above asks which lines it covers.
        # 128 is the last frame that takes the module's `half` branch and 129
        # the first that does not, so the pair pins the comparison itself and
        # not only the two states on either side of it.
        check_rows(work, head_src, stage_src, rows, problems)
        check_enable_parity(work, head_src, problems)

        check_pictures(work, head, head_src, stage_src, hunks,
                        problems)
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)

    return finish(problems)


if __name__ == "__main__":
    sys.exit(main())
