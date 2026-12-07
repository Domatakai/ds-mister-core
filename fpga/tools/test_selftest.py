#!/usr/bin/env python3
"""The runner's own cases: what it finds, and what it makes of a run.

`selftest.py` turns every case file in this folder into one verdict, so
the parts a reader relies on have cases of their own: which files it
finds, what it reads out of a verdict's case count, and that a failing
file names its failing cases instead of printing the whole log again.

  python fpga/tools/test_selftest.py

One line per case; exits 1 if any of them fails. The two scripts it runs
are written to a temporary folder, so nothing in the tree is executed
twice.
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import selftest  # noqa: E402

cases = selftest.Cases()
check = cases.check

PASSING = ('print("a check ok")\n'
           'print("test_tiny: PASS (2 cases)")\n')

FAILING = ('print("a check ok")\n'
           'print("FAIL a check: what it saw")\n'
           'print("test_tiny: FAIL (2 cases)")\n'
           'raise SystemExit(1)\n')


def main():
    names = selftest.discovered()
    check("the runner finds this file", "test_selftest.py" in names, names)
    check("and finds nothing but test files",
          all(n.startswith("test_") and n.endswith(".py") for n in names),
          names)
    check("and a checker is not one of them",
          not any(n.startswith("check_") for n in names), names)

    check("a name selects the files it matches",
          selftest.picked(names, ["preflight"])
          == ["test_check_preflight.py"],
          selftest.picked(names, ["preflight"]))
    check("no name selects all of them",
          selftest.picked(names, []) == names, "")
    check("a name that matches nothing selects nothing",
          selftest.picked(names, ["no_such_test"]) == [], "")

    check("a verdict's case count is read",
          selftest.counted("test_x: PASS (51 cases)") == 51,
          selftest.counted("test_x: PASS (51 cases)"))
    check("one case is counted too",
          selftest.counted("test_x: PASS (1 case)") == 1,
          selftest.counted("test_x: PASS (1 case)"))
    check("a verdict without a count has none",
          selftest.counted("test_x: PASS") is None,
          selftest.counted("test_x: PASS"))

    folder = tempfile.mkdtemp(prefix="ndsself")
    try:
        tiny = os.path.join(folder, "test_tiny.py")
        with open(tiny, "w", encoding="utf-8") as handle:
            handle.write(PASSING)
        rc, lines = selftest.run_one(tiny, folder)
        check("a passing file exits 0", rc == 0, rc)
        check("and its verdict is the last line it prints",
              lines[-1] == "test_tiny: PASS (2 cases)", lines)
        with open(tiny, "w", encoding="utf-8") as handle:
            handle.write(FAILING)
        rc, lines = selftest.run_one(tiny, folder)
        check("a failing file exits nonzero", rc != 0, rc)
        check("and names the case that failed",
              "FAIL a check: what it saw" in lines, lines)
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    return cases.finish("test_selftest")


if __name__ == "__main__":
    sys.exit(main())
