#!/usr/bin/env python
"""Check ascal's output stage against the tree it came from, in GHDL.

The output stage in `docs/ladder.patch` adds a shadow register to
ascal's VSCAL process: every output port is written from `p_*` instead of
directly from the interpolator mux. The claim is that this is transparent --
every port one enabled clock later, nothing else.

This tool tests that claim instead of arguing it. It builds two copies of
ascal:

  head   sys/ascal.vhd as the tree has it
  stage  the same file with only the stage's hunks from the unshipped patch

and runs `tb/tb_ascal_stage.vhd` against each.

The stage's port list also gains a second clock enable, `o_ce2`, which
`sys_top` sets on the same condition as `o_ce`: a copy for fanout, not a
different clock. The bench drives the stage through `o_ce` and leaves that
port out, so what it tests is the delay rather than the duplicate net.

The ladder patch used to carry a third change, the pixel-counter successor
`o_hcpt_nx`. The shipped `ascal` now has its own registered wrap compare
(`o_htotal_m1` and `o_vtotal_m1`) and registered minimum-line flags, so that
hunk was dropped from the patch; the stage variant adds no counter logic.
The old line-counter retime (`o_vcpt_nx`) was withdrawn and is not built
here either. Neither touched a port.

The shipped tree also splits the `o_pev` decode: the border enable's four
comparators run as an h half and a v half that register one clock earlier
and are ANDed into the first position of the same eleven-stage shift. That
change is now in the head tree, not in the stage patch; the control
mutation still edits `o_pevh` on the variant to prove the bench sees a
border one pixel out. The taps keep their alignment by
construction -- `o_pev(11)` is still the decode of the pixel that entered
`o_clk` eleven clocks ago -- and the trace is what proves it: `brd` moves on
every line of this bench, a 48-pixel border inside a 112-pixel line, so a
border one pixel out of place fails the same comparison the stage passes.

The bench drives a small input
frame, traces one line per enabled output clock, and the traces are compared:

    stage[i+1] == head[i]      for every traced tick, in every port

once with o_ce high every clock and once with it held low one clock in four,
so what is proven is a delay of one *enabled* clock rather than one clock.
The run also has to show a moving picture (distinct pixels, de both ways),
otherwise a stage that froze the block would pass.

Two departures from the tree, both deliberate and both applied to the *same*
source when two variants are compared:

  * ascal relies on unsigned wraparound in a handful of `(A - B + K) MOD K`
    expressions and in `o_pshift<=o_off(0)-1`, all naturals. Hardware wraps;
    GHDL's range check aborts on the first cycle after reset, before the sizes
    are consistent. SIM_ONLY rewrites each into an algebraically identical
    form that cannot underflow (`A + K - B`), and guards the one assignment
    whose result hardware wraps to 15 and nothing reads.
  * the bench does not preset the input window: ascal measures the frame from
    its syncs, as the core's `iauto='1'` does.

The bench selects the interpolator (`--video nearest,bilinear,sharp,bicubic,
poly`), the clock (`--modes plain,gapped`), the geometry (`--geometry
up,down,wide1920,wide2048`, comma separated) and whether the frame-buffer stub
ever stalls a burst (`--stall`), so the muxes and the shrink path the core
does not take are run rather than compiled and never taken. `--full-frame`
traces a whole output frame instead of a dozen lines.

The `wide1920` and `wide2048` geometries instantiate ascal with `OHRES =>
2048` and drive a 1920- or 2048-column active line. Besides the head/stage
delay comparison, `check_width` requires an exact `H_DISP`-tick active run
with a moving picture at both ends of the line, so the 2048-deep line
buffers are exercised at the cap and not only fitted. The wide geometry
runs in the default clock and with a gapped o_ce, here with frame-buffer
stalls as well. Each wide run also checks synthetic controls: an exact
line must pass, while a line one tick short or long and a line whose last
128 pixels repeat the first 128 must fail.

`--gap-len N[,M]` (1..3) makes each gap a run of N disabled clocks rather
than one, so "one enabled clock" is measured across a stall the stage sits
through, not only across a single clock it skips. Two lengths in one run
keep the guard from being tuned to a number.

`--adaptive-lum` runs only the horizontal adaptive polyphase luminance check:
with `ADAPTIVE => true` and a non-flat adaptive horizontal coefficient kernel,
the tree's split-max logic must give the same trace as a reference copy with
the old full-max luminance. A control with the pixel select swapped must give
a different trace.

Usage:  python tools/check_ascal_stage.py [--keep] [--ghdl PATH]
        [--modes plain|gapped] [--video nearest,bilinear] [--control]
        [--geometry up|down|wide1920|wide2048[,..]] [--full-frame]
        [--stall] [--gap-len N[,M]] [--adaptive-lum]

A single mux is the quick check: `--modes plain --video nearest` is 31 s.
Shortening the trace saves almost nothing, because analyse and elaborate --
not the simulation -- are what a run costs, so there is no quick window.
"""
from __future__ import print_function

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.dirname(HERE)
ASCAL = os.path.join(FPGA, "sys", "ascal.vhd")
BENCH = os.path.join(FPGA, "tb", "tb_ascal_stage.vhd")
PATCH = os.path.join(FPGA, "docs", "ladder.patch")

# the one thing hardware does that GHDL's range check will not
SIM_ONLY = [
    # o_pshift is a natural 0..15 and hardware wraps -1 to 15;
    # the value is read
    # only in sSHIFT, which is entered only when o_off(0)>0.
    ("o_pshift<=o_off(0) -1;",
     "IF o_off(0)>0 THEN o_pshift<=o_off(0)-1; END IF; -- sim-only"),
    # (A - B + K) MOD K written as (A + K - B) MOD K: the same value for every
    # natural A,B < K, and it cannot underflow while B is still being updated.
    ("o_vacc_ini<=(o_vsize - o_ivsize + 8192) MOD 8192;",
     "o_vacc_ini<=(o_vsize + 8192 - o_ivsize) MOD 8192; -- sim-only"),
    ("i_vacc<=(i_vsize - i_ovsize + 8192) MOD 8192;",
     "i_vacc<=(i_vsize + 8192 - i_ovsize) MOD 8192; -- sim-only"),
    ("i_vacc<=(i_vacc + 2*i_ovsize - 2*i_vsize + 8192) MOD 8192;",
     "i_vacc<=(i_vacc + 8192 + 2*i_ovsize - 2*i_vsize) MOD 8192; -- sim-only"),
    ("i_hacc<=(i_hsize - i_ohsize + 8192) MOD 8192;",
     "i_hacc<=(i_hsize + 8192 - i_ohsize) MOD 8192; -- sim-only"),
    ("i_hacc<=(i_hacc + 2*i_ohsize - 2*i_hsize + 8192) MOD 8192;",
     "i_hacc<=(i_hacc + 8192 + 2*i_ohsize - 2*i_hsize) MOD 8192; -- sim-only"),
    ("(o_hcpt - o_v_hmin_adj + OHRESH) MOD OHRESH",
     "(o_hcpt + OHRESH - o_v_hmin_adj) MOD OHRESH"),
    ("(o_hcpt - o_hmin       + OHRESH) MOD OHRESH",
     "(o_hcpt + OHRESH - o_hmin) MOD OHRESH"),
]

# mode(2 downto 0) of ascal's mux: the interpolators VSCAL can select
VIDEO = {"nearest": 0, "bilinear": 1, "sharp": 2, "bicubic": 3, "poly": 4}

# the bench's output window and input frame are generics: 48x24 into 112x56 is
# an upscale, and "down" is a 96x48 frame into 80x40, where o_vdown forces the
# nearest mux and the copy has to shrink both axes
GEOMETRY = {
    "up": {},
    "down": {"IN_W": 96, "IN_H": 48,
             "H_TOTAL": 104, "H_SS": 92, "H_SE": 96, "H_DISP": 80,
             "H_MIN": 8, "H_MAX": 79,
             "V_TOTAL": 46, "V_SS": 43, "V_SE": 44, "V_DISP": 40,
             "V_MIN": 4, "V_MAX": 39, "V_RR": 47,
             "TRACE_START": 18000},
    # OHRES(2048) line buffers driven at the two NDS widths that matter:
    # a normal 1920-column mode and the 2048-column cap itself. The short
    # vertical frame keeps the long lines affordable in GHDL; the trace is
    # long enough to contain a full active line whatever its phase.
    "wide1920": {
        "OHRES": 2048, "FB_H": 4,
        "H_TOTAL": 1984, "H_SS": 1928, "H_SE": 1960, "H_DISP": 1920,
        "H_MIN": 16, "H_MAX": 1919,
        "V_TOTAL": 8, "V_SS": 6, "V_SE": 7, "V_DISP": 6,
        "V_MIN": 0, "V_MAX": 5, "V_RR": 9,
        "TRACE_START": 15700, "TRACE_LEN": 5200,
    },
    "wide2048": {
        "OHRES": 2048, "FB_H": 4,
        "H_TOTAL": 2112, "H_SS": 2056, "H_SE": 2088, "H_DISP": 2048,
        "H_MIN": 16, "H_MAX": 2047,
        "V_TOTAL": 8, "V_SS": 6, "V_SE": 7, "V_DISP": 6,
        "V_MIN": 0, "V_MAX": 5, "V_RR": 9,
        "TRACE_START": 16700, "TRACE_LEN": 5600,
    },
}

# geometries whose whole active line is checked, not only that the trace moves
WIDE = {"wide1920": 1920, "wide2048": 2048}

GHDL_DEFAULTS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "ghdl-6.1.0", "bin",
                 "ghdl.exe"),
    "/usr/bin/ghdl",
    "/usr/local/bin/ghdl",
]


_SEQ = [0]
_CACHE = {}


def find_ghdl(explicit=None):
    candidates = [explicit, os.environ.get("GHDL")] + GHDL_DEFAULTS
    which = shutil.which("ghdl")
    if which:
        candidates.append(which)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    sys.exit("check_ascal_stage: no ghdl found; install GHDL or set GHDL")


def read(path):
    with io.open(path, "r", newline="") as f:
        return f.read()


def write(path, text):
    with io.open(path, "w", newline="") as f:
        f.write(text)


def stage_section():
    """The ascal section of the unshipped patch, header and hunks."""
    text = read(PATCH).replace("\r\n", "\n").split("\n")
    out, inside = [], False
    for line in text:
        if line.startswith("diff --git "):
            inside = line.endswith("a/fpga/sys/ascal.vhd b/fpga/sys/ascal.vhd")
        if inside:
            out.append(line)
    if not out:
        sys.exit("check_ascal_stage: no ascal section in %s" % PATCH)
    return out


def stage_hunks():
    """Only the hunks that add the output stage.

    The patch carries the whole ladder as well -- the counter successors, the
    border split, the OSD cut, the processor count; the stage's hunks are the
    ones whose added lines declare or use the shadow registers.
    """
    lines = stage_section()
    header = [l for l in lines if not l.startswith("@@")]
    hunks, current = [], None
    for line in lines:
        if line.startswith("@@"):
            if current is not None:
                hunks.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
    if current is not None:
        hunks.append(current)
    picked = []
    for hunk in hunks:
        added = "".join(l for l in hunk if l.startswith("+"))
        if ("p_hs" in added or "o_hs<=p_hs" in added or "p_r" in added
                or "o_pevh" in added or "o_hcpt_nx" in added):
            picked.append(hunk)
    if not picked:
        sys.exit("check_ascal_stage: no stage hunks found in the patch")
    return header + [l for hunk in picked for l in hunk]


# stages that compile and look right but no longer carry the same picture: the
# control runs have to reject them, or the check proves nothing. The second one
# is aimed at the o_pev pipeline -- it narrows the border by one pixel at the
# right edge, so the only trace field that can catch it is `brd`. It is a
# horizontal edge on purpose: the traced window sits inside the vertical
# window, so a border one *row* out would land outside everything compared.
CONTROL = [("p_hs<=o_hsv(11);", "p_hs<=o_hsv(10);")]
CONTROL_BORDER = [("o_pevh<=to_std_logic(o_hcpt>=o_hmin AND o_hcpt<=o_hmax);",
                   "o_pevh<=to_std_logic(o_hcpt>=o_hmin AND o_hcpt<o_hmax);")]

# The old horizontal adaptive luminance used the full max(R,G,B) at C2. The
# split keeps max(R,G) there and finishes with B in PolyFetch one clock later.
OLD_LUM = [
    ("o_h_lum_q<=poly_lum_rg(o_hpix2);",
     "o_h_lum_q<=poly_lum(o_hpix2);"),
    ("o_h_lum_q<=poly_lum_rg(o_hpix1);",
     "o_h_lum_q<=poly_lum(o_hpix1);"),
    ("o_poly_lum<=poly_max2(o_h_lum_q,hb_v);",
     "o_poly_lum<=o_h_lum_q;"),
]

# Swap the two selected pixels' blue values: the split has to fail this.
CONTROL_LUM = [
    ("hb_v:=o_hpixq(2)(1).b;", "hb_v:=__SWAP_B;"),
    ("hb_v:=o_hpixq(2)(2).b;", "hb_v:=o_hpixq(2)(1).b;"),
    ("hb_v:=__SWAP_B;", "hb_v:=o_hpixq(2)(2).b;"),
]


def build(work, name, hunks=None, mutate=None):
    """Lay out one variant and return its ascal source path."""
    tree = os.path.join(work, name)
    os.makedirs(os.path.join(tree, "fpga", "sys"))
    src = os.path.join(tree, "fpga", "sys", "ascal.vhd")
    text = read(ASCAL)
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
        if "p_hs" not in read(src):
            sys.exit("%s: patch applied but the stage is not in it" % name)
    out = read(src)
    for old, new in mutate or []:
        if old not in out:
            sys.exit("%s: control mutation marker not found" % name)
        out = out.replace(old, new)
    # the simulation-only rewrite, identical for both variants
    for old, new in SIM_ONLY:
        if old not in out:
            sys.exit("%s: simulation rewrite marker not found" % name)
        out = out.replace(old, new)
    write(src, out)
    return src


def say(line):
    """One line, flushed: a step the runner kills at its time limit still
    leaves its log readable instead of an empty file."""
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def run(ghdl, work, name, src, gapped, vmode=0, gens=None):
    gens = dict(gens or {})
    gens["VMODE"] = vmode
    key = (name, gapped, tuple(sorted(gens.items())))
    if key in _CACHE:
        return _CACHE[key]
    _SEQ[0] += 1
    obj = os.path.join(work, "obj%d-%s%s-m%d" % (_SEQ[0], name,
                                                  "-gap" if gapped else "",
                                                  vmode))
    os.makedirs(obj)
    trace = os.path.join(obj, "trace.txt")
    steps = [
        [ghdl, "-a", "--std=93c", "--workdir=" + obj, src],
        [ghdl, "-a", "--std=93c", "--workdir=" + obj, BENCH],
        [ghdl, "-e", "--std=93c", "--workdir=" + obj, "tb_ascal_stage"],
    ]
    for cmd in steps:
        done = subprocess.run(cmd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        if done.returncode != 0:
            sys.exit("ghdl %s failed:\n%s" % (cmd[1], done.stdout[-4000:]))
    # stop once the bench has filled its window; a gapped clock takes
    # 4/(4-OCE_LOW) clocks to reach the same number of enabled ticks
    start = int(gens.get("TRACE_START", 14000))
    length = int(gens.get("TRACE_LEN", 2000))
    low = int(gens.get("OCE_LOW", 1)) if gapped else 0
    ticks = start + length
    if gapped:
        ticks = ticks * 4 // (4 - low) + 8
    stop = "%dus" % (ticks / 100 + 12)
    cmd = [ghdl, "-r", "--std=93c", "--workdir=" + obj, "tb_ascal_stage",
           "-gTRACE_FILE=" + trace, "--stop-time=" + stop]
    if gapped:
        cmd.insert(-1, "-gOCE_GAPPED=true")
    for k, v in sorted(gens.items()):
        cmd.insert(-1, "-g%s=%s" % (k, v))
    done = subprocess.run(cmd, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if gens.get("STALL_EVERY") and "STALL held=" not in done.stdout:
        sys.exit("the stub never held a read command: --stall did nothing")
    # and the same for the clock: a gapped run that never held o_ce low would
    # otherwise be a second copy of the plain one and still pass
    if gapped and "OCE low=" not in done.stdout:
        sys.exit("o_ce was never held low: the gapped clock did not arrive")
    # a long gap is a claim about a run of disabled clocks, so the bench has to
    # have seen one: the longest run it reports is compared with the request
    if low > 1:
        runs = [int(m) for m in re.findall(r"OCE run=(\d+)", done.stdout)]
        if not runs or max(runs) < low:
            sys.exit("no run of %d low clocks (saw %s)"
                     % (low, runs or "none"))
    # a read is a burst: one has to complete, and the stub checks that every
    # beat the command asked for came back -- the old stub answered without
    # counting, so a short burst read as a scaler that merely went quiet
    if "BURST done=" not in done.stdout:
        sys.exit("no read burst completed: the scaler never read a line")
    short = [l for l in done.stdout.splitlines() if "BURST short" in l]
    if short:
        sys.exit("a burst came back short:\n%s" % "\n".join(short[:5]))
    err = [l for l in done.stdout.splitlines() if "error" in l.lower()]
    if err and not os.path.isfile(trace):
        sys.exit("simulation failed:\n%s" % "\n".join(err[:5]))
    if not os.path.isfile(trace):
        sys.exit("no trace written")
    rows = []
    for line in read(trace).splitlines():
        parts = line.split()
        if len(parts) == 9:
            rows.append(parts[1:])
    # how many reads the stub held off because the previous burst was still
    # coming back: legal, and worth printing so the back-pressure is visible
    busy = 0
    for m in re.findall(r"BURST busy=(\d+)", done.stdout):
        busy = max(busy, int(m))
    _CACHE[key] = (rows, busy)
    return rows, busy


def check(head, stage, expect, gapped, video="nearest"):
    """Every guard, then the delay itself, over a window of `expect` ticks.

    The count is asserted rather than compared: two traces that both stopped
    early -- a stub deadlock does that to both variants at once -- would
    otherwise agree on the prefix and pass.
    """
    mode = "%s, %s" % (video, "gapped o_ce" if gapped else "o_ce every clock")
    if len(head) != expect:
        return ["%s: head traced %d ticks, the window is %d"
                % (mode, len(head), expect)]
    if len(stage) not in (expect, expect - 1):
        return ["%s: stage traced %d ticks, the window is %d"
                % (mode, len(stage), expect)]
    payload = set(tuple(r) for r in head)
    if len(payload) < 50:
        return ["%s: outputs barely move (%d distinct samples)"
                % (mode, len(payload))]
    if not any(r[0] == "1" for r in head):
        return ["%s: o_de never asserts" % mode]
    if len(set(r[5] + r[6] + r[7] for r in head)) < 20:
        return ["%s: rgb is a constant" % mode]
    # the o_pev pipeline only reaches the outputs through o_brd, so a trace
    # whose border never moves says nothing about it
    if len(set(r[4] for r in head)) < 2:
        return ["%s: brd never moves, so the border enable is untraced" % mode]
    bad = 0
    first = None
    # every tick the stage did emit is compared, so a stage that ran longer
    # than the head cannot leave its last tick unchecked
    for i in range(1, len(stage)):
        if stage[i] != head[i - 1]:
            bad += 1
            if first is None:
                first = (i, head[i - 1], stage[i])
    if bad:
        detail = ""
        if first:
            detail = ("\n  first at tick %d: head=%s stage=%s"
                      % (first[0], " ".join(first[1]), " ".join(first[2])))
        return ["%s: %d of %d ticks are not the head trace delayed by one"
                % (mode, bad, len(stage) - 1) + detail]
    return []


def same_trace(reference, split, expect, label):
    """The split trace must be identical to the old luminance trace."""
    if len(reference) != expect:
        return ["%s: reference traced %d ticks, the window is %d"
                % (label, len(reference), expect)]
    if len(split) != expect:
        return ["%s: split traced %d ticks, the window is %d"
                % (label, len(split), expect)]
    payload = set(tuple(r) for r in reference)
    if len(payload) < 50:
        return ["%s: outputs barely move (%d distinct samples)"
                % (label, len(payload))]
    if not any(r[0] == "1" for r in reference):
        return ["%s: o_de never asserts" % label]
    if len(set(r[5] + r[6] + r[7] for r in reference)) < 20:
        return ["%s: rgb is a constant" % label]
    bad = 0
    first = None
    for i in range(expect):
        if split[i] != reference[i]:
            bad += 1
            if first is None:
                first = (i, reference[i], split[i])
    if bad:
        detail = ""
        if first:
            detail = ("\n  first at tick %d: old=%s split=%s"
                      % (first[0], " ".join(first[1]), " ".join(first[2])))
        return ["%s: %d of %d ticks differ from the old luminance trace"
                % (label, bad, expect) + detail]
    return []


def adaptive_lum(work, ghdl):
    """Check the split horizontal adaptive luminance against the old logic."""
    problems = []
    gens = {"POLY": "true", "ADAPTIVE": "true",
            "TRACE_START": 14000, "TRACE_LEN": 2500}
    old_src = build(work, "lum_old", mutate=OLD_LUM)
    split_src = build(work, "lum_split")
    control_src = build(work, "lum_control", mutate=CONTROL_LUM)
    reference, _ = run(ghdl, work, "lum_old", old_src, False,
                       vmode=4, gens=gens)
    split, _ = run(ghdl, work, "lum_split", split_src, False,
                   vmode=4, gens=gens)
    control, _ = run(ghdl, work, "lum_control", control_src, False,
                     vmode=4, gens=gens)
    label = "poly adaptive luminance"
    fails = same_trace(reference, split, 2500, label)
    if fails:
        problems.extend(fails)
        say("FAIL %s" % label)
    else:
        say("ok   %s: old full-max logic matches "
            "(%d ticks, %d distinct samples)"
            % (label, len(split),
               len(set(tuple(r) for r in split))))
    diff = sum(1 for a, b in zip(reference, control) if a != b)
    diff += abs(len(reference) - len(control))
    if diff == 0:
        problems.append("%s: swapped pixel select control was not rejected"
                        % label)
        say("FAIL control (adaptive luminance pixel select swapped)")
    else:
        say("ok   control (adaptive luminance pixel select swapped): "
            "rejected (%d ticks differ)" % diff)
    return problems


def check_width(rows, width, label):
    """The wide trace must contain an exact-width active line.

    `o_de` asserting for the full width is not enough by itself: the first
    and last pixels of that run have to carry the moving picture too, or a
    line buffer that wrapped past its depth could still look active.
    """
    runs = []
    start = None
    for i, r in enumerate(rows):
        if r[0] == "1":
            if start is None:
                start = i
        elif start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(rows)))
    longest = max([b - a for a, b in runs] or [0])
    if longest > width:
        return ["%s: active run is %d ticks, wider than %d"
                % (label, longest, width)]
    full = [(a, b) for a, b in runs if b - a == width]
    if not full:
        return ["%s: no exact %d-pixel active run (longest %d)"
                % (label, width, longest)]
    out = []
    for index, (a, b) in enumerate(full):
        active = rows[a:b]
        tag = label
        if len(full) > 1:
            tag = "%s, active line %d" % (label, index + 1)
        whole = set(tuple(r) for r in active)
        if len(whole) < 50:
            out.append("%s: the %d-pixel active line does not move "
                       "(%d samples)" % (tag, width, len(whole)))
        first = set(tuple(r) for r in active[:128])
        last = set(tuple(r) for r in active[-128:])
        for edge, part, seen in (("first", active[:128], first),
                                 ("last", active[-128:], last)):
            if len(seen) < 2:
                out.append("%s: %s 128 pixels of the line do not move "
                           "(%d samples)" % (tag, edge, len(seen)))
            if not any(any(int(v) for v in r[5:8]) for r in part):
                out.append("%s: %s 128 pixels of the line are black"
                           % (tag, edge))
        if first == last:
            out.append("%s: the first and last 128 pixels are the same picture"
                       % tag)
    return out


def width_controls(width, label):
    """Synthetic controls for `check_width`: one good line, three bad ones."""
    base = [["1", "0", "0", "0", "0",
             str(x & 31), str((x >> 5) & 31), str((x >> 10) & 31)]
            for x in range(width)]
    problems = []
    if check_width(base, width, label):
        problems.append("%s: an exact-width moving line was rejected" % label)
    short = base[:-1]
    fails = check_width(short, width, label + ", short-line control")
    if not any("no exact %d-pixel active run" % width in f for f in fails):
        problems.append("%s: a line one tick short was not rejected" % label)
    long = base + [base[-1][:]]
    fails = check_width(long, width, label + ", long-line control")
    if not any("wider than %d" % width in f for f in fails):
        problems.append("%s: a line one tick long was not rejected" % label)
    wrong = [r[:] for r in base]
    wrong[-128:] = [r[:] for r in base[:128]]
    fails = check_width(wrong, width, label + ", wrong-edge control")
    if not any("first and last 128 pixels are the same picture" in f
               for f in fails):
        problems.append("%s: a repeated-edge picture was not rejected" % label)
    return problems


def main():
    keep = "--keep" in sys.argv
    ghdl = None
    if "--ghdl" in sys.argv:
        ghdl = sys.argv[sys.argv.index("--ghdl") + 1]
    ghdl = find_ghdl(ghdl)

    work = tempfile.mkdtemp(prefix="ascal-stage-")
    say("ghdl: %s" % ghdl)
    say("work: %s" % work)
    problems = []
    if "--adaptive-lum" in sys.argv:
        try:
            problems = adaptive_lum(work, ghdl)
        finally:
            if not keep:
                shutil.rmtree(work, ignore_errors=True)
        if problems:
            say("\ncheck_ascal_stage: FAIL")
            for p in problems:
                say("  " + p)
            return 1
        say("\ncheck_ascal_stage: PASS")
        return 0
    try:
        hunks = stage_hunks()
        head_src = build(work, "head")
        stage_src = build(work, "stage", hunks)
        modes = (sys.argv[sys.argv.index("--modes") + 1].split(",")
                 if "--modes" in sys.argv else ["plain", "gapped"])
        videos = (sys.argv[sys.argv.index("--video") + 1].split(",")
                  if "--video" in sys.argv else ["nearest"])
        for v in videos:
            if v not in VIDEO:
                sys.exit("unknown --video %r (have %s)"
                         % (v, ", ".join(sorted(VIDEO))))
        geometries = (sys.argv[sys.argv.index("--geometry") + 1].split(",")
                      if "--geometry" in sys.argv else ["up"])
        for geometry in geometries:
            if geometry not in GEOMETRY:
                sys.exit("unknown --geometry %r (have %s)"
                         % (geometry, ", ".join(sorted(GEOMETRY))))
        if "--full-frame" in sys.argv:
            for geometry in geometries:
                if geometry in WIDE:
                    sys.exit("--full-frame does not fit the wide geometries")
        if "--stall" in sys.argv:
            base_stall = {"STALL_EVERY": 64, "STALL_LEN": 3}
        else:
            base_stall = {}
        gaps = ([int(g) for g in
                 sys.argv[sys.argv.index("--gap-len") + 1].split(",")]
                if "--gap-len" in sys.argv else [1])
        for g in gaps:
            if not 0 < g < 4:
                sys.exit("--gap-len takes 1..3, comma separated")
        if "--control" in sys.argv:
            # a stage that shifts the picture but carries the wrong pixels must
            # fail the same comparison the real stage passes, and in the same
            # clock -- a control that is only ever plain would not test a
            # gapped run. Both controls are run in both clocks: the second is
            # the border one, and a plain-only run would leave the gapped
            # clock's border untested.
            for index, (what, mutation) in enumerate(
                    (("shifted picture", CONTROL),
                     ("border one pixel out", CONTROL_BORDER))):
                bad_src = build(work, "control%d" % index, hunks, mutation)
                for gapped in [m == "gapped" for m in modes]:
                    gens = {"OCE_LOW": gaps[0]} if gapped else {}
                    head, _ = run(ghdl, work, "head", head_src, gapped,
                                  gens=gens)
                    bad, _ = run(ghdl, work, "control%d" % index, bad_src,
                                 gapped, gens=gens)
                    label = "control (%s), %s" % (
                        what, "gapped o_ce" if gapped else "o_ce every clock")
                    if check(head, bad, 2000, gapped):
                        say("ok   %s: a wrong stage is rejected" % label)
                    else:
                        problems.append("%s: a broken stage passed the check"
                                        % label)
                        say("FAIL %s" % label)
        for geometry in geometries:
            if geometry in WIDE:
                control = width_controls(WIDE[geometry],
                                          "width control, %s" % geometry)
                if control:
                    problems.extend(control)
                    say("FAIL width control, %s" % geometry)
                else:
                    say("ok   width control, %s: exact line accepted; "
                        "short, long and wrong-edge controls rejected"
                        % geometry)
            extra = dict(GEOMETRY[geometry])
            if "--full-frame" in sys.argv:
                extra["TRACE_LEN"] = 11200
            extra.update(base_stall)
            expect = int(extra.get("TRACE_LEN", 2000))
            for gapped in [m == "gapped" for m in modes]:
                # the gap length is a claim about a run of disabled clocks,
                # so it is
                # run as a list: a guard that only ever sees three would be a
                # guard tuned to three
                for gap in (gaps if gapped else [1]):
                    for video in videos:
                        vmode = VIDEO[video]
                        gens = dict(extra)
                        if gapped:
                            gens["OCE_LOW"] = gap
                        if vmode >= 4:
                            gens["POLY"] = "true"
                        head, busy = run(ghdl, work, "head", head_src, gapped,
                                         vmode, gens)
                        stage, _ = run(ghdl, work, "stage", stage_src, gapped,
                                       vmode, gens)
                        label = "%s, %s" % (
                            video, "gapped o_ce" if gapped
                            else "o_ce every clock")
                        if geometry != "up":
                            label = "%s, %s" % (label, geometry)
                        if "TRACE_LEN" in extra and geometry not in WIDE:
                            label = "%s, full frame" % label
                        if "STALL_EVERY" in extra:
                            label = "%s, stalls" % label
                        if gap > 1:
                            label = "%s, %d-clock gaps" % (label, gap)
                        if busy:
                            label = "%s, %d busy waits" % (label, busy)
                        fails = check(head, stage, expect, gapped, video)
                        if geometry in WIDE:
                            fails += check_width(head, WIDE[geometry], label)
                        if fails:
                            problems.extend(fails)
                            say("FAIL %s" % label)
                        else:
                            say("ok   %s: %d ticks, %d distinct samples"
                                % (label, len(head),
                                   len(set(tuple(r) for r in head))))
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    if problems:
        say("\ncheck_ascal_stage: FAIL")
        for p in problems:
            say("  " + p)
        return 1
    say("\ncheck_ascal_stage: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
