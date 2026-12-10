#!/usr/bin/env python3
"""Self-test for preflight's own report.

The gate's value on a failure is the two lines it prints under the step, so
those lines have their own cases: a cause in the tail is kept, a cause
further back is found, and nothing is invented when the output carries none.

  python fpga/tools/test_check_preflight.py

One line per case; exits 1 if any of them fails. Nothing is run: every case
calls `detail()` or `report()` on a list of lines.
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
import preflight
import readme_quotes
import run_benches
import selftest

cases = selftest.Cases()
check = cases.check


def printed(fn, *args):
    """The lines a function prints."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*args)
    return buf.getvalue().splitlines()


def loop_case():
    """main() times each step, names the slowest, and logs a failed pass."""
    names = ("plan", "run", "compared", "unread", "remember_pass",
             "passages", "window_days", "sample_windows", "notes",
             "repair", "step_times", "remember_steps", "prune",
             "backups", "undo_prune", "prune_copy", "prune_day",
             "prune_age", "dead_notes", "lost_notes", "rows_only_in")
    saved = {name: getattr(preflight, name) for name in names}
    preflight.plan = lambda which="full", refresh=False: [
        ("a.py", ["tools/a.py"]), ("b.py", ["tools/b.py"])]
    preflight.compared = lambda which: set()
    preflight.unread = lambda which: []
    full_row = (1600.0, "2026-12-09", "ok", "full", "run_benches.py")
    preflight.passages = lambda path=preflight.GATE_LOG: [full_row]
    preflight.notes = lambda path=preflight.GATE_LOG: [
        "# rows dated 2026-12-07 were seeded by hand"]
    argv = sys.argv
    logged = []
    try:
        # the log is stubbed before the first run: a case must not write
        # the machine's own pass log
        def save_stub(secs, **k):
            """What the log would hold after this pass: the row above."""
            logged.append((k.get("outcome"), k.get("mode"),
                           k.get("slow"), k.get("moved")))
            return ([full_row,
                     (secs, "2026-12-09", k.get("outcome"), k.get("mode"),
                      k.get("slow"))], 0)

        preflight.remember_pass = save_stub
        preflight.step_times = lambda path=preflight.STEP_LOG: {
            "fast": {"a.py": 10.0, "b.py": 0.0}}
        preflight.remember_steps = (
            lambda which, timed, path=preflight.STEP_LOG: None)
        preflight.backups = lambda path=preflight.GATE_LOG: []
        preflight.run = lambda args: (True, ["%s: PASS" % args[0][-4:-3]])
        sys.argv = ["preflight.py", "--fast"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        out = buf.getvalue()
        lines = out.splitlines()
        check("main times every step it runs",
              [line for line in lines if line.startswith("     time: ")]
              == ["     time: 0 s", "     time: 0 s"], lines)
        check("and names the slowest at the close",
              re.search(r"slowest: [ab]\.py 0 s", out) is not None,
              lines[-4:])
        check("a loop with no failure passes", code == 0, code)
        check("and logs the step that took most of it",
              logged[-1][2] in ("a.py", "b.py"), logged[-1])
        check("and logs the step that moved", logged[-1][3] == "a.py",
              logged[-1])
        check("and names the usual slow step",
              "took most of 1 of them" in out, lines[-4:])
        check("and names the step that moved most",
              "moved: a.py -10 s since the last fast pass" in out,
              lines[-6:])

        preflight.step_times = lambda path=preflight.STEP_LOG: {}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a mode with no earlier pass says so",
              "moved: no earlier fast pass to compare" in said,
              said[-200:])

        preflight.step_times = lambda path=preflight.STEP_LOG: {
            "fast": {"a.py": 1.0, "b.py": 0.0}}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a tiny move is left out as noise",
              "no step moved by 5 s" in said, said[-200:])

        preflight.backups = lambda path=preflight.GATE_LOG: [
            "a.bak", "b.bak", "c.bak", "d.bak"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("the close reports backups past the prune's keep",
              "4 backup(s) beside the log; --prune-backups keeps the"
              " newest 3" in said, said[-300:])

        gone_copy = os.path.join(os.path.dirname(preflight.GATE_LOG),
                                 "gone.bak")
        preflight.prune_copy = lambda path=preflight.GATE_LOG: gone_copy
        preflight.prune_day = lambda path=preflight.GATE_LOG: "2026-12-09"
        preflight.dead_notes = lambda path=preflight.GATE_LOG: [
            ("gone.bak", "2026-12-09", "a"),
            ("older.bak", "2026-12-01", "b")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("the close says when the last prune ran",
              "the last prune ran on 2026-12-09; gone.bak is not here"
              in said, said[-300:])
        check("and names every older note whose copy is gone",
              "the note of 2026-12-01 names older.bak, which is not here"
              in said, said[-300:])
        check("and does not name the newest note twice",
              said.count("gone.bak") == 1, said[-300:])
        check("and names --forget-prune as the way to drop a dead note",
              "--forget-prune drops a note whose copy is not here"
              in said, said[-300:])

        preflight.prune_copy = lambda path=preflight.GATE_LOG: (
            preflight.__file__)
        preflight.dead_notes = lambda path=preflight.GATE_LOG: []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("the close says a prune's copy is here",
              "the last prune ran on 2026-12-09; preflight.py is here"
              in said, said[-300:])
        check("and names no dead note then",
              "which is not here" not in said, said[-300:])

        preflight.prune_day = lambda path=preflight.GATE_LOG: None
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("a prune note with no day still names its copy",
              "the last prune has no day in the log; preflight.py is here"
              in said, said[-300:])

        preflight.rows_only_in = (
            lambda one, path=preflight.GATE_LOG:
            1 if one == "c.bak" else 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("the close names a backup holding rows the log lacks",
              "c.bak holds 1 pass row(s) the log does not" in said,
              said[-300:])
        check("and a backup whose rows are all in the log is not named",
              "a.bak holds" not in said, said[-300:])

        preflight.run = lambda args: (False, ["FAIL x"])
        sys.argv = ["preflight.py"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a failed full pass is logged as failed",
              logged[-1][:2] == ("fail", "full") and code == 1,
              (logged, code))
        check("and the close counts it", "2 full pass(es) logged, 1 failed"
              in said, said[-200:])

        preflight.run = lambda args: (True, ["a: PASS"])
        preflight.passages = lambda path=preflight.GATE_LOG: [
            (2700.0, "2026-12-09", "ok", "full", "a.py")]
        sys.argv = ["preflight.py", "--fast"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a pass outside the range fails the fast gate",
              code == 1 and "the gate's range" in said, said[-200:])

        preflight.run = lambda args: (True, ["a: PASS"])
        preflight.remember_pass = lambda secs, **k: ([], 0)
        preflight.passages = lambda path=preflight.GATE_LOG: []
        sys.argv = ["preflight.py", "--fast"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("an empty log fails the fast gate too",
              code == 1 and "run the full gate once" in said,
              said[-200:])
        check("and says the range is unproven, not stale",
              "unproven" in said
              and "no full pass on this machine" in said, said[-300:])
        preflight.passages = lambda path=preflight.GATE_LOG: [full_row]
        preflight.remember_pass = save_stub

        preflight.window_days = lambda text: 30
        sys.argv = ["preflight.py", "--fast"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a window the code does not use fails the gate",
              code == 1 and "README.md's pass window" in said,
              said[-300:])

        preflight.window_days = lambda text: 90
        preflight.sample_windows = lambda text: [7, 3]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a sample window the code does not keep fails the gate",
              code == 1 and "README.md's sample window" in said,
              said[-300:])

        preflight.sample_windows = lambda text: [7, 7]
        preflight.notes = lambda path=preflight.GATE_LOG: []
        preflight.passages = lambda path=preflight.GATE_LOG: [
            (1560.0, "2026-12-07", "ok", "full", "-")]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("a seeded row its header no longer names fails the gate",
              code == 1 and "the seeded rows' note" in said,
              said[-300:])

        preflight.repair = lambda path=preflight.GATE_LOG: (
            [(1600.0, "2026-12-09", "ok", "full", "a.py")], 1,
            "x.bak")
        sys.argv = ["preflight.py", "--repair-log"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("--repair-log rewrites the log and runs no step",
              code == 0 and "1 line(s) kept as a comment" in said
              and "     time: " not in said, said)

        preflight.prune = lambda path=preflight.GATE_LOG: (["a.bak"],
                                                          "d.bak")
        preflight.backups = lambda path=preflight.GATE_LOG: ["b.bak",
                                                             "c.bak"]
        sys.argv = ["preflight.py", "--prune-backups"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("--prune-backups removes copies and runs no step",
              code == 0 and "1 backup(s) removed, 2 kept" in said
              and "     time: " not in said, said)
        check("--prune-backups names each copy it removed",
              "passes: removed a.bak" in said, said)
        check("--prune-backups names the copy it kept first",
              "the log before this is kept as d.bak" in said, said)

        preflight.prune = lambda path=preflight.GATE_LOG: ([], None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("a prune that removes nothing names nothing",
              "passes: removed" not in said and "kept as" not in said
              and "0 backup(s) removed, 2 kept" in said, said)

        preflight.undo_prune = lambda path=preflight.GATE_LOG: (
            "kept.bak", "now.bak", 2)
        sys.argv = ["preflight.py", "--undo-prune"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("--undo-prune restores and names both copies",
              code == 0 and "restored the log from kept.bak" in said
              and "the log before this is kept as now.bak" in said
              and "     time: " not in said, said)
        preflight.lost_notes = lambda saved, path=preflight.GATE_LOG: [
            ("old.bak", "2026-12-01")]
        preflight.prune_age = lambda path=preflight.GATE_LOG: (
            3, "2026-12-06")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("the undo says how old the copy it restored is",
              "kept.bak was written 3 days ago (2026-12-06)" in said,
              said[-300:])
        preflight.prune_age = lambda path=preflight.GATE_LOG: (
            1, "2026-12-08")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("and says one day, not days",
              "kept.bak was written 1 day ago (2026-12-08)" in said,
              said[-300:])
        check("the undo names a dropped note the copy brings back",
              "the note of 2026-12-01 for old.bak comes back" in said,
              said[-300:])
        check("and says --forget-prune drops it again",
              "--forget-prune drops it again" in said, said[-300:])
        preflight.lost_notes = lambda saved, path=preflight.GATE_LOG: []
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("an undo that brings back no note says nothing of one",
              "comes back" not in said
              and "--forget-prune drops it again" not in said,
              said[-300:])
        preflight.prune_age = lambda path=preflight.GATE_LOG: (
            0, "2026-12-09")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.main()
        said = buf.getvalue()
        check("and a copy from today says today",
              "kept.bak was written today (2026-12-09)" in said,
              said[-300:])
        check("and counts rows only that copy held",
              "2 pass row(s) only in kept.bak come back with it" in said,
              said)

        preflight.undo_prune = lambda path=preflight.GATE_LOG: (
            None, None, 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("an undo with no prune to undo fails and says so",
              code == 1 and "nothing to undo: the log names no prune"
              in said, said)

        preflight.undo_prune = lambda path=preflight.GATE_LOG: (
            None, "gone.bak", 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = preflight.main()
        said = buf.getvalue()
        check("an undo whose copy is missing names the copy",
              code == 1 and "the copy gone.bak is not here" in said,
              said)
    finally:
        sys.argv = argv
        for name, fn in saved.items():
            setattr(preflight, name, fn)


def main():
    # no case may write the machine's own pass log or step log: a stubbed
    # run that forgets to stub the writer would add a row here
    before = preflight.passages()
    before_steps = preflight.step_times()
    # the verdict is the last line and names a failure by itself, so the
    # lines above it are the only ones that can carry a cause
    check("a cause in the tail is kept",
          preflight.detail(["ok", "FAIL one", "FAIL two", "step: FAIL"])
          == ["FAIL one", "FAIL two", "step: FAIL"],
          preflight.detail(["ok", "FAIL one", "FAIL two", "step: FAIL"]))

    # a bench step ends with its count, so the digest it measured and the
    # rows it dropped are never its verdict: they are shown above it
    suite = ["samples: 1 kept, 1 dropped (1 stamped with a commit)",
             "     vvp /tmp/tb_vt (stamped with a commit)",
             "tree: abc123456789", "",
             "74 step(s), 74 passed, 0 failed"]
    shown = printed(preflight.report, "run_benches.py", (True, suite), [])
    check("a step's tree line is shown above its verdict",
          any("tree: abc123456789" in line for line in shown), shown)
    check("and the rows it dropped are shown with it",
          any("tb_vt" in line for line in shown), shown)
    check("and its verdict is still the last line",
          shown[-1].startswith("ok  ") and "74 passed" in shown[-1], shown)
    quiet = printed(preflight.report, "check_docs.py",
                    (True, ["docs ok: 2 file(s)"]), [])
    check("a step with no such lines prints only its verdict",
          len(quiet) == 1, quiet)

    check("a cause further back is found",
          preflight.detail(["FAIL top", "ok", "ok", "ok", "step: FAIL"])
          == ["FAIL top", "step: FAIL"],
          preflight.detail(["FAIL top", "ok", "ok", "ok", "step: FAIL"]))

    # the suite prints `FAIL <bench>` with its causes indented under it;
    # a run that failed four benches has to name all four
    lines = ["ok   tb_a ...", "FAIL tb_b ...", "     FAIL a check",
             "ok   tb_c ...", "FAIL tb_d ...",
             "75 step(s), 2 passed, 2 failed"]
    got = preflight.detail(lines)
    check("every failed bench is named, not just the first",
          any("tb_b" in line for line in got)
          and any("tb_d" in line for line in got), got)
    check("a failed bench keeps its own cause",
          "     FAIL a check" in got, got)
    check("a passing bench is not repeated",
          not any("tb_c" in line for line in got), got)
    check("the suite's summary is kept", got[-1] == lines[-1], got)
    check("a single failure is not printed twice",
          preflight.detail(["FAIL tb_b ...", "1 step(s), 0 passed"])
          == ["FAIL tb_b ...", "1 step(s), 0 passed"],
          preflight.detail(["FAIL tb_b ...", "1 step(s), 0 passed"]))

    check("no cause at all falls back to the lines above the verdict",
          preflight.detail(["a", "b", "c", "d", "step: FAIL"])
          == ["d", "step: FAIL"],
          preflight.detail(["a", "b", "c", "d", "step: FAIL"]))

    # a step that fails without printing anything: `run()` returns no lines,
    # and the report must still say so rather than index into nothing
    check("a silent failure has no cause to show", preflight.detail([]) == [],
          preflight.detail([]))
    failed = []
    out = printed(preflight.report, "step", (False, []), failed)
    check("a silent failure still prints its line",
          len(out) == 1 and out[0].endswith("(no output)"), out)
    check("and is recorded", failed == ["step"], failed)

    failed = []
    out = printed(preflight.report, "step",
                  (False, ["ok", "FAIL one", "FAIL two", "step: FAIL"]),
                  failed)
    check("a failing step ends its line with the verdict",
          out[0].endswith("step: FAIL"), out)
    check("and prints the cause under it", out[1].strip() == "FAIL one", out)
    check("and is recorded", failed == ["step"], failed)

    failed = []
    out = printed(preflight.report, "step", (True, ["ok", "step: PASS"]),
                  failed)
    check("a passing step prints one line", len(out) == 1, out)
    check("and records nothing", not failed, failed)

    # a pass says how long it took: a silent forty minutes in a push
    # hook looks like a hung push
    check("a short pass is counted in seconds",
          preflight.clock(41) == "41 s", preflight.clock(41))
    check("a longer one in minutes and seconds",
          preflight.clock(64) == "1 min 04 s"
          and preflight.clock(2482.4) == "41 min 22 s",
          preflight.clock(2482.4))
    check("a step prints its own time under its verdict",
          preflight.step_time(3.1) == "     time: 3 s",
          preflight.step_time(3.1))
    check("the slowest step is named with its time",
          preflight.slowest([(12.0, "check_docs.py"),
                             (200.0, "run_benches.py")])
          == "run_benches.py 3 min 20 s",
          preflight.slowest([(12.0, "check_docs.py"),
                             (200.0, "run_benches.py")]))
    check("a pass with no steps names none",
          preflight.slowest([]) == "", preflight.slowest([]))
    check("the usual slow step is the one most full passes name",
          preflight.usual_step([
              (1600.0, "2026-12-09", "ok", "full", "run_benches.py"),
              (1600.0, "2026-12-09", "ok", "full", "run_benches.py"),
              (1600.0, "2026-12-09", "ok", "full", "check_osd_align.py"),
              (160.0, "2026-12-09", "ok", "fast", "check_osd_align.py")])
          == ("run_benches.py", 2), "")
    check("a fast row is not asked for its step",
          preflight.usual_step([(160.0, "2026-12-09", "ok", "fast",
                                 "a.py")]) is None, "")
    check("a row with no step names none",
          preflight.usual_step([(1600.0, "2026-12-09", "ok", "full",
                                 "-")]) is None, "")
    old = [(1600.0, "2026-12-01", "ok", "full", "check_osd_align.py")
           for _ in range(4)]
    new = [(1600.0, "2026-12-09", "ok", "full", "run_benches.py")
           for _ in range(2)]
    check("only the newest five passes are counted",
          preflight.usual_step(old + new) == ("check_osd_align.py", 3),
          preflight.usual_step(old + new))
    check("and asking for fewer moves the answer",
          preflight.usual_step(old + new, 2) == ("run_benches.py", 2), "")

    # each step's own time is kept, so the close can name the one whose
    # number changed most; only a step both passes ran has moved
    timed = [(2.0, "a.py"), (12.0, "b.py")]
    check("the step with the largest change is named",
          preflight.moved(timed, {"a.py": 20.0, "b.py": 10.0})
          == ("a.py", -18.0),
          preflight.moved(timed, {"a.py": 20.0, "b.py": 10.0}))
    check("a step only one pass ran has not moved",
          preflight.moved([(1.0, "c.py")], {"b.py": 1.0}) is None, "")
    check("a step under a second in both passes is not compared",
          preflight.moved([(0.4, "a.py")], {"a.py": 0.2}) is None, "")
    check("but one that grew past a second is",
          preflight.moved([(2.0, "a.py")], {"a.py": 0.2})
          == ("a.py", 1.8), "")
    check("a change is signed", preflight.change(-80.0) == "-1 min 20 s"
          and preflight.change(4.0) == "+4 s", "")
    check("a change under five seconds is noise",
          not preflight.worth_naming(4.9)
          and preflight.worth_naming(-5.0) and preflight.worth_naming(6.0),
          "")

    # the README states a range for a full pass, and the log beside the
    # bench samples is what holds it: a pass outside the range says so
    check("the README's range is read as two numbers",
          preflight.claimed("the whole suite -- 26 to 41 minutes on this"
                            " machine, and") == (26, 41),
          preflight.claimed("the whole suite -- 26 to 41 minutes on this"
                            " machine, and"))
    # the window the range is made of is stated in the same paragraph, and
    # the code's own number is the one the docs have to carry
    prose = "the whole suite -- 26 to 41 minutes on this machine, from"
    check("the window beside the range is read in days",
          preflight.window_days(prose + " the last 90 days,") == 90,
          preflight.window_days(prose + " the last 90 days,"))
    check("a claim with no window says so",
          preflight.window_days("26 to 41 minutes") is None, "")
    other = ("the rbf is told apart within the last 30 days, and the"
             " suite takes 26 to 41 minutes on this machine, from the"
             " last 90 days")
    check("a window earlier in the document is not the range's",
          preflight.window_days(other) == 90, preflight.window_days(other))

    # the sample file's window is prose too, and "a week" is the number
    # the code keeps: a document that means another window fails here
    anchor = "The sample file's window is read back: "
    check("the sample window is read as days",
          preflight.sample_windows(anchor + "A sample more than a week"
                                   " old is dropped") == [7], "")
    check("and a window in days is its own number",
          preflight.sample_windows(
              anchor + "a row more than 3 days old") == [3], "")
    check("both sample sentences are read",
          preflight.sample_windows(
              anchor + "more than a week old, and its sample is older"
              " than a week") == [7, 7], "")
    check("a window outside the sample paragraph is not read",
          preflight.sample_windows(
              anchor + "more than a week old\n\nthe sample is older"
              " than a week") == [7],
          preflight.sample_windows(
              anchor + "more than a week old\n\nthe sample is older"
              " than a week"))
    check("a document with no sample window says so",
          preflight.sample_windows("nothing here") == [], "")
    with open(os.path.join(preflight.ROOT, "README.md"), encoding="utf-8",
              errors="replace") as handle:
        prose = handle.read()
    check("the README's sample window is the code's",
          len(preflight.sample_windows(prose)) == 2
          and all(days == run_benches.SAMPLE_DAYS
                  for days in preflight.sample_windows(prose)),
          preflight.sample_windows(prose))

    # a row that came from an older log is only honest while the header
    # says which days it covers
    check("a seeded day is read from the log's header",
          preflight.seeded_days(
              ["# rows dated 2026-12-07 and 2026-12-08 were seeded"
               " by hand"]) == {"2026-12-07", "2026-12-08"},
          preflight.seeded_days(
              ["# rows dated 2026-12-07 and 2026-12-08 were seeded"
               " by hand"]))
    rows = [(1560.0, "2026-12-07", "ok", "full", "-"),
            (1600.0, "2026-12-09", "ok", "full", "run_benches.py")]
    check("a log with a note is not asked again",
          preflight.seeded_silent(
              rows, ["# rows dated 2026-12-07 were seeded by hand"]) == [],
          "")
    check("a note for another day does not answer for the row",
          preflight.seeded_silent(
              [(1560.0, "2026-11-30", "ok", "full", "-")],
              ["# rows dated 2026-12-01 were seeded by hand"])
          == [(1560.0, "2026-11-30", "ok", "full", "-")], "")
    check("a row after the note's newest day is the gate's own",
          preflight.seeded_silent(
              rows, ["# rows dated 2026-12-01 were seeded by hand"]) == [],
          preflight.seeded_silent(
              rows, ["# rows dated 2026-12-01 were seeded by hand"]))
    check("a row with no note at all is silent",
          preflight.seeded_silent(rows, []) == [rows[0]],
          preflight.seeded_silent(rows, []))
    check("a row with a step is never called seeded",
          preflight.seeded_silent([rows[1]], []) == [], "")
    passes = [(1553.0, "2026-12-08", "ok", "full", "check_osd_align.py"),
              (2482.4, "2026-12-09", "ok", "full", "run_benches.py")]
    check("a logged pass inside the range fits",
          preflight.span_fits(passes, (26, 41))
          == (True, "26 to 41 minutes"),
          preflight.span_fits(passes, (26, 41)))
    check("a pass outside it does not",
          preflight.span_fits([(2700.0, "2026-12-09", "ok", "full", "-")],
                              (26, 41))[0] is False,
          preflight.span_fits([(2700.0, "2026-12-09", "ok", "full", "-")],
                              (26, 41)))
    check("a failed pass is counted, so it can fail the claim",
          preflight.span_fits([(2600.0, "2026-12-09", "fail", "full",
                                "-")],
                              (26, 41)) == (False, "43 to 43 minutes"),
          preflight.span_fits([(2600.0, "2026-12-09", "fail", "full",
                                "-")],
                              (26, 41)))
    check("a fast row is not the suite, and holds nothing",
          preflight.span_fits([(167.0, "2026-12-09", "ok", "fast",
                                "run_benches.py")],
                              (26, 41))
          == (False, "no full pass logged"),
          preflight.span_fits([(167.0, "2026-12-09", "ok", "fast",
                                "run_benches.py")],
                              (26, 41)))
    check("an empty log fails the claim instead of passing it",
          preflight.span_fits([], (26, 41))
          == (False, "no full pass logged"),
          preflight.span_fits([], (26, 41)))
    folder = tempfile.mkdtemp(prefix="ndsgate")
    path = os.path.join(folder, "gate_times.txt")
    try:
        preflight.remember_pass(1553.0, path, day="2026-12-08")
        rows, dropped = preflight.remember_pass(
            2482.4, path, day="2026-12-09", outcome="fail")
        check("a full pass is added to the log, oldest first",
              rows == [(1553.0, "2026-12-08", "ok", "full", "-"),
                       (2482.4, "2026-12-09", "fail", "full", "-")], rows)
        check("a short log drops nothing", dropped == 0, dropped)
        trim = os.path.join(folder, "trim.txt")
        for number in range(preflight.PASS_KEEP + 1):
            kept, lost = preflight.remember_pass(
                float(number), trim, day="2026-12-09")
        check("the log keeps the newest passes",
              len(kept) == preflight.PASS_KEEP, len(kept))
        check("and counts the ones it drops",
              lost == 1 and kept[0][0] == 1.0, (lost, kept[0]))
        mix = os.path.join(folder, "mix.txt")
        preflight.remember_pass(1600.0, mix, day="2026-12-09")
        for number in range(preflight.PASS_KEEP + 1):
            mixed, lost = preflight.remember_pass(
                float(number), mix, day="2026-12-09", mode="fast")
        check("a fast row cannot push out a full one",
              len([row for row in mixed if row[3] == "full"]) == 1
              and len(mixed) == preflight.PASS_KEEP + 1,
              (len(mixed), lost))
        check("and a failed one is logged as failed",
              rows[-1][2] == "fail", rows)
        check("and reads back as the same rows",
              preflight.passages(path) == rows, preflight.passages(path))
        old = os.path.join(folder, "old.txt")
        with open(old, "w", encoding="utf-8") as handle:
            handle.write(" 1600.0  2020-01-01  ok  full\n")
        fresh, aged = preflight.remember_pass(1600.0, old,
                                              day="2026-12-09")
        check("a row from before the moved step reads as none",
              preflight.passages(old)[0].moved == "-",
              preflight.passages(old))
        check("a row older than the window is dropped",
              aged == 1 and fresh == [(1600.0, "2026-12-09", "ok",
                                       "full", "-")], fresh)
        inside = preflight.remember_pass(1500.0, old, day="2026-12-09")
        check("and a row inside it stays",
              len(inside[0]) == 2 and inside[1] == 0, inside)
        # the step a pass spent its time in goes in the row, so a slow
        # pass can be asked which step months later
        slow = os.path.join(folder, "slow.txt")
        preflight.remember_pass(1600.0, slow, day="2026-12-09",
                                slow="run_benches.py --only tb_spu")
        check("the slow step is kept in its row",
              preflight.passages(slow)
              == [(1600.0, "2026-12-09", "ok", "full",
                   "run_benches.py --only tb_spu")],
              preflight.passages(slow))
        moved_row = os.path.join(folder, "moved.txt")
        preflight.remember_pass(1600.0, moved_row, day="2026-12-09",
                                moved="run_benches.py")
        check("the moved step is kept beside the row",
              preflight.passages(moved_row)[-1].moved == "run_benches.py"
              and preflight.passages(moved_row)[-1]
              == (1600.0, "2026-12-09", "ok", "full", "-"),
              preflight.passages(moved_row))
        marked = os.path.join(folder, "marked.txt")
        preflight.remember_pass(1600.0, marked, day="2026-12-09",
                                slow="check_osd_align.py --rows",
                                moved="run_benches.py --only tb_spu")
        with open(marked, encoding="utf-8") as handle:
            line = [one for one in handle if "1600" in one][0]
        check("the moved step follows a visible mark",
              "check_osd_align.py --rows | run_benches.py --only tb_spu"
              in line
              and preflight.passages(marked)[-1].moved
              == "run_benches.py --only tb_spu", line)
        # the header is where the log says where its first rows came from,
        # so a rewrite writes it back rather than replacing it
        note = os.path.join(folder, "note.txt")
        with open(note, "w", encoding="utf-8") as handle:
            handle.write("# rows seeded from the older gate logs\n"
                         " 1500.0  2026-12-01  ok  full\n")
        preflight.remember_pass(1600.0, note, day="2026-12-09")
        check("the log's own comment header is written back",
              preflight.notes(note)
              == ["# rows seeded from the older gate logs"],
              preflight.notes(note))
        unmarked = os.path.join(folder, "unmarked.txt")
        with open(unmarked, "w", encoding="utf-8") as handle:
            handle.write("1600.0  2026-12-09  ok  full  run_benches.py  a.py\n"
                         "1700.0  2026-12-09  ok  full"
                         "  run_benches.py --only tb_spu\n")
        check("a row from before the mark still reads its moved step",
              [(row[4], row.moved) for row in preflight.passages(unmarked)]
              == [("run_benches.py", "a.py"),
                  ("run_benches.py --only tb_spu", "-")],
              [(row[4], row.moved) for row in preflight.passages(unmarked)])
        broken = os.path.join(folder, "broken.txt")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("2122.0  when  ok  full\n")
        check("a line that does not read as a pass is reported",
              preflight.reading(broken)[1] == ["2122.0  when  ok  full"],
              preflight.reading(broken))
        preflight.remember_pass(1600.0, broken, day="2026-12-09")
        check("and kept as a comment instead of dropped",
              preflight.reading(broken)[1] == []
              and any("2122.0" in line for line in
                      preflight.notes(broken)),
              preflight.notes(broken))
        # a repair is that rewrite alone: a hand edit is put in one shape
        # without another pass, and nothing is dropped
        scrambled = os.path.join(folder, "scrambled.txt")
        with open(scrambled, "w", encoding="utf-8") as handle:
            handle.write("# rows seeded by hand\n"
                         " 1553.0  2026-12-08  ok  full\n"
                         "2122.0  when  ok  full\n")
        with open(scrambled, encoding="utf-8") as handle:
            original = handle.read()
        fixed, moved, saved = preflight.repair(scrambled)
        with open(scrambled + ".bak", encoding="utf-8") as handle:
            kept_before = handle.read()
        check("a repair keeps the file as it was beside it",
              saved == scrambled + ".bak" and kept_before == original,
              (saved, kept_before))
        check("a repair keeps the row and moves the bad line",
              fixed == [(1553.0, "2026-12-08", "ok", "full", "-")]
              and moved == 1, (fixed, moved))
        with open(scrambled, encoding="utf-8") as handle:
            wrote = handle.read()
        check("and writes the log in its one shape",
              " 1553.0  2026-12-08  ok  full  - | -\n" in wrote
              and "# rows seeded by hand" in wrote
              and "# unreadable: 2122.0  when  ok  full" in wrote
              and preflight.reading(scrambled)[1] == [], wrote)
        again, moved, second = preflight.repair(scrambled)
        check("a second repair has nothing to move", moved == 0, moved)
        with open(second, encoding="utf-8") as handle:
            second_copy = handle.read()
        check("and never replaces the first backup",
              second == scrambled + ".bak.2"
              and os.path.exists(second)
              and second_copy == wrote
              and kept_before == original, (second, second_copy))
        steps = os.path.join(folder, "gate_steps.txt")
        preflight.remember_steps("fast", [(10.0, "a.py"), (2.5, "b.py")],
                                 steps)
        preflight.remember_steps("full", [(20.0, "a.py")], steps)
        check("a step log keeps each mode's own rows",
              preflight.step_times(steps) == {
                  "fast": {"a.py": 10.0, "b.py": 2.5},
                  "full": {"a.py": 20.0}}, preflight.step_times(steps))
        preflight.remember_steps("fast", [(3.0, "a.py")], steps)
        check("a fast pass leaves the full pass's rows alone",
              preflight.step_times(steps)["full"] == {"a.py": 20.0}
              and preflight.step_times(steps)["fast"] == {"a.py": 3.0},
              preflight.step_times(steps))
        fake = os.path.join(folder, "gate_times.txt")
        names = [fake + ".before-move-repair", fake + ".bak.10",
                 fake + ".bak", fake + ".bak.2"]
        for number, name in enumerate(names, 1):
            with open(name, "w", encoding="utf-8") as handle:
                handle.write("copy %d\n" % number)
            os.utime(name, (number * 1000, number * 1000))
        check("a backup list follows the repair order, not the clock",
              [os.path.basename(one) for one in preflight.backups(fake)]
              == ["gate_times.txt.bak", "gate_times.txt.bak.2",
                  "gate_times.txt.bak.10",
                  "gate_times.txt.before-move-repair"],
              preflight.backups(fake))
        before_prune = open(fake, encoding="utf-8").read()
        gone, saved = preflight.prune(fake, 3)
        copy = saved
        check("a prune copies the log first and names the copy",
              saved is not None
              and os.path.basename(saved) == "gate_times.txt.bak.11"
              and open(saved, encoding="utf-8").read() == before_prune,
              saved)
        check("a prune removes the oldest repairs and keeps the newest",
              [os.path.basename(one) for one in gone]
              == ["gate_times.txt.bak", "gate_times.txt.bak.2"]
              and [os.path.basename(one) for one in preflight.backups(fake)]
              == ["gate_times.txt.bak.10", "gate_times.txt.bak.11",
                  "gate_times.txt.before-move-repair"], gone)
        check("a prune writes the copy it kept in the log's header",
              preflight.prune_note(fake) == "gate_times.txt.bak.11",
              preflight.prune_note(fake))
        day = preflight.datetime.date.today().isoformat()
        check("and the note carries the day the prune ran",
              preflight.prune_day(fake) == day
              and any("gate_times.txt.bak.11 (%s)" % day in one
                      for one in preflight.notes(fake)),
              (preflight.prune_day(fake), preflight.notes(fake)))
        with open(fake, encoding="utf-8") as handle:
            head = handle.readlines()
        note_at = next(i for i, one in enumerate(head)
                       if one.startswith(preflight.PRUNE_NOTE))
        first_row = next(i for i, one in enumerate(head)
                         if one.strip() and not one.startswith("#"))
        check("the note sits with the header, above the rows",
              note_at < first_row, head[:4])
        check("and the note gives the copy's own path",
              preflight.prune_copy(fake) == fake + ".bak.11",
              preflight.prune_copy(fake))
        spares = preflight.backups(fake)
        gone, saved = preflight.prune(fake, 5)
        check("a prune with nothing to remove copies nothing",
              gone == [] and saved is None
              and preflight.backups(fake) == spares, (gone, saved))
        with open(copy, "a", encoding="utf-8") as handle:
            handle.write(" 1500.0  2026-12-06  ok  full  - | -\n")
        kept = open(copy, encoding="utf-8").read()
        was = open(fake, encoding="utf-8").read()
        restored, replaced, back = preflight.undo_prune(fake)
        check("an undo puts the kept copy back and names both",
              restored == fake + ".bak.11"
              and os.path.basename(replaced) == "gate_times.txt.bak.12"
              and back == 1
              and open(fake, encoding="utf-8").read() == kept
              and open(replaced, encoding="utf-8").read() == was,
              (restored, replaced, back))
        check("and the restored log no longer names a prune",
              preflight.prune_note(fake) is None,
              preflight.prune_note(fake))
        check("a second undo has nothing to put back",
              preflight.undo_prune(fake) == (None, None, 0),
              preflight.undo_prune(fake))
        check("a command without a folder reads the machine's log",
              preflight.log_for(["--prune-backups"],
                                "--prune-backups") == preflight.GATE_LOG,
              preflight.log_for(["--prune-backups"],
                                "--prune-backups"))
        check("a command with a folder reads that folder's log",
              preflight.log_for(["--undo-prune", folder], "--undo-prune")
              == fake, preflight.log_for(["--undo-prune", folder],
                                         "--undo-prune"))
        with open(fake, "a", encoding="utf-8") as handle:
            handle.write("# prune kept the log as gate_times.txt.gone.bak\n")
        missing, wanted, back = preflight.undo_prune(fake)
        check("an undo names a copy the log holds but is not here",
              missing is None and wanted == fake + ".gone.bak"
              and back == 0, (missing, wanted, back))
        check("a note from before the day still reads to its copy",
              preflight.prune_note(fake) == "gate_times.txt.gone.bak"
              and preflight.prune_day(fake) is None,
              (preflight.prune_note(fake), preflight.prune_day(fake)))
        check("a copy's rows the log holds are not owed back",
              preflight.rows_only_in(copy, copy) == 0
              and preflight.rows_only_in(copy, replaced) == 1,
              preflight.rows_only_in(copy, replaced))
        # the real command on a folder of its own: the same case that runs
        # the lines has to see the files the command leaves behind
        cli = os.path.join(folder, "cli")
        os.makedirs(cli)
        cli_log = os.path.join(cli, "gate_times.txt")
        cli_body = ("# a log the command runs on\n"
                    " 1600.0  2026-12-09  ok  full  - | -\n")
        with open(cli_log, "w", encoding="utf-8") as handle:
            handle.write(cli_body)
        for number in range(1, 5):
            name = cli_log + (".bak" if number == 1
                              else ".bak.%d" % number)
            with open(name, "w", encoding="utf-8") as handle:
                handle.write("copy %d\n" % number)
        was_argv = sys.argv
        try:
            sys.argv = ["preflight.py", "--prune-backups", cli]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("--prune-backups runs on the folder it is given",
                  code == 0 and "the log before this is kept as" in said
                  and os.path.exists(cli_log + ".bak.5"), said)
            sys.argv = ["preflight.py", "--undo-prune", cli]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("--undo-prune restores the log in that folder",
                  code == 0
                  and "restored the log from gate_times.txt.bak.5" in said
                  and open(cli_log, encoding="utf-8").read() == cli_body,
                  said)
            rep = os.path.join(folder, "rep")
            os.makedirs(rep)
            rep_log = os.path.join(rep, "gate_times.txt")
            with open(rep_log, "w", encoding="utf-8") as handle:
                handle.write("# a log with a line that does not read\n"
                             "  1600.0  2026-12-09  ok  full  -\n"
                             "  this line is not a pass at all\n")
            busy = None
            if os.path.exists(preflight.GATE_LOG):
                busy = open(preflight.GATE_LOG, encoding="utf-8").read()
            sys.argv = ["preflight.py", "--repair-log", rep]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("--repair-log runs on the folder it is given",
                  code == 0 and os.path.exists(rep_log + ".bak")
                  and "1 line(s) kept as a comment" in said, said)
            check("and the machine's log is not touched",
                  busy is None
                  or open(preflight.GATE_LOG,
                          encoding="utf-8").read() == busy,
                  "the machine's log changed")
            fgc = os.path.join(folder, "fgcli")
            os.makedirs(fgc)
            fgc_log = os.path.join(fgc, "gate_times.txt")
            with open(fgc_log, "w", encoding="utf-8") as handle:
                handle.write("# prune kept the log as"
                             " gate_times.txt.bak.9 (2026-12-06)\n"
                             "  1600.0  2026-12-09  ok  full  - | -\n")
            sys.argv = ["preflight.py", "--forget-prune", fgc]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("--forget-prune drops the note and shows its day",
                  code == 0
                  and "dropped the note of 2026-12-06 that named"
                  " gate_times.txt.bak.9" in said
                  and preflight.prune_note(fgc_log) is None, said)
            check("and says no prune note is left",
                  "no prune note is left" in said, said)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("a second --forget-prune has nothing to drop",
                  code == 1 and "nothing to forget" in said, said)
            check("and says so because the log names no prune",
                  "the log names no prune" in said, said)
            with open(fgc_log, "w", encoding="utf-8") as handle:
                handle.write("# prune kept the log as"
                             " gate_times.txt.bak.9 (2026-12-06)\n"
                             "# prune kept the log as"
                             " gate_times.txt.bak.7 (2026-12-01)\n"
                             "  1600.0  2026-12-09  ok  full  - | -\n")
            with open(fgc_log + ".bak.9", "w", encoding="utf-8") as h:
                h.write("live copy\n")
            sys.argv = ["preflight.py", "--forget-prune", fgc]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("--forget-prune drops the dead note under a live one",
                  code == 0
                  and "dropped the note of 2026-12-01 that named"
                  " gate_times.txt.bak.7" in said
                  and preflight.prune_note(fgc_log)
                  == "gate_times.txt.bak.9", said)
            check("the drop says what note is left",
                  "1 prune note(s) left" in said
                  and "names gate_times.txt.bak.9, which is here" in said,
                  said)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            check("and a log whose notes all have copies says that",
                  code == 1
                  and "every note names a copy that is here" in said,
                  said)
            rev = os.path.join(folder, "rev")
            os.makedirs(rev)
            rev_log = os.path.join(rev, "gate_times.txt")
            with open(rev_log, "w", encoding="utf-8") as handle:
                handle.write("# a log with one row\n"
                             "  1600.0  2026-12-09  ok  full  - | -\n")
            for number in (1, 2, 3, 4):
                name = rev_log + (".bak" if number == 1
                                  else ".bak.%d" % number)
                with open(name, "w", encoding="utf-8") as handle:
                    handle.write("copy %d\n" % number)
            sys.argv = ["preflight.py", "--prune-backups", rev]
            with contextlib.redirect_stdout(io.StringIO()):
                preflight.main()
            for number in (6, 7):
                shutil.copyfile(rev_log, rev_log + ".bak.%d" % number)
            with contextlib.redirect_stdout(io.StringIO()):
                preflight.main()
            sys.argv = ["preflight.py", "--forget-prune", rev]
            with contextlib.redirect_stdout(io.StringIO()):
                preflight.main()
            sys.argv = ["preflight.py", "--undo-prune", rev]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = preflight.main()
            said = buf.getvalue()
            today = preflight.datetime.date.today().isoformat()
            check("an undo says a dropped note comes back with the log",
                  code == 0
                  and ("the note of %s for gate_times.txt.bak.5"
                       " comes back" % today) in said
                  and "--forget-prune drops it again" in said
                  and preflight.prune_note(rev_log)
                  == "gate_times.txt.bak.5", said)
        finally:
            sys.argv = was_argv

        # a note whose copy is gone can be dropped; its day goes with it
        fg = os.path.join(folder, "fg")
        os.makedirs(fg)
        fg_log = os.path.join(fg, "gate_times.txt")
        with open(fg_log, "w", encoding="utf-8") as handle:
            handle.write("# a log with two notes\n"
                         "# prune kept the log as gate_times.txt.bak.5"
                         " (2026-12-01)\n"
                         "# prune kept the log as gate_times.txt.bak.8"
                         " (2026-12-06)\n"
                         "  1600.0  2026-12-09  ok  full  - | -\n")
        fg_copy = os.path.join(fg, "gate_times.txt.bak.8")
        with open(fg_copy, "w", encoding="utf-8") as handle:
            handle.write("older log\n")
        dead = preflight.dead_notes(fg_log)
        check("a dead note under a live one is found",
              [(one[0], one[1]) for one in dead]
              == [("gate_times.txt.bak.5", "2026-12-01")], dead)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.say_notes(fg_log)
        said = buf.getvalue()
        check("the notes left are listed with where each copy is",
              "2 prune note(s) left" in said
              and "the note of 2026-12-06 names gate_times.txt.bak.8,"
              " which is here" in said
              and "the note of 2026-12-01 names gate_times.txt.bak.5,"
              " which is not here" in said, said)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            preflight.say_prune_state(fg_log)
        said = buf.getvalue()
        check("and the close names it under the live last prune",
              "the last prune ran on 2026-12-06; gate_times.txt.bak.8"
              " is here" in said
              and "the note of 2026-12-01 names gate_times.txt.bak.5,"
              " which is not here" in said, said)
        got = preflight.forget_prune(fg_log)
        check("a dead note under a live one is dropped",
              got == ("gate_times.txt.bak.5", "2026-12-01", True)
              and preflight.prune_note(fg_log) == "gate_times.txt.bak.8",
              (got, preflight.prune_note(fg_log)))
        check("and only that note goes",
              sum(1 for one in preflight.notes(fg_log)
                  if one.startswith(preflight.PRUNE_NOTE)) == 1,
              preflight.notes(fg_log))
        got = preflight.forget_prune(fg_log)
        check("a note whose copy is here is not dropped",
              got == ("gate_times.txt.bak.8", "2026-12-06", False)
              and preflight.prune_note(fg_log) == "gate_times.txt.bak.8",
              (got, preflight.prune_note(fg_log)))
        os.remove(fg_copy)
        got = preflight.forget_prune(fg_log)
        check("then the newest note goes when its copy goes",
              got == ("gate_times.txt.bak.8", "2026-12-06", True)
              and preflight.prune_note(fg_log) is None, got)
        check("a log with no note has nothing to forget",
              preflight.forget_prune(fg_log) == (None, None, False),
              preflight.forget_prune(fg_log))
        with open(fg_log, "w", encoding="utf-8") as handle:
            handle.write("# a log with one note\n"
                         "# prune kept the log as gate_times.txt.bak.8"
                         " (2026-12-06)\n")
        old_copy = os.path.join(fg, "pre-prune.txt")
        with open(old_copy, "w", encoding="utf-8") as handle:
            handle.write("# a log with two notes\n"
                         "# prune kept the log as gone.bak (2026-12-01)\n"
                         "# prune kept the log as gate_times.txt.bak.8"
                         " (2026-12-06)\n")
        check("a note only the copy holds is the one an undo brings back",
              preflight.lost_notes(old_copy, fg_log)
              == [("gone.bak", "2026-12-01")],
              preflight.lost_notes(old_copy, fg_log))

        # the header keeps a few prune days, not only the newest
        hist = os.path.join(folder, "hist", "gate_times.txt")
        os.makedirs(os.path.dirname(hist))
        with open(hist, "w", encoding="utf-8") as handle:
            handle.write("# a log with a header\n"
                         " 1600.0  2026-12-09  ok  full  - | -\n")
        for number in range(1, 5):
            day = "2026-12-0%d" % number
            name = hist + ".bak.%d" % number
            with open(name, "w", encoding="utf-8") as handle:
                handle.write("copy %s\n" % day)
            preflight.note_prune(hist, name, day)
        kept_notes = [one for one in preflight.notes(hist)
                      if one.startswith(preflight.PRUNE_NOTE)]
        check("the header keeps the newest three prune notes",
              [one[len(preflight.PRUNE_NOTE):].split(" (")[0]
               for one in kept_notes]
              == ["gate_times.txt.bak.2", "gate_times.txt.bak.3",
                  "gate_times.txt.bak.4"], kept_notes)
        check("and the log reads the newest of them",
              preflight.prune_note(hist) == "gate_times.txt.bak.4"
              and preflight.prune_day(hist) == "2026-12-04",
              (preflight.prune_note(hist), preflight.prune_day(hist)))
        with open(hist, encoding="utf-8") as handle:
            hist_head = handle.readlines()
        last_note = max(i for i, one in enumerate(hist_head)
                        if one.startswith(preflight.PRUNE_NOTE))
        row_at = next(i for i, one in enumerate(hist_head)
                      if one.strip() and not one.startswith("#"))
        check("the notes stay above the rows", last_note < row_at,
              hist_head[:6])
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    # a gate of file readers never compiles an RTL file, so both lighter
    # modes keep benches; the whole suite stays behind the largest one
    check("the full gate runs the whole bench suite",
          preflight.bench_args("full") == [], preflight.bench_args("full"))
    check("the fast gate still runs one bench",
          preflight.bench_args("fast") == ["--only", "tb_spu"],
          preflight.bench_args("fast"))
    check("the medium gate adds the ARM9 benches",
          preflight.bench_args("medium")
          == ["--only", "tb_spu", "--only", "tb_arm9"],
          preflight.bench_args("medium"))
    check("no flag is the whole gate", preflight.mode([]) == "full",
          preflight.mode([]))
    check("--fix-quotes is not a gate mode",
          preflight.mode(["--fast", "--fix-quotes"]) == "fast",
          preflight.mode(["--fast", "--fix-quotes"]))
    check("--fast and --medium are read",
          preflight.mode(["--fast"]) == "fast"
          and preflight.mode(["--medium"]) == "medium", "")
    both = False
    try:
        preflight.mode(["--fast", "--medium"])
    except SystemExit:
        both = True
    check("asking for both modes is refused", both)
    check("a pass names the benches it ran",
          all(preflight.PASSES[m] for m in ("fast", "medium"))
          and preflight.PASSES["full"] == "", preflight.PASSES)

    # the quote check finds a step by the command README writes, so the key
    # has to be that spelling even where the plan built a Windows path
    key = preflight.command_of([os.path.join("tools", "check_docs.py")])
    check("a step's README key is its forward-slashed path",
          key == "python tools/check_docs.py", key)
    key = preflight.command_of([os.path.join("tools", "check_osd_align.py"),
                                "--rows"])
    check("and it carries the step's flags",
          key == "python tools/check_osd_align.py --rows", key)

    # the plan is what `main` runs, so a label or a missing flag is a test
    # failure rather than something only a full run would show
    suite = os.path.join("tools", "run_benches.py")
    fast = dict(preflight.plan("fast"))
    check("the fast plan names the SPU bench and its flag",
          fast.get("run_benches.py --only tb_spu")
          == [suite, "--only", "tb_spu"], fast.get("run_benches.py --only"))
    medium = dict(preflight.plan("medium"))
    check("the medium plan names both bench flags",
          medium.get("run_benches.py --only tb_spu --only tb_arm9")
          == [suite, "--only", "tb_spu", "--only", "tb_arm9"], medium)
    check("the full plan runs the suite with no flag",
          dict(preflight.plan("full")).get("run_benches.py") == [suite],
          dict(preflight.plan("full")).get("run_benches.py"))
    check("every guard is a step, and the bench is last",
          len(preflight.plan("full")) == len(preflight.GUARDS) + 1
          and preflight.plan("full")[-1][0].startswith("run_benches.py"),
          len(preflight.plan("full")))

    # one command for the whole write-back: the steps are unchanged, so the
    # record and the caps come from what this run itself measured
    check("--refresh writes the record back",
          preflight.refreshing(["--refresh"])
          and not preflight.refreshing(["--fix-quotes"]), "")
    check("--refresh corrects the quotes too",
          preflight.fix_quotes(["--refresh"])
          and preflight.fix_quotes(["--fix-quotes"])
          and not preflight.fix_quotes(["--fast"]), "")
    check("--refresh is not a gate size",
          preflight.mode(["--refresh"]) == "full", "")
    check("--verbose is not a gate size",
          preflight.mode(["--fast", "--verbose"]) == "fast", "")
    check("a refresh keeps the steps its mode runs",
          [a for _l, a in preflight.plan("fast", True)][:-1]
          == [a for _l, a in preflight.plan("fast")][:-1]
          and preflight.bench_args("fast", True)
          == ["--only", "tb_spu", "--write-times", "--write-caps"],
          preflight.bench_args("fast", True))
    check("the full refresh writes the whole record",
          preflight.bench_args("full", True)
          == ["--write-times", "--write-caps"],
          preflight.bench_args("full", True))

    # a quote belongs to a guard or to a bench, so the run says how many it
    # compared and how many belong to steps the chosen mode did not run
    seen = preflight.compared("fast")
    check("the fast gate compares the SPU bench's quote",
          "vvp /tmp/tb_spu" in seen, "")
    check("and a guard's quote", "python tools/check_docs.py" in seen, "")
    quotes = readme_quotes.quoted(readme_quotes.snippet(preflight.ROOT))
    fast_seen = set(c for c in quotes if c in seen)
    full_seen = set(c for c in quotes if c in preflight.compared("full"))
    check("a lighter gate compares less of the transcript",
          fast_seen < full_seen, len(full_seen) - len(fast_seen))
    check("a quoted step outside the mode has no comparison",
          any(c not in seen for c in quotes), len(quotes))
    check("the full gate compares every quoted command",
          preflight.unread("full") == [], len(preflight.unread("full")))
    check("a lighter gate has verdicts to name on request",
          len(preflight.unread("fast")) > 0, len(preflight.unread("fast")))
    check("a sim is grouped by its bench prefix",
          preflight.family("vvp /tmp/tb_spu") == "vvp /tmp/tb_*",
          preflight.family("vvp /tmp/tb_spu"))
    check("a python step is grouped by its script",
          preflight.family("python tools/check_x.py --fast")
          == "python tools/check_x.py",
          preflight.family("python tools/check_x.py --fast"))
    check("anything else is grouped by its program",
          preflight.family("git status") == "git", "")
    biggest = preflight.groups(preflight.unread("fast"))[0]
    check("the fast gate's sims are the largest group",
          biggest[0] == "vvp /tmp/tb_*"
          and len(biggest[1]) == len(preflight.unread("fast")), biggest[0])
    check("every skipped verdict lands in a group",
          sum(len(members) for _name, members in
              preflight.groups(preflight.unread("fast")))
          == len(preflight.unread("fast")), "")

    # the guard list is the gate, so a file it does not name is a case or a
    # checker that runs in no gate at all: the two lists have to cover the
    # tools folder, and every entry in them has to exist
    listed = set(script for script, _ in preflight.GUARDS)
    files = sorted(f for f in os.listdir(HERE) if f.endswith(".py"))
    loose = [f for f in files if f.startswith("check_") and f not in listed
             and f not in preflight.UNGUARDED]
    check("every checker is a guard or named suite-only", not loose, loose)
    loose = [f for f in files if f.startswith("test_") and f not in listed]
    check("every case file is a guard", not loose, loose)
    absent = [f for f in listed | set(preflight.UNGUARDED) if f not in files]
    check("every guard names a file that is here", not absent, absent)
    check("a suite-only checker says why",
          all(preflight.UNGUARDED.values()), preflight.UNGUARDED)

    # the digest counts the scripts a step can run, so every tool has to
    # be one of those, a case, a module a step imports or a named helper:
    # anything else would be counted or skipped by guess, and the helper
    # list is the only place that decision lives
    steps = set(script for script, _ in preflight.GUARDS)
    steps.add("run_benches.py")
    readme = os.path.join(os.path.dirname(HERE), "README.md")
    for _name, cc, run in run_benches.steps(readme):
        steps.update(re.findall(r"tools/([A-Za-z0-9_]+\.py)",
                                "%s %s" % (cc, run or "")))
    loose = [f for f in files if f not in steps
             and not f.startswith("test_")
             and f not in run_benches.SUPPORT
             and f not in run_benches.HELPERS]
    check("every tool is a step, a case, a module or a helper",
          not loose, loose)
    absent = [f for f in run_benches.HELPERS if f not in files]
    check("every helper names a file that is here", not absent, absent)
    both = [f for f in run_benches.HELPERS if f in run_benches.SUPPORT]
    check("a helper is not also called a module", not both, both)

    loop_case()
    check("no case writes the machine's pass log",
          preflight.passages() == before, preflight.passages())
    check("no case writes the machine's step log",
          preflight.step_times() == before_steps,
          preflight.step_times())
    return cases.finish("test_check_preflight")


if __name__ == "__main__":
    sys.exit(main())
