#!/usr/bin/env python3
"""Self-test for the row gate in check_osd_align.py.

The row model is the one bench small enough to sit in preflight's guards, so
its arithmetic has to be checkable without iverilog, a build tree or a
simulation. Every case calls the checker's own functions on traces built
here, or on a copy of the module whose threshold has moved:

  python fpga/tools/test_check_osd_align.py

One line per case; exits 1 if any of them fails. Nothing is simulated and
nothing outside a temporary directory is written. The row cases derive their
frames from the checker's own constants and the module's own thresholds; the
picture cases build a trace from the bench's numbers by hand, so they prove
the checker's model rather than the bench's arithmetic.
"""

import contextlib
import io
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_osd_align as C
import osd_align_model as M

failures = []
count = 0


def check(name, good, detail=""):
    global count
    count += 1
    print("%-58s %s" % (name, "ok" if good else "FAIL"))
    if not good:
        failures.append((name, detail))


def quiet(fn, *args, **kw):
    """Run a checker function with its own commentary swallowed."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kw)


def trace(lines, start, height, frames=(4, 5), lit=M.WIDTH):
    """A result whose `frames` carry `height` drawn lines from line `start`."""
    rows = []
    for f in frames:
        for i in range(height):
            rows.append("line %d de 512 osd %d first 33 last 288"
                        % (start + (f - 1) * lines + i, lit))
    return {"rows": rows, "out": "", "lag": 1, "pass": True}


def fixture(lines, frames=(4, 5)):
    """A trace of what the checker's model says the frame should carry."""
    start, height = M.rows_model(lines)
    return trace(lines, start + 1, height, frames)


def with_module(text, fn):
    """Run `fn` with sys/osd.v's contents replaced by `text`.

    The module is parsed in osd_align_model, so the path to redirect is that
    module's, not the name this file imports.
    """
    root = tempfile.mkdtemp(prefix="osdgate")
    path = os.path.join(root, "osd.v")
    io.open(path, "w", newline="").write(text)
    model = sys.modules[M.osd_source.__module__]
    was = model.OSD
    model.OSD = path
    M.osd_source.cache_clear()
    try:
        return fn()
    finally:
        model.OSD = was
        M.osd_source.cache_clear()
        shutil.rmtree(root, ignore_errors=True)


def video(rows):
    """A result whose trace is the video run's lines."""
    return {"out": "\n".join(rows), "rows": rows, "lag": 1, "pass": True}


def vrow(line, de, mk, bg, osd, mfirst, mlast, first, last, oval, vary):
    """One `video line` row, in the bench's own order."""
    return ("video line %d de %d mk %d bg %d osd %d mfirst %d mlast %d"
            " first %d last %d oval %06x vary %d"
            % (line, de, mk, bg, osd, mfirst, mlast, first, last, oval, vary))


def main():
    # the checker is the one record of the shipped design: this case asks it
    # rather than restating the numbers, and check_shipped compares the
    # module against both at once
    problems = []
    quiet(M.check_shipped, problems)
    check("the module is the recorded design", not problems, problems)

    # every fixture below is the model's own answer, so what these cases pin
    # is the interface -- a run of `height` lines from `start`, on the
    # bench's last two frames -- rather than a hand-copied row count. A
    # module constant that moves shows up in the threshold case at the end.
    start, height = M.rows_model(320)
    problems = []
    quiet(M.osd_rows, fixture(320), 320, "a 320-line frame", problems)
    check("a correct 320-line frame passes", not problems, problems)

    problems = []
    quiet(M.osd_rows, trace(320, start + 1, height // 2), 320,
          "half the rows", problems)
    check("%d rows where %d are due are rejected" % (height // 2, height),
          any("not %d rows" % height in p for p in problems), problems)

    problems = []
    quiet(M.osd_rows, fixture(320, frames=(5, 6)), 320, "the wrong frames",
          problems)
    check("the wrong frames are rejected", bool(problems), problems)

    problems = []
    quiet(M.osd_rows, trace(320, start + 1, height, lit=0), 320,
          "no pixels", problems)
    check("a run of empty lines is rejected", bool(problems), problems)

    check("finish with nothing is 0", quiet(C.finish, []) == 0)
    check("finish with a problem is 1", quiet(C.finish, ["x"]) == 1)

    # a failed tree has no columns; comparing anyway would report "the
    # overlay moved" on top of the failure the trace check already recorded
    problems = []
    quiet(C.check_pictures, None, {"pass": False, "drawn": 0}, None, None,
          None, problems)
    check("a failed tree skips the pictures rather than inventing a move",
          len(problems) == 1 and "own run failed" in problems[0], problems)

    # the picture half: a band wholly inside the overlay must leave no MARK
    # pixel, and the fill check reads the run's own lag as a position. These
    # cases prove the checker's model of the bench's trace, not the bench's
    # printed numbers: the columns and the lag are the bench's (129..384,
    # 1) and are supplied here rather than measured, so a bench change would
    # have to be caught by the bench, not by this file.
    colour = M.osd_colour()
    wanted = M.composite(M.VIDEO, colour)
    first, last = 129, 384
    wide = M.osd_width()
    band = video([vrow(2, 512, 0, 512 - wide, wide, -1, -1, first, last,
                       wanted, M.MARK_W)])
    problems = []
    gap = quiet(M.picture_bar, band, wanted, "a band inside", problems,
                M.BAND_AT)
    check("a band wholly inside the overlay passes", not problems, problems)
    check("and it reports the overlay's start as its gap",
          gap == first + 1, gap)

    survives = video([vrow(2, 512, 1, 512 - wide, wide, -1, -1, first, last,
                           wanted, M.MARK_W - 1)])
    problems = []
    quiet(M.picture_bar, survives, wanted, "a band with a survivor",
          problems, M.BAND_AT)
    check("a pixel of the band surviving is rejected", bool(problems),
          problems)

    level = video([vrow(2, 512, 512 - wide - 1, 1, wide, 1, 511, first,
                        last, wanted, 0)])
    problems = []
    quiet(M.picture_fill, level, wanted, "a level", problems)
    check("a level under the overlay passes", not problems, problems)

    early = video([vrow(2, 512, 512 - wide, 0, wide, 0, 511, first, last,
                        wanted, 0)])
    problems = []
    quiet(M.picture_fill, early, wanted, "a level one clock early", problems)
    check("a level whose lag does not match is rejected", bool(problems),
          problems)

    # the trace check's failure branches, with the simulator replaced: a
    # stage whose rows differ, an edge that does not follow the width, and a
    # delay of two clocks. Passing paths are the runs' job; these are the
    # branches no passing run can reach.
    def probe_trace(broken):
        def fake_run(work, name, src, width, delay=0, video=0, taps=0,
                     fill=0, mark_at=M.MARK_AT, settle=None, lines=None):
            if name.startswith("control"):
                # a wrong tree must not read like the right one, or the
                # controls would report problems that mask the fault
                return {"rows": ["line 1 de 512 osd 256 first 40 last 288"],
                        "edge": 129, "drawn": 1, "pass": True, "start": 10,
                        "lag": 1, "out": ""}
            out = {"rows": ["line 1 de %d osd 256 first 33 last 288" % width],
                   "edge": 129 if width == 512 else 193, "drawn": 1,
                   "pass": True, "start": 11 if name == "late" else 10,
                   "lag": 1, "out": ""}
            if broken == "stage" and name == "stage" and width == 512:
                out["rows"] = ["line 1 de 512 osd 256 first 34 last 288"]
            if broken == "edge" and width == 640:
                out["edge"] = 200
            if broken == "delay" and name == "late":
                out["start"] = 12
            return out

        was_run, was_build = C.run, C.build
        C.run = fake_run
        C.build = lambda *a, **kw: "a source"
        try:
            problems = []
            quiet(C.check_trace, "/tmp/none", "head", "stage", [], problems)
        finally:
            C.run, C.build = was_run, was_build
        return problems

    for broken, said, wanted in (
            ("stage", "a stage fault", "the cut moves the picture"),
            ("edge", "an edge fault", "the edge moved"),
            ("delay", "a delay fault", "the delay moved the first de_out")):
        problems = probe_trace(broken)
        check("%s is the one rejection" % said,
              len(problems) == 1 and wanted in problems[0], problems)

    # the taps ladder against a tree whose own bar reported no distance:
    # each tap's bar sits `taps` columns further back, so the ladder fills,
    # and there is nothing to subtract it from. The fake's mask run is clean,
    # so the guard's own problem is the only one either way.
    #
    # No shipped tree reaches this state. Measured: with the picture delayed
    # by one register in a copy of sys/osd.v, all four bars -- the still one
    # and the three taps -- shift one column (mfirst 42, 43, 44, 45 against
    # the columns the bar is due at), the ladder stays empty, and the guard
    # does not fire. It is a caller's contract, not a design state.
    def fake_bar(work, name, src, width, delay=0, video=0, taps=0, fill=0,
                 mark_at=M.MARK_AT, settle=None, lines=None):
        if name == "control-mask":
            out = "video line 2 de 512 mk 0 bg 256 osd 256 mfirst -1"
            out += " mlast -1 first 129 last 384 oval 000000 vary 32"
        else:
            lo = M.MARK_AT + 1 + taps
            out = ("video line 2 de 512 mk 32 bg 224 osd 256 mfirst %d"
                   " mlast %d first 129 last 384 oval 000000 vary 0"
                   % (lo, lo + M.MARK_W - 1))
        return {"pass": True, "drawn": 1, "edge": 129, "start": 10,
                "lag": 1, "rows": [], "out": out}

    was_run, was_build = C.run, C.build
    C.run = fake_bar
    C.build = lambda *a, **kw: "a source"
    try:
        problems = []
        quiet(C.check_picture_taps, "/tmp/none", "head", 0, None, problems)
    finally:
        C.run, C.build = was_run, was_build
    check("a ladder with no distance to read is the only problem",
          len(problems) == 1 and "no distance to read" in problems[0],
          problems)

    # the gate's numbers come from the module, so a threshold that moves in
    # sys/osd.v must move the expectation -- and the old trace must fail
    old_start, old_height = M.rows_model(319)
    source = io.open(M.OSD, "r", newline="").read()
    moved = source.replace("v_cnt < %d" % M.LADDER[0], "v_cnt < 300", 1)
    check("the module has the 320 threshold to move", moved != source)
    def moved_module():
        check("a moved threshold is read", M.osd_thresholds()[0] == 300,
              M.osd_thresholds())
        problems = []
        quiet(M.check_shipped, problems)
        check("and the checker itself rejects it", bool(problems), problems)
        problems = []
        quiet(M.osd_rows, trace(319, old_start + 1, old_height), 319,
              "a 319-line frame", problems)
        check("and the 319-line expectation moves with it", bool(problems),
              problems)
        problems = []
        quiet(M.osd_rows, fixture(319), 319, "a 319-line frame", problems)
        check("the moved threshold's own frame passes", not problems,
              problems)

    with_module(moved, moved_module)

    # the record pins the overlay's width and its colour as well as the
    # ladder: a module that covers more pixels, or mixes them with another
    # OSD_COLOR, is a different design and not a different run
    for label, pattern, value in (
            ("width", r"(OSD_WIDTH\s*=\s*12'd)\d+", "320"),
            ("colour", r"(OSD_COLOR\s*=\s*3'd)\d+", "7")):
        text, found = re.subn(pattern, r"\g<1>" + value, source, count=1)
        check("the module has its %s to move" % label, found == 1,
              found)
        problems = []

        def ask(problems=problems):
            quiet(M.check_shipped, problems)

        with_module(text, ask)
        check("the record rejects a moved %s" % label, bool(problems),
              problems)

    if failures:
        for name, detail in failures:
            print("FAIL %s: %r" % (name, detail))
        print("\ntest_check_osd_align: FAIL")
        return 1
    print("\ntest_check_osd_align: PASS (%d cases)" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
