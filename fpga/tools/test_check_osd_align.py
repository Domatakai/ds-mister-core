#!/usr/bin/env python3
"""Self-test for the row gate in check_osd_align.py.

The row model is the one bench small enough to sit in preflight's guards, so
its arithmetic has to be checkable without iverilog, a build tree or a
simulation. Every case calls the checker's own functions on traces built
here, or on a copy of the module whose threshold has moved:

  python fpga/tools/test_check_osd_align.py

One line per case; exits 1 if any of them fails. Nothing is simulated and
nothing outside a temporary directory is written.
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


def quiet(fn, *args):
    """Run a checker function with its own commentary swallowed."""
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def trace(lines, start, height, frames=(4, 5), lit=256):
    """A result whose `frames` carry `height` drawn lines from line `start`."""
    rows = []
    for f in frames:
        for i in range(height):
            rows.append("line %d de 512 osd %d first 33 last 288"
                        % (start + (f - 1) * lines + i, lit))
    return {"rows": rows, "out": "", "lag": 1, "pass": True}


def main():
    check("OSD_HEIGHT is the module's 64", C.osd_height() == 64,
          C.osd_height())
    check("the four thresholds are the module's",
          C.osd_thresholds() == [320, 640, 960, 1280], C.osd_thresholds())

    # a 320-line frame takes multiscan 1: 128 lines from line 96, so the
    # rows are 97..224 of each drawn frame
    good = trace(320, 97, 128)
    problems = []
    quiet(C.osd_rows, good, 320, "a 320-line frame", problems)
    check("a correct 320-line frame passes", not problems, problems)

    problems = []
    quiet(C.osd_rows, trace(320, 97, 64), 320, "half the rows", problems)
    check("64 rows where 128 are due are rejected",
          any("not 128 rows" in p for p in problems), problems)

    problems = []
    quiet(C.osd_rows, trace(320, 97, 128, frames=(5, 6)), 320,
          "the wrong frames", problems)
    check("the wrong frames are rejected", bool(problems), problems)

    problems = []
    quiet(C.osd_rows, trace(320, 97, 128, lit=0), 320, "no pixels",
          problems)
    check("a run of empty lines is rejected", bool(problems), problems)

    check("finish with nothing is 0", quiet(C.finish, []) == 0)
    check("finish with a problem is 1", quiet(C.finish, ["x"]) == 1)

    # the gate's numbers come from the module, so a threshold that moves in
    # sys/osd.v must move the expectation -- and the old trace must fail
    source = io.open(C.OSD, "r", newline="").read()
    moved = source.replace("v_cnt < 320", "v_cnt < 300", 1)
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
        quiet(C.osd_rows, trace(319, 128, 64), 319, "a 319-line frame",
              problems)
        check("and the 319-line expectation moves with it", bool(problems),
              problems)
        problems = []
        quiet(C.osd_rows, trace(319, 96, 128), 319, "a 319-line frame",
              problems)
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
