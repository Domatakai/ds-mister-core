#!/usr/bin/env python3
"""Refuse a line wider than 79 columns in this folder's tools.

A line past 79 columns is hard to read in a diff, and the bench tools have
followed that rule by hand; this is the checker that holds them to it:

  python fpga/tools/check_style.py            # one verdict for the folder
  python fpga/tools/check_style.py --list     # each file's count and limit

Some files here predate the rule and carry their count in `LIMITS`. The
number may only go down: a file with fewer wide lines than its number asks
for the lower number, so a stale number cannot hide a new wide line. A file
that is not listed has none, and a limit for a file that has gone is
reported too. `--list` prints every listed file with the count it has and
the number it is allowed, which is the shape of the work left.

It prints each offender's `file: line (columns)` and exits 1 when it finds
any. Its cases, `test_check_style.py`, work in temporary folders.
"""

import argparse
import io
import os
import sys

LIMIT = 79

# Files that predate the rule, with the wide lines each has today. Fixing
# one means lowering its number: the checker says so when it is stale.
LIMITS = {
    "doc_report_check.py": 20,
    "quartus_status.py": 15,
    "gen_fw_default.py": 12,
    "memreport.py": 11,
    "gen_clk_program.py": 10,
    "gen_arm9_programs.py": 7,
    "gen_spu_vectors.py": 6,
}


def here():
    return os.path.dirname(os.path.abspath(__file__))


def wide(path, limit=LIMIT):
    """The (line number, columns) of each line wider than `limit`."""
    found = []
    with io.open(path, encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, 1):
            text = line.rstrip("\r\n")
            if len(text) > limit:
                found.append((number, len(text)))
    return found


def listing(folder, limits=LIMITS):
    """Each listed file with its count today and the number it may have."""
    rows = []
    for name in sorted(limits):
        path = os.path.join(folder, name)
        count = len(wide(path)) if os.path.isfile(path) else 0
        rows.append((name, count, limits[name]))
    return rows


def audit(folder, limits=LIMITS):
    """The problems in `folder`'s Python files, as readable lines."""
    files = sorted(f for f in os.listdir(folder) if f.endswith(".py"))
    problems = []
    for name in files:
        found = wide(os.path.join(folder, name))
        allowed = limits.get(name, 0)
        if len(found) > allowed:
            first = ", ".join("%d (%d)" % f for f in found[:4])
            problems.append(
                "%s: %d line(s) past %d columns, %d allowed: %s"
                % (name, len(found), LIMIT, allowed, first))
        elif len(found) < allowed:
            problems.append(
                "%s: %d line(s) past %d columns now, lower its limit to %d"
                % (name, len(found), LIMIT, len(found)))
    for name in sorted(limits):
        if name not in files:
            problems.append("%s: a limit for a file that is not here" % name)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true",
                    help="each listed file's count and its limit")
    a = ap.parse_args()

    folder = here()
    if a.list:
        rows = listing(folder)
        for name, count, limit in rows:
            print("%-24s %3d wide line(s), limit %d"
                  % (name, count, limit))
        print("%d file(s) listed, %d wide line(s) between them"
              % (len(rows), sum(row[1] for row in rows)))
        return 0

    problems = audit(folder)
    for problem in problems:
        print(problem)
    if problems:
        print("\ncheck_style: FAIL")
        return 1
    files = len([f for f in os.listdir(folder) if f.endswith(".py")])
    print("style ok: %d file(s), the listed ones within their count"
          % files)
    print("check_style: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
