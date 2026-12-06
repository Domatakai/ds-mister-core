#!/usr/bin/env python3
"""The gate a push has to pass: every claim in the docs, every bench.

Nothing here needs Quartus or the board, so it can run on any machine that
has iverilog. Two modes:

  python tools/preflight.py          # the guards and the whole suite
  python tools/preflight.py --fast   # the guards only, about two and a
                                     # half minutes: two of them are the OSD
                                     # bench's own halves

Installing it as this repository's pre-push hook:

  printf '#!/bin/sh\nexec python fpga/tools/preflight.py --fast\n' \
      > .git/hooks/pre-push && chmod +x .git/hooks/pre-push

The hook is local and is not committed; the suite it runs is the one the
documentation quotes, so a push cannot silently carry a stale figure or a
bench nobody compiles.
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARDS = [
    ("check_docs.py", []),
    ("check_memmap.py", []),
    ("check_benches.py", []),
    ("test_check_docs.py", []),
    ("test_check_memmap.py", []),
    ("test_check_benches.py", []),
    ("test_area_audit.py", []),
    ("area_audit.py", ["--check-shipped"]),
    ("test_bump_build_id.py", []),
    ("test_check_osd_align.py", []),
    # the row model is the one bench cheap enough to sit in the guards: three
    # frame heights and the enable's parity, 43 s, and a threshold change in
    # sys/osd.v is what it catches
    ("check_osd_align.py", ["--rows", "--quick"]),
    # the picture half is the other one small enough to sit here: a bar across
    # the overlay's edge, a band inside it, the fill pair, the colour sweep,
    # the taps ladder and the controls that must reject, 59 s
    ("check_osd_align.py", ["--pictures"]),
]


def run(args):
    """Run one step; return (ok, last output line, the three lines)."""
    p = subprocess.run([sys.executable] + args, cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, errors="replace")
    lines = [l for l in p.stdout.splitlines() if l.strip()]
    return (p.returncode == 0, lines[-1] if lines else "(no output)",
            lines[-3:])


def report(label, result, failed):
    """One guard's line, and its last few lines again when it failed.

    The summary line carries the step's final line, which is its verdict;
    a failure's verdict alone does not say what broke, so the two lines
    before it are printed under it rather than left in a scrollback nobody
    can see after the hook has run.
    """
    ok, tail, detail = result
    print("%s %-36s %s" % ("ok  " if ok else "FAIL", label, tail))
    if not ok:
        for line in detail[:-1]:
            print("     %s" % line)
        failed.append(label)


def main():
    fast = "--fast" in sys.argv[1:]
    failed = []
    for script, extra in GUARDS:
        # the mode is part of the name: the same checker twice with different
        # flags would otherwise print two lines that look like one
        report(script + (" " + " ".join(extra) if extra else ""),
               run([os.path.join("tools", script)] + extra), failed)
    if not fast:
        report("run_benches.py", run([os.path.join("tools",
                                                   "run_benches.py")]),
               failed)
    if failed:
        print("\npreflight: FAIL (%s)" % ", ".join(failed))
        return 1
    print("\npreflight: PASS%s" % (" (guards only)" if fast else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
