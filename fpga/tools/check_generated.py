#!/usr/bin/env python3
"""Refuse a committed generated file that its generator no longer writes.

Six scripts under tools/ produce part of this tree: four write a file of
their own -- the firmware settings module, the two ARM program fragments
and the save chip's blank contents -- and two print a fragment that is
pasted into a bench. Nothing stopped one of them from drifting from its
script -- a hand edit, or a change to a script that nobody re-ran -- and a
drifted copy is a bench measuring something other than what the script
documents.

So each file target is produced again in a throwaway folder and compared
with the committed file byte for byte, and each printed fragment is
produced again and required to still be the block that file carries, from
its first line to its last. Bytes rather than text for the files, because
a change of line endings is exactly the drift a `git diff` of the working
copy hides.

The comparison is against the *committed* blob, not the working copy: git
checks this tree out with CRLF on Windows while the generators write LF, so
the two differ by every line ending on a fresh checkout and agree in the
repository. `git show :./path` gives the bytes that were committed, and a
tree without git falls back to the file on disk.

  python fpga/tools/check_generated.py

The ARM generators need keystone and capstone. Without them a script exits
with a named need instead of a traceback, and that is reported as a skip: the
guard says which one it could not compare rather than failing a machine that
cannot run it.
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# script, its arguments, and the file it writes, relative to fpga/
TARGETS = [
    ("gen_fw_default.py", [],
     os.path.join("rtl", "bus", "fw_default.sv")),
    ("gen_arm9_programs.py", ["--write"],
     os.path.join("tb", "tb_arm9_prog.svh")),
    ("gen_clk_program.py", ["--write"],
     os.path.join("tb", "tb_clk_prog.svh")),
    ("gen_save_blank.py", ["--write"],
     os.path.join("rtl", "cart", "save_blank.hex")),
]

# script, its arguments, and the file its output was pasted into: these
# generators print the fragment rather than write it, so the check is that
# the printed text is still what that file carries
SPANS = [
    ("gen_cp15_program.py", [], os.path.join("tb", "tb_arm9_cp15.sv")),
    ("gen_tcm_program.py", [], os.path.join("tb", "tb_arm9_tcm.sv")),
]

# what a generator says when its assembler or disassembler is missing
NEEDS = "needs: pip install"


def run(script, args, cwd):
    """Run one generator in `cwd`; returns (exit code, its output).

    stderr is kept apart from a run that succeeded: capstone warns about a
    deprecated encoding on stderr while printing the fragment on stdout,
    and a warning mixed into a fragment would read as drift.
    """
    done = subprocess.run(
        [sys.executable, os.path.join(HERE, script)] + args, cwd=cwd,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        errors="replace")
    if done.returncode == 0:
        return done.returncode, done.stdout
    return done.returncode, done.stdout + done.stderr


def blob(rel, root=ROOT):
    """The committed bytes of `rel`, or None when git cannot say."""
    done = subprocess.run(["git", "show", ":./" + rel.replace(os.sep, "/")],
                          cwd=root, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        return None
    return done.stdout


def flat(text):
    """One line ending, no outer blank lines: a CRLF paste still matches."""
    return text.replace("\r\n", "\n").strip()


def same_file(work, rel, output, want, where):
    """What is wrong with a generated file, or "" when it matches."""
    path = os.path.join(work, rel)
    if not os.path.exists(path):
        return "wrote no %s" % rel
    with open(path, "rb") as handle:
        made = handle.read()
    if made != want:
        return ("%s drifted (%d bytes written, %d %s)"
                % (rel, len(made), len(want), where))
    return ""


def same_fragment(work, rel, output, want, where):
    """What is wrong with a printed fragment, or "" when its file has it.

    Containment is too weak on its own: a generator that prints nothing
    satisfies it, and so does a program that was cut short, since what is
    left of it is still a prefix of the bench. So the block is located by
    its first line and bounded by its last, which for these programs carries
    the address the program ends at, and the run between them must be the
    whole block.
    """
    block = flat(output)
    if not block:
        return "printed nothing for %s" % rel
    lines = flat(want.decode("utf-8", "replace")).split("\n")
    body = block.split("\n")
    if body[0] not in lines or body[-1] not in lines:
        return "%s no longer contains what it prints" % rel
    start = lines.index(body[0])
    end = lines.index(body[-1], start)
    if "\n".join(lines[start:end + 1]) != block:
        return "%s no longer holds the block it was pasted from" % rel
    return ""


def reference(rel, root, source):
    """The bytes `rel` should have, and where they came from."""
    want = source(rel)
    if want is not None:
        return want, "committed"
    path = os.path.join(root, rel)
    if not os.path.exists(path):
        return None, ""
    with open(path, "rb") as handle:
        return handle.read(), "on disk"


def failed(script, code, output, problems, skipped):
    """Sort a generator that would not run into a skip or a problem."""
    if NEEDS in output:
        skipped.append("%s (%s)" % (script, NEEDS))
        return
    last = output.strip().splitlines()
    problems.append("%s: exit %d, %s"
                    % (script, code, last[-1] if last else "no output"))


def audit(root=ROOT, targets=TARGETS, runner=run, source=blob, spans=SPANS):
    """Each target's drift, and the ones that could not be run."""
    problems, skipped = [], []
    jobs = [(s, a, r, same_file) for s, a, r in targets]
    jobs += [(s, a, r, same_fragment) for s, a, r in spans]
    for script, args, rel, compare in jobs:
        work = tempfile.mkdtemp(prefix="ndsgen")
        try:
            os.makedirs(os.path.dirname(os.path.join(work, rel)),
                        exist_ok=True)
            code, output = runner(script, args, work)
            if code != 0:
                failed(script, code, output, problems, skipped)
                continue
            want, where = reference(rel, root, source)
            if want is None:
                problems.append("%s: %s is not committed" % (script, rel))
                continue
            trouble = compare(work, rel, output, want, where)
            if trouble:
                problems.append("%s: %s" % (script, trouble))
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return problems, skipped


def main():
    problems, skipped = audit()
    for line in skipped:
        print("skip    : %s" % line)
    for problem in problems:
        print("drift   : %s" % problem)
    if problems:
        print("\ncheck_generated: FAIL")
        return 1
    total = len(TARGETS) + len(SPANS)
    print("generated files match their generators (%d compared, %d skipped)"
          % (total - len(skipped), len(skipped)))
    print("check_generated: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
