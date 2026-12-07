#!/usr/bin/env python3
"""The gate a push has to pass: every claim in the docs, every bench.

Nothing here needs Quartus or the board, so it can run on any machine that
has iverilog. Three modes, and every one of them compiles something:

  python tools/preflight.py           # the guards and the whole suite
  python tools/preflight.py --medium  # the guards and the ARM9 benches
  python tools/preflight.py --fast    # the guards and the SPU bench, a
                                      # few minutes: the OSD bench is
                                      # most of it

Installing it as this repository's pre-push hook:

  printf '#!/bin/sh\nexec python fpga/tools/preflight.py --fast\n' \
      > .git/hooks/pre-push && chmod +x .git/hooks/pre-push

The hook is local and is not committed; the suite it runs is the one the
documentation quotes, so a push cannot silently carry a stale figure or a
bench nobody compiles. `--fix-quotes` writes the line a step printed back
into the transcript instead of failing on it, which is what a case count
that moved needs: the run that disproved the quote is the run that can
correct it.
"""

import os
import subprocess
import sys

import readme_quotes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARDS = [
    ("check_docs.py", []),
    ("check_memmap.py", []),
    ("check_benches.py", []),
    ("check_readmemh.py", []),
    ("check_style.py", []),
    ("check_generated.py", []),
    ("check_hook.py", []),
    ("test_check_docs.py", []),
    ("test_check_memmap.py", []),
    ("test_check_benches.py", []),
    ("test_check_readmemh.py", []),
    ("test_check_style.py", []),
    ("test_selftest.py", []),
    ("test_check_generated.py", []),
    ("test_check_hook.py", []),
    ("test_readme_quotes.py", []),
    ("test_quartus_status.py", []),
    ("test_doc_report_check.py", []),
    ("test_run_benches.py", []),
    ("test_area_audit.py", []),
    ("area_audit.py", ["--check-shipped"]),
    ("test_bump_build_id.py", []),
    ("test_check_osd_align.py", []),
    ("test_check_preflight.py", []),
    # the OSD bench is the one bench cheap enough to sit in the guards, and
    # both halves of it are asked in one step: three frame heights and the
    # enable's parity, then the picture runs -- the bar across the edge, the
    # band inside it, the fill pair, the colour sweep, the taps ladder and
    # the controls that must reject. One step, because the two halves are
    # asked of the same two trees and a second entry would build them again.
    # The checker records the shipped height and ladder and compares
    # sys/osd.v against them before it builds anything, so a threshold that
    # moves fails in under a second instead of after the simulations
    ("check_osd_align.py", ["--rows", "--quick", "--pictures"]),
]


# A checker the bench suite runs instead of the gate. The suite's snippet
# already asks it, and it needs the RTL trees a push may not build, so a
# guard entry would ask the fast path for work it is not meant to do. It is
# named here so that a checker cannot be added and quietly run by nobody.
UNGUARDED = {
    "check_ascal_stage.py": "a step of the bench suite, not the gate",
}


# What a pass says it ran: a gate that hides its size cannot be trusted to
# have run the bench a reader assumes it did.
PASSES = {
    "full": "",
    "fast": " (guards and the SPU bench)",
    "medium": " (guards, the SPU bench and the ARM9 benches)",
}


def run(args):
    """Run one step; return (ok, its output lines)."""
    p = subprocess.run([sys.executable] + args, cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, errors="replace")
    return p.returncode == 0, [l for l in p.stdout.splitlines() if l.strip()]


def detail(lines):
    """What to repeat under a failing step: its cause, not just the verdict.

    A step's verdict is the last line it printed, so a step that prints its
    reasons first is covered by the two lines above that verdict. One that
    fails with its reason further back would show three lines of verdict to
    nobody's use, so the first line naming a failure is taken instead.

    The suite is the exception: its failing steps are `FAIL <name>` lines
    with their causes indented under them, so every one of those is kept.
    A run that failed four benches should not name only the first.
    """
    named, inside = [], False
    for line in lines:
        if line.startswith("FAIL "):
            named.append(line)
            inside = True
        elif inside and line.startswith(" "):
            named.append(line)
        else:
            inside = False
    if named:
        if named[-1] != lines[-1]:
            named.append(lines[-1])
        return named
    tail = lines[-3:]
    # the verdict is the last line and names a failure by itself, so only
    # the lines above it count as carrying a cause
    if any("fail" in l.lower() for l in tail[:-1]):
        return tail
    cause = next((l for l in lines[:-1] if "fail" in l.lower()), None)
    return [cause, lines[-1]] if cause else lines[-2:]


def report(label, result, failed):
    """One guard's line, and its cause again underneath when it failed."""
    ok, lines = result
    print("%s %-36s %s" % ("ok  " if ok else "FAIL", label,
                           lines[-1] if lines else "(no output)"))
    if not ok:
        for line in detail(lines)[:-1]:
            print("     %s" % line)
        failed.append(label)


def bench_args(mode):
    """The bench step: the whole suite, or the benches a mode keeps.

    A gate made only of file readers is a gate that never compiles an RTL
    file, so neither lighter mode drops the benches. `--fast` keeps the one
    whose two trees build and run in seconds. `--medium` keeps that one and
    the three ARM9 benches -- where a change to the CPU, the RTL that moves
    most often, is measured -- for about five minutes more; the rest stay
    behind the full suite, where the long simulations belong.
    """
    return {"fast": ["--only", "tb_spu"],
            "medium": ["--only", "tb_spu", "--only", "tb_arm9"],
            "full": []}[mode]


def mode(argv):
    """Which gate to run: `--fast`, `--medium`, or the whole suite."""
    flags = [f for f in argv if f in ("--fast", "--medium")]
    if len(flags) > 1:
        raise SystemExit("preflight: pick one of --fast and --medium")
    return flags[0][2:] if flags else "full"


def command_of(args):
    """The command README writes for a step, whatever we built it from.

    The plan builds paths with this machine's separator; the transcript is
    written with `/`, and a key that does not match is a quote that is
    silently never checked.
    """
    return ("python " + " ".join(args)).replace(os.sep, "/")


def plan(which="full"):
    """Every step the gate runs, in order, as (label, arguments).

    The mode is part of the label: the same checker twice with different
    flags would otherwise print two lines that look like one.
    """
    steps = []
    for script, extra in GUARDS:
        label = script + (" " + " ".join(extra) if extra else "")
        steps.append((label, [os.path.join("tools", script)] + extra))
    args = bench_args(which)
    steps.append(("run_benches.py" + (" " + " ".join(args) if args else ""),
                  [os.path.join("tools", "run_benches.py")] + args))
    return steps


def main():
    """Every step, and the README's own count for each one that has one.

    The counts live in the transcript beside the commands, so a step that
    prints a different number from the one documented has made the docs
    stale -- and the step that knows the real count is already running, so
    comparing costs nothing but the line it prints.
    """
    which = mode(sys.argv[1:])
    fix = "--fix-quotes" in sys.argv[1:]
    snippet = readme_quotes.snippet(ROOT)
    quotes = readme_quotes.quoted(snippet)
    doubles = readme_quotes.doubled(snippet)
    failed, stale, checked, fixes = [], [], 0, {}
    for label, args in plan(which):
        result = run(args)
        report(label, result, failed)
        command = command_of(args)
        if command in quotes:
            checked += 1
            trouble = readme_quotes.missing(command, result[1], quotes)
            if trouble and fix and result[1]:
                fixes[command] = result[1][-1]
                print("     quote updated: %s" % result[1][-1])
            elif trouble:
                stale.append(trouble)
    for command in sorted(doubles):
        print("     %s quotes %d verdicts: %s"
              % (command, len(doubles[command]),
                 ", ".join(doubles[command])))
    if fixes:
        readme_quotes.rewrite_file(fixes, os.path.join(ROOT, "README.md"))
        print("     %d quote(s) rewritten in README.md" % len(fixes))
    for trouble in stale:
        print("     " + trouble)
    print("readme: %d of %d quoted verdict(s) checked, %d stale, %d doubled"
          % (checked, len(quotes), len(stale), len(doubles)))
    if stale:
        failed.append("README.md counts")
    if doubles:
        failed.append("README.md double quotes")
    if failed:
        print("\npreflight: FAIL (%s)" % ", ".join(failed))
        return 1
    print("\npreflight: PASS%s" % PASSES[which])
    return 0


if __name__ == "__main__":
    sys.exit(main())
