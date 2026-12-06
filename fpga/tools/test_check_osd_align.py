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
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_osd_align as C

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


def trace(lines, start, height, frames=(4, 5), lit=256):
    """A result whose `frames` carry `height` drawn lines from line `start`."""
    rows = []
    for f in frames:
        for i in range(height):
            rows.append("line %d de 512 osd %d first 33 last 288"
                        % (start + (f - 1) * lines + i, lit))
    return {"rows": rows, "out": "", "lag": 1, "pass": True}


def fixture(lines, frames=(4, 5)):
    """A trace of what the checker's model says the frame should carry."""
    start, height = C.rows_model(lines)
    return trace(lines, start + 1, height, frames)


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
    quiet(C.check_shipped, problems)
    check("the module is the recorded design", not problems, problems)

    # every fixture below is the model's own answer, so what these cases pin
    # is the interface -- a run of `height` lines from `start`, on the
    # bench's last two frames -- rather than a hand-copied row count. A
    # module constant that moves shows up in the threshold case at the end.
    start, height = C.rows_model(320)
    problems = []
    quiet(C.osd_rows, fixture(320), 320, "a 320-line frame", problems)
    check("a correct 320-line frame passes", not problems, problems)

    problems = []
    quiet(C.osd_rows, trace(320, start + 1, height // 2), 320,
          "half the rows", problems)
    check("%d rows where %d are due are rejected" % (height // 2, height),
          any("not %d rows" % height in p for p in problems), problems)

    problems = []
    quiet(C.osd_rows, fixture(320, frames=(5, 6)), 320, "the wrong frames",
          problems)
    check("the wrong frames are rejected", bool(problems), problems)

    problems = []
    quiet(C.osd_rows, trace(320, start + 1, height, lit=0), 320,
          "no pixels", problems)
    check("a run of empty lines is rejected", bool(problems), problems)

    check("finish with nothing is 0", quiet(C.finish, []) == 0)
    check("finish with a problem is 1", quiet(C.finish, ["x"]) == 1)

    # the picture half: a band wholly inside the overlay must leave no MARK
    # pixel, and the fill check reads the run's own lag as a position. These
    # cases prove the checker's model of the bench's trace, not the bench's
    # printed numbers: the columns and the lag are the bench's (129..384,
    # 1) and are supplied here rather than measured, so a bench change would
    # have to be caught by the bench, not by this file.
    colour = C.osd_colour()
    wanted = C.composite(C.VIDEO, colour)
    first, last = 129, 384
    band = video([vrow(2, 512, 0, 256, 256, -1, -1, first, last, wanted,
                       C.MARK_W)])
    problems = []
    gap = quiet(C.picture_bar, band, wanted, "a band inside", problems,
                C.BAND_AT)
    check("a band wholly inside the overlay passes", not problems, problems)
    check("and it reports the overlay's start as its gap",
          gap == first + 1, gap)

    survives = video([vrow(2, 512, 1, 256, 256, -1, -1, first, last, wanted,
                           C.MARK_W - 1)])
    problems = []
    quiet(C.picture_bar, survives, wanted, "a band with a survivor",
          problems, C.BAND_AT)
    check("a pixel of the band surviving is rejected", bool(problems),
          problems)

    level = video([vrow(2, 512, 512 - 256 - 1, 1, 256, 1, 511, first, last,
                        wanted, 0)])
    problems = []
    quiet(C.picture_fill, level, wanted, "a level", problems)
    check("a level under the overlay passes", not problems, problems)

    early = video([vrow(2, 512, 512 - 256, 0, 256, 0, 511, first, last,
                        wanted, 0)])
    problems = []
    quiet(C.picture_fill, early, wanted, "a level one clock early", problems)
    check("a level whose lag does not match is rejected", bool(problems),
          problems)

    # the gate's numbers come from the module, so a threshold that moves in
    # sys/osd.v must move the expectation -- and the old trace must fail
    old_start, old_height = C.rows_model(319)
    source = io.open(C.OSD, "r", newline="").read()
    moved = source.replace("v_cnt < %d" % C.LADDER[0], "v_cnt < 300", 1)
    check("the module has the 320 threshold to move", moved != source)
    root = tempfile.mkdtemp(prefix="osdgate")
    path = os.path.join(root, "osd.v")
    io.open(path, "w", newline="").write(moved)
    was = C.OSD
    C.OSD = path
    C.osd_source.cache_clear()
    try:
        check("a moved threshold is read", C.osd_thresholds()[0] == 300,
              C.osd_thresholds())
        problems = []
        quiet(C.check_shipped, problems)
        check("and the checker itself rejects it", bool(problems), problems)
        problems = []
        quiet(C.osd_rows, trace(319, old_start + 1, old_height), 319,
              "a 319-line frame", problems)
        check("and the 319-line expectation moves with it", bool(problems),
              problems)
        problems = []
        quiet(C.osd_rows, fixture(319), 319, "a 319-line frame", problems)
        check("the moved threshold's own frame passes", not problems,
              problems)
    finally:
        C.OSD = was
        C.osd_source.cache_clear()
        shutil.rmtree(root, ignore_errors=True)

    if failures:
        for name, detail in failures:
            print("FAIL %s: %r" % (name, detail))
        print("\ntest_check_osd_align: FAIL")
        return 1
    print("\ntest_check_osd_align: PASS (%d cases)" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
