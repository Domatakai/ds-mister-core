#!/usr/bin/env python3
"""The suite's per-step time cap has to be read from the right place.

A cap that fits one long bench is five times what a hung bench needs, so it
belongs to a step rather than to the run. These cases pin the parse: a cap
on the line, no cap, a word that only looks like one, and the real snippet
still giving the OSD bench its own number.

  python fpga/tools/test_run_benches.py

One line per case; exits 1 if any of them fails. Nothing is run.
"""

import contextlib
import datetime
import io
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

# the smallest README `snippet()` can read, for the tree cases below
PAGE = "### Simulation\n\n```bash\n%s\n```\n"

# two tree digests, so a keep() call fits on its line
MARK = "abc123456789"
OTHER = "def567890123"
# the rows a keep() call writes are dated today, since a sample older
# than a week is dropped as stale wherever the test runs
DAY = datetime.date.today().isoformat()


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


def restamp_cases():
    """`--restamp` moves the stamp, not the number or the day."""
    folder = tempfile.mkdtemp(prefix="ndsrestamp")
    path = os.path.join(folder, "last.txt")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("   13.0  2026-12-07  abc123456789  vvp /tmp/tb_a\n"
                         "   19.0  2026-11-01  abc123456789  vvp /tmp/tb_b\n"
                         "   20.0  2026-12-07  39cd259       vvp /tmp/tb_c\n"
                         "   21.0  2026-12-07  111111111111  vvp /tmp/tb_d\n"
                         "   22.0  2026-12-07  -             vvp /tmp/tb_e\n")
        kept, gone, was = run_benches.restamp(
            path, stamp=OTHER, today=datetime.date(2026, 12, 9))
        check("a restamp moves only the tree", kept == 3,
              run_benches.samples(path))
        check("and keeps the number and the day",
              run_benches.samples(path)
              == [(13.0, "2026-12-07", OTHER, "vvp /tmp/tb_a"),
                  (21.0, "2026-12-07", OTHER, "vvp /tmp/tb_d"),
                  (22.0, "2026-12-07", OTHER, "vvp /tmp/tb_e")],
              run_benches.samples(path))
        check("and a row with no tree comes too",
              (22.0, "2026-12-07", OTHER, "vvp /tmp/tb_e")
              in run_benches.samples(path), run_benches.samples(path))
        check("and names the trees it moved them from",
              was == ["-", "111111111111", "abc123456789"], was)
        check("an old row is dropped with its reason",
              ("vvp /tmp/tb_b", "older than a week") in gone, gone)
        check("and a commit-stamped row too",
              ("vvp /tmp/tb_c", "stamped with a commit") in gone, gone)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main_cases():
    """The record is written by main(), not only by record() and merge().

    A name main() reused for a local value stopped the whole write once,
    and only a hooked run found it. This runs main() in a scratch tree
    with the guard replaced, so the write path is a case rather than the
    one line a full gate reached.
    """
    base = tempfile.mkdtemp(prefix="ndsmain")
    readme = os.path.join(base, "README.md")
    record = os.path.join(base, "bench_times.txt")
    with open(readme, "w", encoding="utf-8") as handle:
        handle.write(PAGE % "python tools/check_x.py")

    state = {"ok": True, "gone": [], "runs": 0, "secs": 12.3}

    class Done:
        """A step's result, with the verdict a real log would hold."""

        def __init__(self, ok, secs, log):
            self.ok, self.seconds, self.timed_out = ok, secs, False
            self.why = ""
            with open(log, "w", encoding="utf-8") as handle:
                handle.write("check_x: %s\n" % ("PASS" if ok else "FAIL"))

        def line(self):
            return "%d s" % self.seconds

    def guard(_cc, log, *_a, **_k):
        state["runs"] += 1
        return Done(state["ok"], state["secs"], log)

    # only the writes are stubbed: `rows()` reads the real record, and a
    # stub for it would also feed the `measured()` this case reads back
    saved = {name: getattr(run_benches, name)
             for name in ("latest", "keep", "tree", "TIMES")}
    old_run, old_argv, old_cwd = bench_guard.run, sys.argv, os.getcwd()
    try:
        run_benches.latest = lambda path=None: {}
        run_benches.keep = lambda *_a, **_k: (1, list(state["gone"]))
        run_benches.tree = lambda base=None: MARK
        run_benches.TIMES = record
        bench_guard.run = guard
        os.chdir(base)
        sys.argv = ["run_benches.py", "--write-times"]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = run_benches.main()
        check("a run's write-back returns success", code == 0,
              said.getvalue())
        check("and writes the seconds it measured",
              run_benches.measured(record)
              == {"python tools/check_x.py": 12.3},
              run_benches.measured(record))
        check("and dates the row with today",
              run_benches.rows(record)[0][1]
              == datetime.date.today().isoformat(),
              run_benches.rows(record))

        state["gone"] = [("python tools/check_y.py",
                          "stamped with a commit")]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            run_benches.main()
        check("a run that drops a sample names it under the count",
              "samples: 1 kept, 1 dropped (1 stamped with a commit)"
              in said.getvalue()
              and "check_y.py (stamped with a commit)" in said.getvalue(),
              said.getvalue())

        os.remove(record)
        state["ok"] = False
        stopped = ""
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run_benches.main()
        except SystemExit as why:
            stopped = str(why)
        check("a failed step stops the write instead of inventing a row",
              "has no time for" in stopped and not os.path.exists(record),
              stopped)

        # the record the cap writes read: the shipped OSD row, so the
        # number the cases expect is the one the record holds
        osd_key = "python tools/check_osd_align.py"
        shipped = run_benches.measured(
            os.path.join(HERE, "bench_times.txt"))[osd_key]
        with open(run_benches.TIMES, "w", encoding="utf-8") as handle:
            handle.write(run_benches.record(
                [(shipped, "2026-12-07", osd_key)]))

        # a cap write alone is a quiet run: no bench starts, and the
        # snippet the record disagrees with is the only thing written
        state["runs"] = 0
        state["ok"] = True
        with open(readme, "w", encoding="utf-8") as handle:
            handle.write(PAGE % "python tools/check_osd_align.py")
        sys.argv = ["run_benches.py", "--write-caps"]
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_benches.main()
        with open(readme, encoding="utf-8") as handle:
            written = handle.read()
        key = "python tools/check_osd_align.py"
        want = run_benches.cap_wanted(run_benches.measured()[key])
        check("a cap write alone runs no bench", state["runs"] == 0,
              state["runs"])
        check("and writes the cap the shipped record asks for",
              code == 0 and want is not None
              and "%s  # cap %d" % (key, want) in written, written)

        # and a cap write can ride a run: the step runs, its time is
        # written, and the cap that time asks for follows in the same pass
        state["runs"] = 0
        state["ok"] = True
        state["secs"] = 308.5
        with open(readme, "w", encoding="utf-8") as handle:
            handle.write(PAGE % "python tools/check_x.py")
        sys.argv = ["run_benches.py", "--only", "check_x", "--write-times",
                    "--write-caps"]
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_benches.main()
        with open(readme, encoding="utf-8") as handle:
            written = handle.read()
        check("a cap write rides the run it measured",
              code == 0 and state["runs"] == 1
              and "python tools/check_x.py  # cap 660" in written,
              (state["runs"], written))

        # `--restamp` writes no bench: it is a command of its own, and a
        # run may not claim its samples for a tree it did not measure
        state["runs"] = 0
        real_restamp = run_benches.restamp
        run_benches.restamp = lambda *a, **k: (0, [], [])
        try:
            sys.argv = ["run_benches.py", "--restamp"]
            with contextlib.redirect_stdout(io.StringIO()):
                code = run_benches.main()
        finally:
            run_benches.restamp = real_restamp
        check("--restamp alone runs no bench",
              code == 0 and state["runs"] == 0, state["runs"])
        refused = ""
        sys.argv = ["run_benches.py", "--restamp", "--only", "tb_x"]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run_benches.main()
        except SystemExit as why:
            refused = str(why)
        check("--restamp with a run is refused", "alone" in refused, refused)
    finally:
        bench_guard.run = old_run
        sys.argv = old_argv
        os.chdir(old_cwd)
        for name, value in saved.items():
            setattr(run_benches, name, value)
        shutil.rmtree(base, ignore_errors=True)


def main():
    quote_cases()
    dump_cases()
    restamp_cases()
    main_cases()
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
        want = run_benches.cap_wanted(times[key])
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
    check("the ceiling is twelve times the default",
          run_benches.MAX_CAP == 12 * run_benches.DEFAULT_SECONDS,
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
          run_benches.drift("tb_a", 33.5, 32.9, before=33.0) == "", "")
    check("a step far off its record is reported",
          "33.5 s recorded, 45.1 s now" in
          run_benches.drift("tb_a", 45.1, 33.5, before=44.0),
          run_benches.drift("tb_a", 45.1, 33.5, before=44.0))
    check("a tiny step that doubled is quiet",
          run_benches.drift("tb_b", 0.8, 0.4, before=0.9) == "", "")
    check("a step with no recorded time is quiet",
          run_benches.drift("tb_c", 12.0, None, before=11.0) == "", "")
    # `-` is a row written when the run could not say which tree it
    # measured: it can neither match nor contradict the next run
    check("a row with no tree can confirm a move",
          run_benches.confirm((33.5, "2026-12-07", "-"),
                              datetime.date(2026, 12, 9), OTHER) == "",
          run_benches.confirm((33.5, "2026-12-07", "-"),
                              datetime.date(2026, 12, 9), OTHER))
    # one run outside the band is contention: this host measured one bench
    # at 13.4 s and 19.2 s ten minutes apart with nothing changed
    check("one noisy run is not a move",
          run_benches.drift("tb_a", 45.1, 33.5, before=33.2) == "", "")
    check("a second run outside the band is",
          "after 44.0 s" in run_benches.drift("tb_a", 45.1, 33.5,
                                              before=44.0),
          run_benches.drift("tb_a", 45.1, 33.5, before=44.0))
    check("the first run of a step is never a move",
          run_benches.drift("tb_a", 45.1, 33.5) == "", "")
    check("a drifted step names the day its record was measured",
          "recorded on 2026-12-04" in
          run_benches.drift("tb_a", 45.1, 33.5, "2026-12-04", 44.0),
          run_benches.drift("tb_a", 45.1, 33.5, "2026-12-04", 44.0))
    # the second sample lives beside the bench logs, and a partial run adds
    # to it rather than replacing the steps it did not run
    spot = os.path.join(tempfile.mkdtemp(prefix="drift"), "last.txt")
    run_benches.keep({"vvp /tmp/tb_a": 45.1}, DAY, MARK, spot)
    check("the last run's seconds are kept with day and tree",
          run_benches.latest(spot)
          == {"vvp /tmp/tb_a": (45.1, DAY, MARK)},
          run_benches.latest(spot))
    run_benches.keep({"vvp /tmp/tb_b": 2.0}, DAY, MARK, spot)
    check("a partial run adds to them",
          run_benches.latest(spot)
          == {"vvp /tmp/tb_a": (45.1, DAY, MARK),
              "vvp /tmp/tb_b": (2.0, DAY, MARK)},
          run_benches.latest(spot))
    run_benches.keep({"vvp /tmp/tb_a": 13.4}, DAY, OTHER, spot)
    check("and a step measured again replaces its own",
          run_benches.latest(spot)["vvp /tmp/tb_a"]
          == (13.4, DAY, OTHER), run_benches.latest(spot))
    check("a file that is not there is not an error",
          run_benches.latest(spot + ".gone") == {}, "")
    # rows written before the stamp was a digest carry a commit instead,
    # and a commit never equals a tree: one partial run drops them rather
    # than leaving the file in two formats at once
    mixed = os.path.join(tempfile.mkdtemp(prefix="drift"), "mixed.txt")
    with open(mixed, "w", encoding="utf-8") as handle:
        handle.write("   45.1  %s  80858c5  vvp /tmp/tb_a\n" % DAY)
        handle.write("   12.0  %s  -  vvp /tmp/tb_b\n" % DAY)
    kept, gone = run_benches.keep({"vvp /tmp/tb_c": 3.0}, DAY,
                                  MARK, mixed)
    check("a row stamped with a commit is dropped, not carried",
          "vvp /tmp/tb_a" not in run_benches.latest(mixed),
          sorted(run_benches.latest(mixed)))
    check("a row with no tree on it survives the clean-up",
          run_benches.latest(mixed).get("vvp /tmp/tb_b")
          == (12.0, DAY, "-"), run_benches.latest(mixed))
    check("and the run that did it is written",
          run_benches.latest(mixed).get("vvp /tmp/tb_c")
          == (3.0, DAY, MARK),
          run_benches.latest(mixed))
    check("the drop is named with its reason",
          gone == [("vvp /tmp/tb_a", "stamped with a commit")], gone)
    check("and the rows kept are counted", kept == 2, kept)
    check("a digest is a stamp", run_benches.stamped(MARK), "")
    check("a commit is not one this version compares",
          not run_benches.stamped("80858c5"), "")
    check("a tree that could not name itself is still a stamp",
          run_benches.stamped("-"), "")
    again = os.path.join(tempfile.mkdtemp(prefix="drift"), "again.txt")
    with open(again, "w", encoding="utf-8") as handle:
        handle.write("   45.1  %s  80858c5  vvp /tmp/tb_a\n" % DAY)
    _kept, gone = run_benches.keep({"vvp /tmp/tb_a": 3.0}, DAY,
                                   MARK, again)
    check("a step measured again is not a drop", gone == [], gone)
    # a first migration can drop all seventy-four rows at once, so the
    # list of names stops at twelve and the count carries the rest
    many = [("vvp /tmp/tb_%02d" % n, "older than a week") for n in range(15)]
    lines = run_benches.dropped(2, many)
    check("the cap names twelve rows",
          len([line for line in lines if "tb_" in line]) == 12, len(lines))
    check("and counts the rest", lines[-1].strip() == "and 3 more", lines[-1])
    check("the count names its reasons",
          lines[0] == "samples: 2 kept, 15 dropped (15 older than a week)",
          lines[0])
    check("a run that kept everything says nothing",
          run_benches.dropped(74, []) == [], run_benches.dropped(74, []))
    foreign = os.path.join(tempfile.mkdtemp(prefix="drift"), "foreign.txt")
    with open(foreign, "w", encoding="utf-8") as handle:
        handle.write("   45.1  %s  80858c5  vvp /tmp/tb_a\n" % DAY)
        handle.write("   45.1  2026-12-07  80858c5aa000  vvp /tmp/tb_b\n")
    check("the reader keeps only the row it can compare",
          run_benches.latest(foreign)
          == {"vvp /tmp/tb_b": (45.1, "2026-12-07", "80858c5aa000")},
          run_benches.latest(foreign))
    # a sample carries its day, and one older than a week is not the run
    # before: it was a different machine, and confirms nothing
    now = datetime.date(2026, 12, 8)
    check("a sample is fresh within the week",
          run_benches.fresh("2026-12-06", now)
          and not run_benches.fresh("2026-11-01", now),
          run_benches.fresh("2026-11-01", now))
    check("an undated sample is not fresh",
          not run_benches.fresh("") and not run_benches.fresh("yesterday"),
          "")
    old = os.path.join(tempfile.mkdtemp(prefix="drift"), "stale.txt")
    with open(old, "w", encoding="utf-8") as handle:
        handle.write("   45.1  2026-01-01  %s  vvp /tmp/tb_a\n" % MARK)
    kept, gone = run_benches.keep({"vvp /tmp/tb_b": 3.0}, DAY,
                                  MARK, old)
    check("an old row is dropped rather than carried",
          run_benches.latest(old)
          == {"vvp /tmp/tb_b": (3.0, DAY, MARK)},
          run_benches.latest(old))
    check("and its age is the reason given",
          gone == [("vvp /tmp/tb_a", "older than a week")], gone)
    legacy = os.path.join(tempfile.mkdtemp(prefix="drift"), "old.txt")
    with open(legacy, "w", encoding="utf-8") as handle:
        handle.write("   13.0  vvp /tmp/tb_spu\n")
        handle.write("   13.0  2026-12-07  vvp  /tmp/tb_x\n")
    check("a line with no day and commit is dropped, not misread",
          run_benches.latest(legacy) == {}, run_benches.latest(legacy))

    # a sample only speaks for its own commit: a slow number from before a
    # change would confirm a move the change itself made, and the closing
    # line names which of the three reasons applies
    check("a sample from this commit and this week confirms",
          run_benches.confirm((45.0, "2026-12-07", MARK), now,
                              MARK) == "", "")
    check("one from another tree does not",
          "another tree" in run_benches.confirm(
              (45.0, "2026-12-07", MARK), now, OTHER),
          run_benches.confirm((45.0, "2026-12-07", MARK), now,
                              OTHER))
    check("one older than a week does not",
          "older than a week" in run_benches.confirm(
              (45.0, "2026-11-01", MARK), now, MARK),
          run_benches.confirm((45.0, "2026-11-01", MARK), now,
                              MARK))
    check("a missing one is named as missing",
          run_benches.confirm(None, now, MARK) == "no earlier sample",
          run_benches.confirm(None, now, MARK))
    check("a sample with no tree on it still confirms",
          run_benches.confirm((45.0, "2026-12-07", "-"), now,
                              MARK) == "", "")

    # the stamp is the tree that ran, not the commit pointer: a gate that
    # measures a full pass usually runs before its own commit
    one = run_benches.tree()
    check("a tree is a short digest of the code that ran",
          len(one) == 12 and set(one) <= set("0123456789abcdef"), one)
    check("and the same tree gives the same digest",
          run_benches.tree() == one, run_benches.tree())
    base = tempfile.mkdtemp(prefix="tree")
    with open(os.path.join(base, "README.md"), "w",
              encoding="utf-8") as handle:
        handle.write(PAGE % "python tools/check_x.py")
    os.makedirs(os.path.join(base, "rtl"))
    source = os.path.join(base, "rtl", "a.sv")
    with open(source, "w", encoding="utf-8") as handle:
        handle.write("module a; endmodule\n")
    first = run_benches.tree(base)
    check("a tree with nothing touched keeps its digest",
          run_benches.tree(base) == first, first)
    with open(source, "w", encoding="utf-8") as handle:
        handle.write("module a; wire x; endmodule\n")
    second = run_benches.tree(base)
    check("a source change is another tree", second != first, second)
    with open(os.path.join(base, "README.md"), "w",
              encoding="utf-8") as handle:
        handle.write(PAGE % "python tools/check_y.py")
    check("a snippet change is another tree",
          run_benches.tree(base) != second, run_benches.tree(base))
    # under tools/ only a script a step can run counts: a case file and a
    # helper a reader calls by hand cannot move a time, so neither is the
    # tree however much it changes
    os.makedirs(os.path.join(base, "tools"))
    step = os.path.join(base, "tools", "check_x.py")
    with open(step, "w", encoding="utf-8") as handle:
        handle.write("print('one')\n")
    helper = os.path.join(base, "tools", "memreport.py")
    with open(helper, "w", encoding="utf-8") as handle:
        handle.write("print('helper')\n")
    third = run_benches.tree(base)
    with open(os.path.join(base, "tools", "test_check_x.py"), "w",
              encoding="utf-8") as handle:
        handle.write("print('a case')\n")
    check("a new case does not move the tree",
          run_benches.tree(base) == third, run_benches.tree(base))
    with open(step, "w", encoding="utf-8") as handle:
        handle.write("print('two')\n")
    check("a checker change is another tree",
          run_benches.tree(base) != third, run_benches.tree(base))
    fourth = run_benches.tree(base)
    with open(helper, "w", encoding="utf-8") as handle:
        handle.write("print('helper two')\n")
    check("a helper no step runs is not the tree",
          run_benches.tree(base) == fourth, run_benches.tree(base))
    with open(os.path.join(base, "tools", "bench_times.txt"), "w",
              encoding="utf-8") as handle:
        handle.write("   12.0  2026-12-07  abc123456789  vvp /tmp/tb_x\n")
    check("the record is not the tree: dating a row moves nothing",
          run_benches.tree(base) == fourth, run_benches.tree(base))

    # a helper is left out of the digest, so each one has to say why a
    # change to it cannot move a step's time: a name alone is a guess
    check("every helper says why it is not the tree",
          all(len(why.split()) >= 5
              for why in run_benches.HELPERS.values()),
          run_benches.HELPERS)
    check("every module says what it does for a step",
          all(len(why.split()) >= 5
              for why in run_benches.SUPPORT.values()),
          run_benches.SUPPORT)

    # a partial refresh keeps every other row, its day included: one-bench
    # runs used to re-date the whole record
    two = [("tb_a", "iverilog -o /tmp/tb_a tb/tb_a.sv", "vvp /tmp/tb_a"),
           ("tb_b", "iverilog -o /tmp/tb_b tb/tb_b.sv", "vvp /tmp/tb_b")]
    recorded = {"vvp /tmp/tb_a": (10.0, "2026-12-04"),
                "vvp /tmp/tb_b": (20.0, "2026-12-04"),
                "vvp /tmp/gone": (1.0, "2026-12-04")}
    table, missing, dropped = run_benches.merge(
        two, recorded, {"vvp /tmp/tb_b": 22.5}, "2026-12-07")
    check("a partial refresh keeps the rows it did not run",
          table == [(10.0, "2026-12-04", "vvp /tmp/tb_a"),
                    (22.5, "2026-12-07", "vvp /tmp/tb_b")], table)
    check("and dates only the row it measured",
          table[0][1] == "2026-12-04" and table[1][1] == "2026-12-07",
          table)
    check("and drops a step the snippet no longer has", dropped == 1,
          dropped)
    check("and names a step it has no time for",
          run_benches.merge(two, {"vvp /tmp/tb_a": (10.0, "2026-12-04")},
                            {}, "2026-12-07")[1] == ["tb_b"],
          run_benches.merge(two, {"vvp /tmp/tb_a": (10.0, "2026-12-04")},
                            {}, "2026-12-07")[1])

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
    text = run_benches.record([(12.3, "2026-12-07", "vvp /tmp/tb_a"),
                               (0.5, "2026-12-04", "vvp /tmp/tb_b")])
    check("a record names its numbers in order",
          text.splitlines()[-2].startswith("   12.3") and
          text.splitlines()[-1].startswith("    0.5"), text)
    handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                         encoding="utf-8")
    handle.write(text)
    handle.close()
    back = run_benches.measured(handle.name)
    check("and reads back as the same seconds",
          back == {"vvp /tmp/tb_a": 12.3, "vvp /tmp/tb_b": 0.5}, back)
    check("and as the same days",
          run_benches.rows(handle.name)
          == [(12.3, "2026-12-07", "vvp /tmp/tb_a"),
              (0.5, "2026-12-04", "vvp /tmp/tb_b")],
          run_benches.rows(handle.name))
    os.remove(handle.name)
    # each row carries its own day: "off the record" is a different
    # remark about this morning and about last week
    check("how old a row is, in days",
          run_benches.aged("2026-12-04", datetime.date(2026, 12, 7))
          == "2026-12-04 (3 day(s) ago)",
          run_benches.aged("2026-12-04", datetime.date(2026, 12, 7)))
    check("an undated row says nothing about its age",
          run_benches.aged(None) == "", run_benches.aged(None))
    check("a row dated in the future is still a date",
          run_benches.aged("2026-12-07", datetime.date(2026, 12, 4))
          == "2026-12-07 (-3 day(s) ago)",
          run_benches.aged("2026-12-07", datetime.date(2026, 12, 4)))
    shipped = run_benches.rows()
    check("every row in the shipped record carries a day",
          bool(shipped) and all(datetime.date.fromisoformat(day)
                                for _secs, day, _key in shipped),
          shipped[:2])

    check("the writer is a flag, not the default",
          not run_benches.parser().parse_args([]).write_times,
          run_benches.parser().parse_args([]).write_times)
    check("and it is asked for by name",
          run_benches.parser().parse_args(["--write-times"]).write_times,
          run_benches.parser().parse_args(["--write-times"]).write_times)
    check("the caps are their own flag, not part of writing times",
          run_benches.parser().parse_args(["--write-caps"]).write_caps
          and not run_benches.parser().parse_args([
              "--write-times"]).write_caps, "")

    # and they can be asked about without writing anything: the same
    # comparison the case above makes, as a question with an exit code
    check("the caps can be asked about without writing them",
          run_benches.parser().parse_args(["--check-caps"]).check_caps
          and not run_benches.parser().parse_args([]).check_caps, "")
    check("--restamp is a flag, and not the default",
          run_benches.parser().parse_args(["--restamp"]).restamp
          and not run_benches.parser().parse_args([]).restamp, "")
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        rc = run_benches.check_caps_now(steps)
    check("the real caps agree with the record", rc == 0, said.getvalue())

    # a cap is the record's number doubled, rounded up, so the tool can
    # write what the cases already require instead of it being typed twice
    check("a fast step needs no cap", run_benches.cap_wanted(10.0) is None,
          run_benches.cap_wanted(10.0))
    check("a slow step's cap is twice it, to the minute",
          run_benches.cap_wanted(151.5) == 360,
          run_benches.cap_wanted(151.5))
    check("a step just under the default needs no cap",
          run_benches.cap_wanted(150.0) is None,
          run_benches.cap_wanted(150.0))

    block = ("iverilog -o /tmp/tb_a tb/tb_a.sv \\\n"
             "  rtl/a.sv  # cap 360: 151 s\n"
             "vvp /tmp/tb_a\n"
             "python tools/check_x.py   # cap 660: rows\n")
    caps = {"iverilog -o /tmp/tb_a tb/tb_a.sv rtl/a.sv # cap 360: 151 s": 480,
            "python tools/check_x.py # cap 660: rows": None}
    new, changed, leftover = run_benches.caps_written(block, caps)
    check("a rewritten cap keeps its note", "# cap 480: 151 s" in new, new)
    check("and only the number moved",
          new.count("480") == 1 and "# cap 360" not in new, new)
    check("a cap the record no longer asks for is reported",
          bool(leftover) and leftover[0][1] == 660, leftover)
    check("and its line is left alone", "# cap 660: rows" in new, new)
    added = run_benches.caps_written(
        "iverilog -o /tmp/tb_b tb/b.sv \\\n  rtl/b.sv\n",
        {"iverilog -o /tmp/tb_b tb/b.sv rtl/b.sv": 45})[0]
    check("a step with no cap gets one on the line that finishes it",
          "rtl/b.sv  # cap 45" in added, added)
    check("a snippet whose caps are right is returned unchanged",
          run_benches.caps_written(block, {})[0] == block, "")

    # the real snippet already says what the record asks: this is the case
    # that would fail the day a refresh changes a cap
    real = run_benches.snippet(
        open(os.path.join(HERE, "..", "README.md"), encoding="utf-8",
             newline="").read().replace("\r\n", "\n"))
    caps_now = {" ".join(cc.split()): run_benches.cap_wanted(times[key])
                for (_, cc, _), key in zip(steps, keys)}
    quiet, moved, stale = run_benches.caps_written(real, caps_now)
    check("the snippet's caps are what the record asks for", not moved,
          moved)
    check("and no cap is left that it does not", not stale, stale)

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
