#!/usr/bin/env python3
"""Self-test for the generated-file guard.

Each case hands `check_generated.audit` one target, a runner that writes what
the case needs, and a source that stands in for the committed blob, so no
assembler runs and nothing outside a temporary folder is written:

  python fpga/tools/test_check_generated.py

One line per case; exits 1 if any of them fails.
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_generated
import selftest

cases = selftest.Cases()
check = cases.check

REL = os.path.join("out", "made.txt")
TARGET = ("gen_x.py", [], REL)
SPAN = ("gen_y.py", [], REL)
VECTOR = ("gen_z.py", [], REL)


def writer(data, code=0, output=""):
    """A runner that writes `data` where the generator would."""
    def runner(script, args, cwd):
        if data is not None:
            with open(os.path.join(cwd, REL), "wb") as handle:
                handle.write(data)
        return code, output
    return runner


def looked(committed, runner, on_disk=None):
    """Audit one target whose committed bytes are `committed`."""
    root = tempfile.mkdtemp(prefix="ndsgentest")
    if on_disk is not None:
        os.makedirs(os.path.join(root, "out"))
        with open(os.path.join(root, REL), "wb") as handle:
            handle.write(on_disk)
    try:
        return check_generated.audit(root, [TARGET], runner,
                                     lambda rel: committed, spans=[],
                                     vectors=[])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def spanned(committed, runner):
    """Audit one printed fragment whose committed file is `committed`."""
    root = tempfile.mkdtemp(prefix="ndsgentest")
    try:
        return check_generated.audit(root, [], runner,
                                     lambda rel: committed, spans=[SPAN],
                                     vectors=[])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def worded(committed, runner):
    """Audit one vector bench whose committed text is `committed`."""
    root = tempfile.mkdtemp(prefix="ndsgentest")
    try:
        return check_generated.audit(root, [], runner,
                                     lambda rel: committed, spans=[],
                                     vectors=[VECTOR])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def printer(text, code=0):
    """A runner that prints `text` where a fragment generator would."""
    def runner(script, args, cwd):
        return code, text
    return runner


def main():
    problems, skipped = looked(b"one\ntwo\n", writer(b"one\ntwo\n"))
    check("the same bytes pass", problems == [] and skipped == [],
          (problems, skipped))

    problems, skipped = looked(b"one\ntwo\n", writer(b"one\nTwo\n"))
    check("one changed byte is drift", len(problems) == 1, problems)
    check("and the drifted file is named",
          problems and "made.txt" in problems[0], problems)

    # the failure a `git diff` of the working copy cannot show
    problems, skipped = looked(b"one\ntwo\n", writer(b"one\r\ntwo\r\n"))
    check("line endings alone are drift", len(problems) == 1, problems)

    problems, skipped = looked(b"one\n", writer(None))
    check("a generator that writes nothing is drift",
          problems and "wrote no" in problems[0], problems)

    problems, skipped = looked(b"one\n", writer(b"one\n", 2, "boom\n"))
    check("a generator that fails is drift",
          problems and "exit 2" in problems[0], problems)
    check("and its last line is repeated",
          problems and "boom" in problems[0], problems)

    # no git to ask: the file on disk is the reference, and a missing one
    # is a problem rather than a pass
    problems, skipped = looked(None, writer(b"one\n"))
    check("an uncommitted file is reported",
          problems and "not committed" in problems[0], problems)
    problems, skipped = looked(None, writer(b"one\n"), on_disk=b"one\n")
    check("a tree without git falls back to the file on disk",
          problems == [], problems)

    # a machine without the assembler: said out loud, not counted as drift
    problems, skipped = looked(b"one\n",
                               writer(None, 1, check_generated.NEEDS + "\n"))
    check("a missing assembler is a skip, not a failure",
          problems == [] and len(skipped) == 1, (problems, skipped))

    # the ARM program generators print the fragment their bench carries
    problems, skipped = spanned(b"header\nblock\nfooter\n",
                                printer("block\n"))
    check("a printed fragment still in its file passes", problems == [],
          problems)
    problems, skipped = spanned(b"header\nblock\n", printer("blocK\n"))
    check("a fragment that moved on is drift",
          bool(problems) and "contains" in problems[0], problems)
    problems, skipped = spanned(b"header\r\nblock\r\n", printer("block\n"))
    check("a CRLF paste is not drift", problems == [], problems)
    problems, skipped = spanned(b"before\nhead\nmid\ntail\nafter\n",
                                printer("head\nmid\ntail\n"))
    check("the whole block is what the file must hold", problems == [],
          problems)
    problems, skipped = spanned(b"head\nmid\ntail\n", printer(""))
    check("a generator that prints nothing is drift",
          bool(problems) and "printed nothing" in problems[0], problems)
    # a program cut short still leaves a prefix of the bench, so the check
    # anchors at the block's last line: these generators end with the
    # address the program ends at, which moves when an instruction goes
    problems, skipped = spanned(
        b"head\nmid\ntail\n// ends at 0x40\nmore\n",
        printer("head\nmid\n// ends at 0x20\n"))
    check("a fragment cut short is drift",
          bool(problems) and "no longer contains" in problems[0], problems)
    # the bench this guard was written against carried the header twice
    problems, skipped = spanned(b"head\nhead\nmid\ntail\n",
                                printer("head\nmid\ntail\n"))
    check("an extra line in the file is drift",
          bool(problems) and "block it was pasted" in problems[0], problems)
    problems, skipped = spanned(b"block\n", printer(check_generated.NEEDS, 1))
    check("a fragment generator without keystone is a skip",
          problems == [] and len(skipped) == 1, (problems, skipped))

    # the SPU vectors are reformatted rather than pasted: two to a line
    # with the bench's own comments, so the words are what gets compared
    problems, skipped = worded(b"mem[0] = 16'h4140; mem[1] = 16'h80C0;\n",
                               printer("mem[0] = 16'h4140;\n"
                                       "mem[1] = 16'h80C0;\n"))
    check("the words a bench loads still match", problems == [], problems)
    problems, skipped = worded(b"mem[0] = 16'h4141;\n",
                               printer("mem[0] = 16'h4140;\n"))
    check("a changed word is drift",
          bool(problems) and "not 16'h4140" in problems[0], problems)
    problems, skipped = worded(b"mem[1] = 16'h80C0;\n",
                               printer("mem[0] = 16'h4140;\n"))
    check("a word the bench never loads is drift",
          bool(problems) and "never loads" in problems[0], problems)
    # the other direction: a vector the generator has stopped stating but
    # the bench still loads is a word nobody documents any more
    problems, skipped = worded(b"mem[0] = 16'h4140; mem[1] = 16'h80C0;\n",
                               printer("mem[0] = 16'h4140;\n"))
    check("a word left behind in the bench is drift",
          bool(problems) and "no longer states" in problems[0], problems)
    # a vector commented out is a vector the bench no longer drives
    problems, skipped = worded(b"// mem[0] = 16'h4140;\n",
                               printer("mem[0] = 16'h4140;\n"))
    check("a commented-out word is drift",
          bool(problems) and "never loads" in problems[0], problems)
    problems, skipped = worded(b"mem[0] = 16'h4140;\n", printer("none\n"))
    check("a vector generator that states no words is drift",
          bool(problems) and "stated no words" in problems[0], problems)

    # and the real tree, which is what the guard is for
    problems, skipped = check_generated.audit()
    check("the committed files match their generators", problems == [],
          problems)
    # a target that quietly dropped out of the lists would leave this green
    # otherwise
    total = (len(check_generated.TARGETS) + len(check_generated.SPANS)
             + len(check_generated.VECTORS))
    check("and the guard still covers seven generators", total == 7, total)

    return cases.finish("test_check_generated")


if __name__ == "__main__":
    sys.exit(main())
