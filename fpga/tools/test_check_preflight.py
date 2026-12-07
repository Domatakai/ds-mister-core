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
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import preflight
import selftest

cases = selftest.Cases()
check = cases.check


def printed(fn, *args):
    """The lines a function prints."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*args)
    return buf.getvalue().splitlines()


def main():
    # the verdict is the last line and names a failure by itself, so the
    # lines above it are the only ones that can carry a cause
    check("a cause in the tail is kept",
          preflight.detail(["ok", "FAIL one", "FAIL two", "step: FAIL"])
          == ["FAIL one", "FAIL two", "step: FAIL"],
          preflight.detail(["ok", "FAIL one", "FAIL two", "step: FAIL"]))

    check("a cause further back is found",
          preflight.detail(["FAIL top", "ok", "ok", "ok", "step: FAIL"])
          == ["FAIL top", "step: FAIL"],
          preflight.detail(["FAIL top", "ok", "ok", "ok", "step: FAIL"]))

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

    # a gate of file readers never compiles an RTL file, so the push path
    # keeps one bench; the whole suite stays on the other side of the flag
    check("the full gate runs the whole bench suite",
          preflight.bench_args(False) == [], preflight.bench_args(False))
    check("the fast gate still runs one bench",
          preflight.bench_args(True) == ["--only", "tb_spu"],
          preflight.bench_args(True))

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
    fast = dict(preflight.plan(True))
    check("the fast plan names the SPU bench and its flag",
          fast.get("run_benches.py --only tb_spu")
          == [suite, "--only", "tb_spu"], fast.get("run_benches.py --only"))
    check("the full plan runs the suite with no flag",
          dict(preflight.plan(False)).get("run_benches.py") == [suite],
          dict(preflight.plan(False)).get("run_benches.py"))
    check("every guard is a step, and the bench is last",
          len(preflight.plan(False)) == len(preflight.GUARDS) + 1
          and preflight.plan(False)[-1][0].startswith("run_benches.py"),
          len(preflight.plan(False)))

    return cases.finish("test_check_preflight")


if __name__ == "__main__":
    sys.exit(main())
