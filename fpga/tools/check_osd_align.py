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


def run(work, name, src, width, delay=0, de_only=0):
    """Compile and run one variant at one line width."""
    binary = os.path.join(work, "%s-%d-%d-%d" % (name, width, delay, de_only))
    cc = subprocess.run(
        ["iverilog", "-g2012", "-Ptb_osd_align.LINE=%d" % width,
         "-Ptb_osd_align.DELAY=%d" % delay,
         "-o", binary, TB, src],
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
