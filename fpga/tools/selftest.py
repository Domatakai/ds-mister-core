#!/usr/bin/env python3
"""The case counter the tool tests share.

Four files print one line per case and a summary, and three of them had
their own copy of that counting. This is the one copy: a case prints the
same way whichever file it lives in, and a failing case repeats what it saw.

  import selftest
  cases = selftest.Cases()
  cases.check("a name", condition, "what it saw")
  sys.exit(cases.finish("test_something"))

`finish` prints the label and the count, and returns the exit code.
"""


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
