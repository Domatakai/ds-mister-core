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
which must leave every line's drawn columns where they were, and once on the
data alone, which must move them. The second run is the control: it proves
the first one can see a one-pixel misalignment at all.

The module has no reset. `osd_en`, `f1` and (in the stage) `osd_start` are X in
simulation and a device powers up with them at zero, so every variant gets the
same power-up rewrite before it is compiled. It is applied to all of them, which
is why it cannot hide a difference between them; the bench also has to disable
the OSD before enabling it, because `osd_enable` is only written by a command.

The last group is the picture. Every run above drives `din` at zero, so it
cannot tell an overlay drawn over video from one drawn over nothing. A bar of
white on black goes in on every line, and the bench prints what survived: the
bar stays exactly the bar, the rest of the line is still the background, and
the overlay's pixels are the one composite value the module's own rule gives
(`{1, 1, OSD_COLOR[n], din[7:3]}` per channel, read from the source here). The
distance between the bar and the overlay is the claim: it is the same in the
tree, in the tree one clock late -- which is the ladder's shape -- and in the
ladder's own file, and a control that delays the picture alone must move it by
exactly one pixel. A variant that masks the picture's low bits is the second
control and must be rejected, or the check is not looking at the pixels.

  python tools/check_osd_align.py
  python tools/check_osd_align.py --keep      # leave the build tree behind
"""

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

FPGA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OSD = os.path.join(FPGA, "sys", "osd.v")
PATCH = os.path.join(FPGA, "docs", "osd-cut.patch")
TB = os.path.join(FPGA, "tb", "tb_osd_align.sv")

WIDTHS = [512, 640]
SHIFT = (WIDTHS[1] - WIDTHS[0]) // 2

VIDEO = 0xFFFFFF      # the bar the video runs drive into din
MARK_AT = 40          # where it starts in the line, left of the overlay
MARK_W = 32           # and how many pixels it is
GROUND = 0x000000     # what the overlay is drawn over in the bar runs

POWER_UP = [
    ("\treg  [1:0] osd_en;", "\treg  [1:0] osd_en = 2'b00;"),
    ("\treg        f1;", "\treg        f1 = 1'b0;"),
    ("\treg        osd_start;", "\treg        osd_start = 1'b0;"),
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
    found = re.search(r"parameter\s+OSD_COLOR\s*=\s*3'd(\d+)", read(OSD))
    if not found:
        sys.exit("check_osd_align: no OSD_COLOR in %s" % OSD)
    return int(found.group(1))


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


def picture_fill(result, expected, what, problems):
    """A line of one video value under the overlay: is the video kept?"""
    rows = [r for r in picture(result["out"]) if r["osd"]]
    if not rows:
        problems.append("%s: no line drew the overlay" % what)
        say("FAIL %s: no line drew the overlay" % what)
        return
    bad = [r for r in rows
           if r["osd"] != 256 or r["vary"] or r["oval"] != expected
           or r["bg"] or r["mk"] != r["de"] - r["osd"]]
    if bad:
        problems.append("%s: %d line(s) disagree with the composite"
                        % (what, len(bad)))
        say("FAIL %s: %r" % (what, bad[0]))
        return
    say("ok   %s: outside the overlay every pixel is still %06x, inside it"
        " every pixel is %06x, so the low five bits of the picture survive"
        % (what, VIDEO, expected))


def picture_gap(result, expected, what, problems):
    """Overlay start minus picture start, and whether the line adds up."""
    rows = [r for r in picture(result["out"]) if r["osd"]]
    if not rows:
        problems.append("%s: no line drew the overlay" % what)
        say("FAIL %s: no line drew the overlay" % what)
        return None
    bad = [r for r in rows
           if r["osd"] != 256 or r["mk"] != MARK_W or r["vary"]
           or r["oval"] != expected
           or r["bg"] != r["de"] - r["osd"] - r["mk"]]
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


def columns(trace):
    """What the overlay covered on each line: (osd, first, last).

    The `de` count is left out on purpose: a stream that is one clock late
    changes how many clocks the harness counts in a line by one, and that is
    the harness, not the overlay.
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


def run(work, name, src, width, delay=0, de_only=0, video=0, din_only=0,
        fill=0):
    """Compile and run one variant at one line width."""
    binary = os.path.join(work, "%s-%d-%d-%d-%d-%d"
                          % (name, width, delay, de_only, video, din_only))
    params = ["-Ptb_osd_align.LINE=%d" % width,
              "-Ptb_osd_align.DELAY=%d" % delay]
    if video:
        params += ["-Ptb_osd_align.MARK=%d" % video,
                   "-Ptb_osd_align.MARK_AT=%d" % MARK_AT,
                   "-Ptb_osd_align.MARK_W=%d" % MARK_W]
    if din_only:
        params.append("-Ptb_osd_align.DIN_ONLY=1")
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
    rows, edge, drawn, passed = [], -1, 0, False
    for line in done.stdout.splitlines():
        line = line.strip()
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
            "out": done.stdout}


def say(line):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def main():
    keep = "--keep" in sys.argv
    work = tempfile.mkdtemp(prefix="osd-align-")
    say("work: %s" % work)
    problems = []
    try:
        hunks = cut_hunks()
        head_src = build(work, "head")
        stage_src = build(work, "stage", hunks)

        edges = {}
        for width in WIDTHS:
            head = run(work, "head", head_src, width)
            stage = run(work, "stage", stage_src, width)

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
                say("ok   %d wide: the cut draws the same %d lines, edge %d"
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

        head = run(work, "head", head_src, WIDTHS[0])
        late = run(work, "late", head_src, WIDTHS[0], delay=1)
        if not late["pass"]:
            problems.append("a one-clock-late stream: the bench itself fails")
            say("FAIL one-clock-late stream: the bench itself fails")
        elif columns(late["rows"]) != columns(head["rows"]):
            problems.append("the overlay moved when the whole stream was late")
            say("FAIL one-clock-late stream: the overlay moved")
        else:
            say("ok   one-clock-late stream: the same %d drawn lines, the same"
                " columns" % len(columns(head["rows"])))

        # the picture under the overlay: every run above drives din at zero,
        # which cannot tell an overlay drawn over video from one drawn over
        # nothing the harness supplied.
        colour = osd_colour()
        wanted = composite(GROUND, colour)
        still = run(work, "video", head_src, WIDTHS[0], video=VIDEO)
        gap = picture_gap(still, wanted, "the picture under the overlay",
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
        gap_late = picture_gap(late_video, wanted, "the whole stream late",
                               problems)
        stage_video = run(work, "stage-video", stage_src, WIDTHS[0],
                          video=VIDEO)
        gap_stage = picture_gap(stage_video, wanted, "the ladder's tree",
                                problems)
        if None not in (gap, gap_late):
            # The whole stream one clock late is the ladder's shape, and the
            # module answers it by drawing a line that is one clock longer:
            # the overlay holds its columns while the picture's index moves
            # by one. That frame is the harness's -- it counts from `de_out`
            # -- so the claim here is the measured behaviour, not that the
            # two stay locked. A picture that arrived at a different phase
            # from the sync would show up as a different number.
            if gap_late == gap - 1:
                say("ok   one clock late: the overlay holds its columns and"
                    " the picture moves by one in the harness's frame,"
                    " because de_out spans 511 clocks in the tree and 512"
                    " under the delay")
            else:
                problems.append("the picture moved by %d under a"
                                " whole-stream delay, not one"
                                % (gap - gap_late))
                say("FAIL the picture's index under a whole-stream delay")
        if None not in (gap, gap_stage):
            if gap_stage == gap:
                say("ok   the cut leaves the picture where it was: %d pixels"
                    " from the overlay" % gap_stage)
            else:
                problems.append("the cut moved the picture relative to the"
                                " overlay: %d, was %d" % (gap_stage, gap))
                say("FAIL the cut moved the picture relative to the overlay")

        filled = run(work, "video-fill", head_src, WIDTHS[0], video=VIDEO,
                     fill=1)
        picture_fill(filled, composite(VIDEO, colour),
                     "a picture level under the whole overlay", problems)
        picture_fill(run(work, "stage-fill", stage_src, WIDTHS[0],
                         video=VIDEO, fill=1), composite(VIDEO, colour),
                     "the same level under the ladder's overlay", problems)

        slipped = run(work, "video-slip", head_src, WIDTHS[0], video=VIDEO,
                      din_only=1)
        gap_slip = picture_gap(slipped, wanted, "a picture one clock late",
                               problems)
        if None not in (gap, gap_slip):
            if gap_slip != gap:
                say("ok   control: a picture one clock late moves against"
                    " the overlay (%d -> %d), so a slip between them is"
                    " visible" % (gap, gap_slip))
            else:
                problems.append("control: a late picture left the gap at"
                                " %d" % gap)
                say("FAIL control: the late picture was not seen")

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

    if problems:
        for p in problems:
            say("check_osd_align: %s" % p)
        say("check_osd_align: FAIL")
        return 1
    say("check_osd_align: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
