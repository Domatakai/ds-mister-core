#!/usr/bin/env python3
"""The suite's per-step time cap has to be read from the right place.

A cap that fits one long bench is five times what a hung bench needs, so it
belongs to a step rather than to the run. These cases pin the parse: a cap
on the line, no cap, a word that only looks like one, and the real snippet
still giving the OSD bench its own number.

  python fpga/tools/test_run_benches.py

One line per case; exits 1 if any of them fails. Nothing is run.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_benches

failures = []
count = 0


def check(name, good, detail=""):
    global count
    count += 1
    print("%-58s %s" % (name, "ok" if good else "FAIL"))
    if not good:
        failures.append((name, detail))


def main():
    check("a line without a cap has none",
          run_benches.cap_of("python tools/check_memmap.py") is None,
          run_benches.cap_of("python tools/check_memmap.py"))

    check("a cap after a comment is read",
          run_benches.cap_of("python tools/check_osd_align.py  # cap 600")
          == 600,
          run_benches.cap_of("python tools/check_osd_align.py  # cap 600"))

    check("a cap with no space is read",
          run_benches.cap_of("iverilog -o x a.sv b.sv  #cap 45") == 45,
          run_benches.cap_of("iverilog -o x a.sv b.sv  #cap 45"))

    check("a word that starts with cap is not a cap",
          run_benches.cap_of("python tools/x.py  # caption 600") is None,
          run_benches.cap_of("python tools/x.py  # caption 600"))

    check("a cap that is not a number is not a cap",
          run_benches.cap_of("python tools/x.py  # cap soon") is None,
          run_benches.cap_of("python tools/x.py  # cap soon"))

    check("a cap at the ceiling is allowed",
          run_benches.cap_of("python tools/x.py  # cap %d"
                             % run_benches.MAX_CAP)
          == run_benches.MAX_CAP, run_benches.MAX_CAP)

    # a typo must stop the suite rather than hold it: 60000 s is most of a
    # day, and no bench is that long
    refused = False
    try:
        run_benches.cap_of("python tools/x.py  # cap %d"
                           % (run_benches.MAX_CAP + 1))
    except SystemExit:
        refused = True
    check("a cap past the ceiling is refused", refused, run_benches.MAX_CAP)

    zero = False
    try:
        run_benches.cap_of("python tools/x.py  # cap 0")
    except SystemExit:
        zero = True
    check("a zero cap is refused, not read as the default", zero)

    # every step's cap is read before the first bench: a typo in a step
    # `--only` would skip must still stop the run
    steps = [("tb_a", "iverilog -o /tmp/tb_a tb/tb_a.sv rtl/a.sv",
              "vvp /tmp/tb_a"),
             ("tb_b", "iverilog -o /tmp/tb_b tb/tb_b.sv rtl/b.sv  # cap 9999",
              "vvp /tmp/tb_b")]
    late = False
    try:
        run_benches.check_caps(steps)
    except SystemExit:
        late = True
    check("a bad cap on a later step is refused up front", late)
    run_benches.check_caps([steps[0]])
    check("a clean step list passes the up-front read", True)

    # the snippet is the record: the OSD step keeps the number it needs
    osd = [(name, cc) for name, cc, _ in
           run_benches.steps(os.path.join(HERE, "..", "README.md"))
           if name == "check_osd_align"]
    check("the snippet has one OSD step", len(osd) == 1, osd)
    check("and it carries its own cap",
          len(osd) == 1 and run_benches.cap_of(osd[0][1]) == 600, osd)

    if failures:
        for name, detail in failures:
            print("FAIL %s: %r" % (name, detail))
        print("\ntest_run_benches: FAIL")
        return 1
    print("\ntest_run_benches: PASS (%d cases)" % count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
