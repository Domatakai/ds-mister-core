#!/usr/bin/env python3
"""Self-test for the line-width guard.

A guard that only ever sees a clean folder proves nothing, so each case
hands `check_style.audit` a temporary folder with something wrong in it and
requires a problem back:

  python fpga/tools/test_check_style.py

One line per case; exits 1 if any of them fails. Nothing outside a
temporary folder is written.
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_style
import selftest

cases = selftest.Cases()
check = cases.check


def folder(lines=(), name="tool.py"):
    """A temporary folder holding one file of the given lines."""
    root = tempfile.mkdtemp(prefix="ndsstyle")
    if lines is not None:
        text = "".join(line + "\n" for line in lines)
        with open(os.path.join(root, name), "w", encoding="utf-8") as out:
            out.write(text)
    return root


def main():
    short = "x" * check_style.LIMIT
    long_line = "x" * (check_style.LIMIT + 1)

    root = folder(["# a line that fits", short])
    try:
        check("a folder within the limit passes",
              check_style.audit(root, {}) == [], check_style.audit(root, {}))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = folder(["# fine", long_line])
    try:
        problems = check_style.audit(root, {"tool.py": 1})
        check("a file at its number passes", problems == [], problems)
        problems = check_style.audit(root, {})
        check("one over the limit is reported", len(problems) == 1, problems)
        check("and the line and its width are named",
              problems and "2 (80)" in problems[0], problems)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = folder(["# fine", long_line, long_line])
    try:
        problems = check_style.audit(root, {"tool.py": 1})
        check("one past the number is reported", len(problems) == 1, problems)
        problems = check_style.audit(root, {"tool.py": 5})
        check("a stale number asks for the lower one",
              problems and "lower its limit to 2" in problems[0], problems)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = folder([])
    try:
        problems = check_style.audit(root, {"gone.py": 3})
        check("a limit for a file that is gone is reported",
              problems and "not here" in problems[0], problems)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # the list mode: each file with its count and the number it may have
    root = folder([long_line])
    try:
        rows = check_style.listing(root, {"tool.py": 2})
        check("a listing carries the count and the limit",
              rows == [("tool.py", 1, 2)], rows)
        rows = check_style.listing(root, {"gone.py": 2})
        check("a listing of a file that is gone says zero",
              rows == [("gone.py", 0, 2)], rows)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # and the real folder: every tool within its number
    problems = check_style.audit(HERE)
    check("the tools are within their numbers", problems == [], problems)
    rows = check_style.listing(HERE)
    check("the listing covers the files that carry a limit",
          [row[0] for row in rows] == sorted(check_style.LIMITS), rows)
    check("and the counts in it are the ones the audit uses",
          all(row[1] == row[2] for row in rows),
          [row for row in rows if row[1] != row[2]])

    return cases.finish("test_check_style")


if __name__ == "__main__":
    sys.exit(main())
