#!/usr/bin/env python3
"""The suite's per-step time cap has to be read from the right place.

A cap that fits one long bench is five times what a hung bench needs, so it
belongs to a step rather than to the run. These cases pin the parse: a cap
on the line, no cap, a word that only looks like one, and the real snippet
still giving the OSD bench its own number.

  python fpga/tools/test_run_benches.py

One line per case; exits 1 if any of them fails. Nothing is run.
"""

import datetime
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench_guard  # noqa: E402
import run_benches  # noqa: E402
import selftest  # noqa: E402

cases = selftest.Cases()
check = cases.check


def dump_cases():
    """A dump lands in the tree; the step's end takes it to the temp folder."""
    folder = tempfile.mkdtemp(prefix="ndsdumps")
    into = tempfile.mkdtemp(prefix="ndsdumpsv")
    empty = tempfile.mkdtemp(prefix="ndsdumpse")
    try:
        open(os.path.join(folder, "tb_a.vcd"), "w").write("one")
        open(os.path.join(folder, "tb_a.sv"), "w").write("not a dump")
        moved = run_benches.move_dumps(folder, into)
        check("a dump is moved and its bench is not",
              moved == 1 and not os.path.exists(os.path.join(folder,
                                                             "tb_a.vcd")),
              moved)
        check("the moved dump is in the temp folder",
              open(os.path.join(into, "tb_a.vcd")).read() == "one", "")
        open(os.path.join(folder, "tb_a.vcd"), "w").write("two")
        run_benches.move_dumps(folder, into)
        check("a second run replaces the older dump",
              open(os.path.join(into, "tb_a.vcd")).read() == "two", "")
        check("a folder with no dump moves none",
              run_benches.move_dumps(empty, into) == 0, "")
    finally:
        for path in (folder, into, empty):
            shutil.rmtree(path, ignore_errors=True)


def quote_cases():
    """The README's quoted verdict, checked against a bench's own log."""
    quotes = {"vvp /tmp/tb_x": "tb_x: PASS"}
    quiet = run_benches.stale("vvp /tmp/tb_x", "noise\ntb_x: PASS\n", quotes)
    check("a quoted bench verdict the log prints is quiet", quiet == "",
          quiet)
    said = run_benches.stale("vvp /tmp/tb_x", "tb_y: PASS\n", quotes)
    check("a quoted verdict the log no longer prints is reported",
          "tb_x: PASS" in said, said)
    check("a step that runs nothing is not compared",
          run_benches.stale(None, "", quotes) == "",
          run_benches.stale(None, "", quotes))


def main():
    quote_cases()
    dump_cases()
    check("a line without a cap has none",
          run_benches.cap_of("python tools/check_memmap.py") is None,
          run_benches.cap_of("python tools/check_memmap.py"))

    check("a cap after a comment is read",
          run_benches.cap_of("python tools/check_osd_align.py  # cap 600")
          == 600,
          run_benches.cap_of("python tools/check_osd_align.py  # cap 600"))

    check("a cap with no space is read",
          run_benches.cap_of("iverilog -o x a.sv b.sv  #cap 45") == 45,
          run_benches.cap_of("iverilog -o x a.sv b.sv  #cap 45"))

    check("a word that starts with cap is not a cap",
          run_benches.cap_of("python tools/x.py  # caption 600") is None,
          run_benches.cap_of("python tools/x.py  # caption 600"))

    check("a cap that is not a number is not a cap",
          run_benches.cap_of("python tools/x.py  # cap soon") is None,
          run_benches.cap_of("python tools/x.py  # cap soon"))

    check("a cap at the ceiling is allowed",
          run_benches.cap_of("python tools/x.py  # cap %d"
                             % run_benches.MAX_CAP)
          == run_benches.MAX_CAP, run_benches.MAX_CAP)

    # a typo must stop the suite rather than hold it: 60000 s is most of a
    # day, and no bench is that long
    refused = False
    try:
        run_benches.cap_of("python tools/x.py  # cap %d"
                           % (run_benches.MAX_CAP + 1))
    except SystemExit:
        refused = True
    check("a cap past the ceiling is refused", refused, run_benches.MAX_CAP)

    zero = False
    try:
        run_benches.cap_of("python tools/x.py  # cap 0")
    except SystemExit:
        zero = True
    check("a zero cap is refused, not read as the default", zero)

    # every step's cap is read before the first bench: a typo in a step
    # `--only` would skip must still stop the run
    steps = [("tb_a", "iverilog -o /tmp/tb_a tb/tb_a.sv rtl/a.sv",
              "vvp /tmp/tb_a"),
             ("tb_b", "iverilog -o /tmp/tb_b tb/tb_b.sv rtl/b.sv  # cap 9999",
              "vvp /tmp/tb_b")]
    late = False
    try:
        run_benches.check_caps(steps)
    except SystemExit:
        late = True
    check("a bad cap on a later step is refused up front", late)
    run_benches.check_caps([steps[0]])
    check("a clean step list passes the up-front read", True)

    # the record is the measurement every cap comes from, one line per step
    # and no step left out: a step with no time is a cap nothing holds to
    readme = os.path.join(HERE, "..", "README.md")
    steps = run_benches.steps(readme)
    times = run_benches.measured()
    keys = [run_benches.key_of(run or cc) for _, cc, run in steps]
    check("the times record names every step once",
          sorted(times) == sorted(keys), (len(times), len(keys)))
    check("every key is a command, and no two steps share one",
          len(set(keys)) == len(keys), len(keys) - len(set(keys)))

    # a cap is twice the recorded run, rounded up to the next minute, and
    # only where that exceeds the default: a round number is a preference,
    # this is a measurement
    wrong = []
    for (name, cc, _), key in zip(steps, keys):
        want = 60 * int((run_benches.HEADROOM * times[key] + 59) // 60)
        want = want if want > run_benches.DEFAULT_SECONDS else None
        if run_benches.cap_of(cc) != want:
            wrong.append((name, times[key], run_benches.cap_of(cc), want))
    check("every cap is twice the recorded run, to the minute",
          not wrong, wrong)

    # and the ceiling is still a ceiling: above every cap, and the default
    # times four, so raising the default raises it too
    biggest = max([run_benches.cap_of(cc) or 0 for _, cc, _ in steps] or [0])
    check("the ceiling leaves room above the longest cap",
          run_benches.MAX_CAP > biggest,
          (run_benches.MAX_CAP, biggest))
    check("the ceiling is four times the default",
          run_benches.MAX_CAP == 4 * run_benches.DEFAULT_SECONDS,
          (run_benches.MAX_CAP, run_benches.DEFAULT_SECONDS))

    # the default is one number, not two: the parser has to use the constant
    check("the parser's default is DEFAULT_SECONDS",
          run_benches.parser().parse_args([]).max_seconds
          == run_benches.DEFAULT_SECONDS,
          run_benches.parser().parse_args([]).max_seconds)

    # a verdict may carry a count, which the guard steps print
    check("a counted verdict is read",
          run_benches.verdicts("test_x: PASS (12 cases)\n")
          == [("test_x", "PASS")],
          run_benches.verdicts("test_x: PASS (12 cases)\n"))

    # the banner's verdict may carry text after it: a failed bench prints
    # `TB FLASH SAVE FAIL (1 errors)`, and read as no verdict at all it
    # left a passing banner next to it to decide the step
    check("a failed banner with a count is a verdict",
          run_benches.verdicts("TB FLASH SAVE FAIL (1 errors)\n")
          == [("FLASH", "FAIL")],
          run_benches.verdicts("TB FLASH SAVE FAIL (1 errors)\n"))

    # the list is in log order, so its last item is the step's last word
    ordered = run_benches.verdicts(
        "TB ONE PASS\ntb_two: PASS\nTB THREE FAIL (2 errors)\n")
    check("verdicts are in the order the step printed them",
          [n for n, _ in ordered] == ["ONE", "tb_two", "THREE"], ordered)

    check("a step whose last verdict is PASS is accepted",
          run_benches.accepted([("x", "PASS")]), "")
    check("a PASS followed by a FAIL is not accepted",
          not run_benches.accepted([("x", "PASS"), ("y", "FAIL")]), "")
    check("a step with no verdict is not accepted",
          not run_benches.accepted([]), "")
    check("a counted FAIL banner does not hide behind an earlier PASS",
          not run_benches.accepted(run_benches.verdicts(
              "TB X PASS\nTB Y FAIL (2 errors)\n")), "")

    # a bench prints its own banner, and the counted form above must not
    # replace the patterns that read it: it did, and 33 steps whose benches
    # passed were counted as failures
    check("a bench's own banner is a verdict",
          run_benches.verdicts("TB INPUT REPLAY PASS\n")
          == [("INPUT", "PASS")],
          run_benches.verdicts("TB INPUT REPLAY PASS\n"))
    check("a tb_ verdict is read once, not twice",
          run_benches.verdicts("tb_pak_worst: PASS\n")
          == [("tb_pak_worst", "PASS")],
          run_benches.verdicts("tb_pak_worst: PASS\n"))
    check("every shape in one log counts",
          len(run_benches.verdicts("TB SPU PASS\ntest_x: PASS (2 cases)\n"))
          == 2,
          run_benches.verdicts("TB SPU PASS\ntest_x: PASS (2 cases)\n"))

    # a key is the command that runs the step, so a step added above it
    # cannot take its number: the old `check_ascal_stage#2` could
    check("a key drops the cap comment",
          run_benches.key_of("python tools/check_x.py  # cap 660")
          == "python tools/check_x.py",
          run_benches.key_of("python tools/check_x.py  # cap 660"))
    check("a key keeps a flag that changes the step",
          run_benches.key_of("python tools/check_x.py --rows")
          != run_benches.key_of("python tools/check_x.py"), "")
    check("a key is one line of single spaces",
          run_benches.key_of("vvp   /tmp/tb_a ") == "vvp /tmp/tb_a",
          run_benches.key_of("vvp   /tmp/tb_a "))

    # the record is a measurement from another run on a shared machine, so
    # a step may wander: more than a quarter and more than a few seconds
    # says the record is stale, and less does not
    check("a step within a quarter of its record is quiet",
          run_benches.drift("tb_a", 33.5, 32.9) == "", "")
    check("a step far off its record is reported",
          "33.5 s recorded, 45.1 s now" in
          run_benches.drift("tb_a", 45.1, 33.5),
          run_benches.drift("tb_a", 45.1, 33.5))
    check("a tiny step that doubled is quiet",
          run_benches.drift("tb_b", 0.8, 0.4) == "", "")
    check("a step with no recorded time is quiet",
          run_benches.drift("tb_c", 12.0, None) == "", "")

    # a partial refresh keeps every other number: the record cannot be
    # emptied by an --only run
    two = [("tb_a", "iverilog -o /tmp/tb_a tb/tb_a.sv", "vvp /tmp/tb_a"),
           ("tb_b", "iverilog -o /tmp/tb_b tb/tb_b.sv", "vvp /tmp/tb_b")]
    rows, missing, dropped = run_benches.merge(
        two, {"vvp /tmp/tb_a": 10.0, "vvp /tmp/tb_b": 20.0,
              "vvp /tmp/gone": 1.0}, {"vvp /tmp/tb_b": 22.5})
    check("a partial refresh keeps the steps it did not run",
          rows == [(10.0, "vvp /tmp/tb_a"), (22.5, "vvp /tmp/tb_b")], rows)
    check("and drops a step the snippet no longer has", dropped == 1,
          dropped)
    check("and names a step it has no time for",
          run_benches.merge(two, {"vvp /tmp/tb_a": 10.0}, {})[1] == ["tb_b"],
          run_benches.merge(two, {"vvp /tmp/tb_a": 10.0}, {})[1])

    check("--only may be given more than once",
          run_benches.parser().parse_args(
              ["--only", "tb_a", "--only", "tb_b"]).only
          == ["tb_a", "tb_b"],
          run_benches.parser().parse_args(
              ["--only", "tb_a", "--only", "tb_b"]).only)
    check("no --only means the whole suite",
          run_benches.parser().parse_args([]).only == [],
          run_benches.parser().parse_args([]).only)

    # the measuring run can write the record it just produced, so refreshing
    # it is a command: the text has to read back as the same numbers
    text = run_benches.record([(12.3, "vvp /tmp/tb_a"),
                               (0.5, "vvp /tmp/tb_b")])
    check("a record names its numbers in order",
          text.splitlines()[-2].startswith("   12.3") and
          text.splitlines()[-1].startswith("    0.5"), text)
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                         encoding="utf-8")
    handle.write(text)
    handle.close()
    back = run_benches.measured(handle.name)
    os.remove(handle.name)
    check("and reads back as the same seconds",
          back == {"vvp /tmp/tb_a": 12.3, "vvp /tmp/tb_b": 0.5}, back)
    # the record says the day it was written: "off the record" is a
    # different remark about this morning and about last week
    stamp = run_benches.record([(1.0, "vvp /tmp/tb_a")], day="2026-12-07")
    check("a record carries the day it was written",
          "# recorded 2026-12-07" in stamp, stamp)
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                         encoding="utf-8")
    handle.write(stamp)
    handle.close()
    check("and the day is read back",
          run_benches.dated(handle.name) == "2026-12-07",
          run_benches.dated(handle.name))
    os.remove(handle.name)
    check("how old it is, in days",
          run_benches.aged("2026-12-04", datetime.date(2026, 12, 7))
          == ", recorded 2026-12-04, 3 day(s) ago",
          run_benches.aged("2026-12-04", datetime.date(2026, 12, 7)))
    check("an undated record says nothing about its age",
          run_benches.aged(None) == "", run_benches.aged(None))
    check("the shipped record is dated", run_benches.dated() is not None,
          run_benches.dated())

    check("the writer is a flag, not the default",
          not run_benches.parser().parse_args([]).write_times,
          run_benches.parser().parse_args([]).write_times)
    check("and it is asked for by name",
          run_benches.parser().parse_args(["--write-times"]).write_times,
          run_benches.parser().parse_args(["--write-times"]).write_times)

    # the snippet is the record: the OSD step keeps the number it needs
    osd = [(name, cc) for name, cc, _ in steps
           if name == "check_osd_align"]
    check("the snippet has one OSD step", len(osd) == 1, osd)
    check("and it carries its own, measured cap",
          len(osd) == 1 and run_benches.cap_of(osd[0][1])
          == 60 * int((run_benches.HEADROOM
                       * run_benches.measured()[run_benches.key_of(
                           osd[0][1])] + 59) // 60), osd)

    # a substring may name several steps, and a partial refresh writes
    # every row it ran: the run says which ones before it starts
    three = [("tb_sc", "cc", "run"), ("tb_sclk", "cc", "run"),
             ("tb_spu", "cc", "run")]
    check("a substring names every step it matches",
          run_benches.matched(three, ["tb_sc"]) == ["tb_sc", "tb_sclk"],
          run_benches.matched(three, ["tb_sc"]))
    check("two substrings name the steps either matches",
          run_benches.matched(three, ["tb_sc", "spu"])
          == ["tb_sc", "tb_sclk", "tb_spu"],
          run_benches.matched(three, ["tb_sc", "spu"]))
    check("a run with no --only matches none of them",
          run_benches.matched(three, []) == [],
          run_benches.matched(three, []))

    # a step killed by its clock did not fail: it did not get to finish.
    # Calling that FAIL sends a reader after a wrong assertion that is not
    # there, which is what a slow host produced
    check("a finished step is ok",
          run_benches.status_of(True, False, [("x", "PASS")]) == "ok  ", "")
    check("a step that ran out of time is SLOW",
          run_benches.status_of(False, True, []) == "SLOW",
          run_benches.status_of(False, True, []))
    check("a step that failed a check is FAIL, timed out or not",
          run_benches.status_of(False, True, [("x", "FAIL")]) == "FAIL"
          and run_benches.status_of(False, False, [("x", "FAIL")]) == "FAIL",
          "")
    check("a step killed for memory is FAIL, not SLOW",
          run_benches.status_of(False, False, []) == "FAIL", "")

    # the guard says which of the two kinds of kill it was, so the suite
    # does not have to read the reason out of a sentence
    folder = tempfile.mkdtemp(prefix="ndstime")
    slow = '"%s" -c "import time; time.sleep(5)"' % sys.executable
    killed = bench_guard.run(slow, os.path.join(folder, "guard.log"),
                             max_seconds=1)
    check("the guard marks a kill by the clock", killed.timed_out,
          killed.why)
    check("and says how long it was allowed", "killed after 1 s" in
          killed.why, killed.why)
    shutil.rmtree(folder, ignore_errors=True)

    return cases.finish("test_run_benches")


if __name__ == "__main__":
    sys.exit(main())
