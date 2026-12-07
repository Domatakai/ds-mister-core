#!/usr/bin/env python3
"""The case counter the tool tests share, and the run that executes them.

The test files in this folder print one line per case and a verdict, and
several of them once carried their own copy of that counting. This is
the one copy: a case prints the same way whichever file it lives in, a
failing case repeats what it saw, and the same file runs every test in
`tools/`, so "the cases pass" is one command rather than a list of them.

  python tools/selftest.py                 # every test in tools/
  python tools/selftest.py preflight       # the files a name selects

  import selftest
  cases = selftest.Cases()
  cases.check("a name", condition, "what it saw")
  sys.exit(cases.finish("test_something"))
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class Cases:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.failures = []

    def check(self, name, good, detail=""):
        print("%-58s %s" % (name, "ok" if good else "FAIL"))
        if good:
            self.passed += 1
        else:
            self.failed += 1
            self.failures.append((name, detail))

    def finish(self, label):
        for name, detail in self.failures:
            print("FAIL %s: %r" % (name, detail))
        total = self.passed + self.failed
        verdict = "FAIL" if self.failed else "PASS"
        print("\n%s: %s (%d case%s)" % (label, verdict, total,
                                        "" if total == 1 else "s"))
        return 1 if self.failed else 0


COUNT = re.compile(r"\((\d+) case")


def counted(line):
    """How many cases a test's verdict line says it ran, or None."""
    found = COUNT.search(line)
    return int(found.group(1)) if found else None


def discovered(folder=HERE):
    """The test files beside this one, in a stable order."""
    return sorted(name for name in os.listdir(folder)
                  if name.startswith("test_") and name.endswith(".py"))


def picked(names, picks):
    """The files a run executes: all of them, or the names matched.

    A pick is a substring, the same as `run_benches.py --only`, so a run
    can be narrowed to a folder's worth of cases by the word they share.
    """
    return [name for name in names
            if not picks or any(p in name for p in picks)]


def run_one(path, cwd=ROOT):
    """One test file's exit code and the lines it printed."""
    done = subprocess.run([sys.executable, path], cwd=cwd,
                          stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True,
                          errors="replace")
    return done.returncode, [l for l in done.stdout.splitlines() if l.strip()]


def main(argv):
    """Every selected test, one line each, then the run's own verdict.

    A file's own last line is already its verdict and its count, so the
    run repeats that rather than inventing a second summary per file. A
    failure adds the case names it printed, and not the whole log: the
    file is long, and every failing case already names itself.
    """
    picks = [a for a in argv if not a.startswith("-")]
    names = picked(discovered(), picks)
    if not names:
        raise SystemExit("selftest: no test matched %s"
                         % ", ".join(repr(p) for p in picks))
    ran, passed, cases = 0, 0, 0
    for name in names:
        rc, lines = run_one(os.path.join(HERE, name))
        ran += 1
        if rc == 0:
            passed += 1
        verdict = lines[-1] if lines else "(no output)"
        cases += counted(verdict) or 0
        print("%s %-26s %s"
              % ("ok  " if rc == 0 else "FAIL", name, verdict))
        if rc != 0:
            for line in [l for l in lines if l.startswith("FAIL ")]:
                print("     " + line)
        sys.stdout.flush()
    print("\n%d file(s), %d case(s), %d failed"
          % (ran, cases, ran - passed))
    print("selftest: %s" % ("FAIL" if passed != ran else "PASS"))
    return 1 if passed != ran else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
