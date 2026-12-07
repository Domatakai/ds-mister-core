#!/usr/bin/env python3
"""The pre-push hook this tree documents, and whether it is installed.

preflight's docstring gives the install line, and the documentation quotes
it, but nothing checked the result. A clone without the hook pushes with no
gate at all: the suite every figure here is checked by is simply never
asked. This reads the hook and names what it runs, so the answer is a line
in the gate instead of something a reader has to remember.

  python fpga/tools/check_hook.py

Outside a git checkout there is nothing to look at -- a source tarball, a
CI export -- and the script says so rather than failing.
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

INSTALL = ("printf '#!/bin/sh\\nexec python fpga/tools/preflight.py --fast\\n'"
           " > .git/hooks/pre-push && chmod +x .git/hooks/pre-push")


def hook_path(root=ROOT):
    """Where this checkout keeps its hooks, or "" when it is not one."""
    done = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True)
    if done.returncode != 0:
        return ""
    gitdir = done.stdout.strip()
    if not os.path.isabs(gitdir):
        gitdir = os.path.join(root, gitdir)
    return os.path.join(os.path.abspath(gitdir), "hooks", "pre-push")


def audit(text):
    """What is wrong with a hook's text, or "" when it runs the fast gate."""
    if text is None:
        return "no pre-push hook: a push from this clone runs no gate"
    flat = " ".join(text.split())
    if "preflight.py" not in flat:
        return "the pre-push hook does not run preflight.py"
    if "--fast" not in flat:
        return "the pre-push hook runs preflight.py without --fast"
    return ""


def main():
    path = hook_path()
    if not path:
        print("not a git checkout: there is no hook to check")
        print("check_hook: PASS")
        return 0
    text = None
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    trouble = audit(text)
    if trouble:
        print(trouble)
        print("install it with:")
        print("  " + INSTALL)
        print("\ncheck_hook: FAIL")
        return 1
    print("pre-push runs: %s" % " ".join(text.split()))
    print("check_hook: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
