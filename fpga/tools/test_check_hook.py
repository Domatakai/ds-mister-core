#!/usr/bin/env python3
"""Self-test for the pre-push hook check.

The cases feed `audit()` hook text directly, and ask one throwaway folder
whether it is a checkout, so the machine's own hook is not what is under
test:

  python fpga/tools/test_check_hook.py

One line per case; exits 1 if any of them fails.
"""

import os
import shutil
import sys
import tempfile

import check_hook
import selftest

cases = selftest.Cases()
check = cases.check

GOOD = "#!/bin/sh\nexec python fpga/tools/preflight.py --fast\n"


def main():
    trouble = check_hook.audit(None)
    check("a missing hook is named", "no pre-push hook" in trouble, trouble)
    check("and the install line is offered",
          "pre-push" in check_hook.INSTALL and "preflight" in
          check_hook.INSTALL, check_hook.INSTALL)

    trouble = check_hook.audit("#!/bin/sh\nexec make test\n")
    check("a hook that runs something else is a problem",
          "does not run preflight.py" in trouble, trouble)

    trouble = check_hook.audit("#!/bin/sh\nexec python fpga/tools/"
                              "preflight.py\n")
    check("a hook that skips --fast is a problem",
          "--fast" in trouble and "without" in trouble, trouble)

    check("the documented hook passes", check_hook.audit(GOOD) == "",
          check_hook.audit(GOOD))

    root = tempfile.mkdtemp(prefix="ndshook")
    try:
        check("a folder that is not a checkout has no hook",
              check_hook.hook_path(root) == "", check_hook.hook_path(root))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    return cases.finish("test_check_hook")


if __name__ == "__main__":
    sys.exit(main())
