#!/usr/bin/env python3
"""Refuse a committed generated file that its generator no longer writes.

Three files in this tree are written by a script under tools/: the firmware
settings module and the two ARM program fragments. Nothing stopped one of
them from drifting from its script -- a hand edit, or a change to a script
that nobody re-ran -- and a drifted copy is a bench measuring something other
than what the script documents.

So each target is produced again in a throwaway folder and compared with the
committed file byte for byte. Bytes rather than text, because a change of
line endings is exactly the drift a `git diff` of the working copy hides.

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
]

# what a generator says when its assembler or disassembler is missing
NEEDS = "needs: pip install"


def run(script, args, cwd):
    """Run one generator in `cwd`; returns (exit code, its output)."""
    done = subprocess.run(
        [sys.executable, os.path.join(HERE, script)] + args, cwd=cwd,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        errors="replace")
    return done.returncode, done.stdout


def blob(rel, root=ROOT):
    """The committed bytes of `rel`, or None when git cannot say."""
    done = subprocess.run(["git", "show", ":./" + rel.replace(os.sep, "/")],
                          cwd=root, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        return None
    return done.stdout


def audit(root=ROOT, targets=TARGETS, runner=run, source=blob):
    """Each target's drift, and the ones that could not be run."""
    problems, skipped = [], []
    for script, args, rel in targets:
        work = tempfile.mkdtemp(prefix="ndsgen")
        try:
            made_path = os.path.join(work, rel)
            os.makedirs(os.path.dirname(made_path), exist_ok=True)
            code, output = runner(script, args, work)
            if code != 0:
                last = output.strip().splitlines()
                if NEEDS in output:
                    skipped.append("%s (%s)" % (script, NEEDS))
                else:
                    problems.append(
                        "%s: exit %d, %s"
                        % (script, code, last[-1] if last else "no output"))
                continue
            if not os.path.exists(made_path):
                problems.append("%s: wrote no %s" % (script, rel))
                continue
            with open(made_path, "rb") as handle:
                made = handle.read()
            where = "committed"
            want = source(rel)
            if want is None:
                where = "on disk"
                want_path = os.path.join(root, rel)
                if not os.path.exists(want_path):
                    problems.append(
                        "%s: %s is not committed" % (script, rel))
                    continue
                with open(want_path, "rb") as handle:
                    want = handle.read()
            if made != want:
                problems.append(
                    "%s: %s drifted (%d bytes written, %d %s)"
                    % (script, rel, len(made), len(want), where))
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
    print("generated files match their generators (%d compared, %d skipped)"
          % (len(TARGETS) - len(skipped), len(skipped)))
    print("check_generated: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
