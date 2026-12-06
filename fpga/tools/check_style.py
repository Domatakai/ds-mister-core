#!/usr/bin/env python3
"""Refuse a line wider than 79 columns in this folder's tools.

A line past 79 columns is hard to read in a diff, and the bench tools have
followed that rule by hand; this is the checker that holds them to it:

  python fpga/tools/check_style.py

Some files here predate the rule and carry their count in `LIMITS`. The
number may only go down: a file with fewer wide lines than its number asks
for the lower number, so a stale number cannot hide a new wide line. A file
that is not listed has none, and a limit for a file that has gone is
reported too. Columns are counted as characters, so a tab counts as one.

It prints each offender's `file: line (columns)` and exits 1 when it finds
any. Its cases, `test_check_style.py`, work in temporary folders.
"""

import io
import os
import sys

LIMIT = 79

# Files that predate the rule, with the wide lines each has today. Fixing
# one means lowering its number: the checker says so when it is stale.
LIMITS = {
    "area_audit.py": 25,
    "bench_guard.py": 1,
    "check_ascal_stage.py": 2,
    "check_memmap.py": 3,
    "doc_report_check.py": 20,
    "gen_arm9_programs.py": 7,
    "gen_clk_program.py": 10,
    "gen_cp15_program.py": 1,
    "gen_fw_default.py": 12,
    "gen_spu_vectors.py": 6,
    "gen_tcm_program.py": 2,
    "memreport.py": 11,
    "quartus_status.py": 15,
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
    folder = here()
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
