#!/usr/bin/env python3
"""Cases for `check_readmemh.py`.

The tree case is the one that matters: every `$readmemh` path in `rtl/`,
`tb/` and `sys/` has to be reachable from `fpga/`, and the save benches
depend on `rtl/cart/save_blank.hex` being among them. The rest are the
shapes: a literal is read with its line, a path that leaves the folder is
refused, and a file the build writes is named rather than missed.

  python fpga/tools/test_check_readmemh.py

One line per case; exits 1 if any of them fails.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_readmemh
import selftest

cases = selftest.Cases()
check = cases.check


def main():
    found = check_readmemh.calls(
        'initial $readmemh("rtl/cart/save_blank.hex", mem);\n'
        'x = 1;\n'
        '$readmemh("cfgstr.hex", rom);\n')
    check("a literal path is read with its line",
          found == [("rtl/cart/save_blank.hex", 1), ("cfgstr.hex", 3)],
          found)

    check("a path held in a parameter is not a literal",
          check_readmemh.calls("$readmemh(FILE, mem);\n") == [],
          check_readmemh.calls("$readmemh(FILE, mem);\n"))

    # and it is named rather than passed over: a path that moved into a
    # parameter would otherwise leave the guard reading fewer paths and
    # saying nothing about the difference
    check("a call that is not a literal is named by line",
          check_readmemh.unread("a\n$readmemh(FILE, mem);\n") == [2],
          check_readmemh.unread("a\n$readmemh(FILE, mem);\n"))
    check("a literal is not unread",
          check_readmemh.unread('$readmemh("a.hex", m);\n') == [],
          check_readmemh.unread('$readmemh("a.hex", m);\n'))
    check("the two forms are told apart in one text",
          check_readmemh.unread('$readmemh("a.hex", m);\n'
                                "$readmemh(FILE, n);\n") == [2],
          check_readmemh.unread('$readmemh("a.hex", m);\n'
                                "$readmemh(FILE, n);\n"))

    check("the byte form is read too",
          check_readmemh.calls('$readmemb("a.hex", m);\n')
          == [("a.hex", 1)], check_readmemh.calls('$readmemb("a.hex", m);\n'))

    for path in ("/abs/a.hex", "C:/a.hex", "c:\\a.hex", "../a.hex",
                 "rtl/../a.hex", "..\\a.hex"):
        check("%s leaves the folder" % path, check_readmemh.outside(path),
              path)
    for path in ("rtl/cart/save_blank.hex", "cfgstr.hex", "a/b.hex"):
        check("%s stays in the folder" % path,
              not check_readmemh.outside(path), path)

    # a present file is quiet, an absent one is named with where it is read
    present = check_readmemh.problems(
        [("rtl/cart/save_blank.hex", "rtl/cart/save_spi.sv:108")],
        exists=lambda p: True)
    check("a path that is here is quiet", present == [], present)
    gone = check_readmemh.problems(
        [("rtl/cart/save_blank.hex", "rtl/cart/save_spi.sv:108")],
        exists=lambda p: False)
    check("a path that is not here is named with its line",
          len(gone) == 1 and gone[0].startswith("rtl/cart/save_spi.sv:108"),
          gone)
    check("and the path is in the line", gone and "save_blank" in gone[0],
          gone)

    check("a path the build writes is not reported as missing",
          check_readmemh.problems([("cfgstr.hex", "sys/hps_io.sv:1044")],
                                  exists=lambda p: False) == [],
          check_readmemh.problems([("cfgstr.hex", "sys/hps_io.sv:1044")],
                                  exists=lambda p: False))
    check("every written path says why", all(check_readmemh.WRITTEN.values()),
          check_readmemh.WRITTEN)

    # the real tree: one pass, and the path the save benches need is in it
    paths, loose, files = check_readmemh.scan()
    bad = check_readmemh.problems(paths, exists=os.path.isfile)
    check("every path in the tree is reachable", not bad, bad)
    check("the tree was read", files > 0 and paths, (files, len(paths)))
    check("no call in the tree hides its path", loose == [], loose)
    check("the save benches' blank part is checked",
          any(p == "rtl/cart/save_blank.hex" for p, _ in paths),
          [p for p, _ in paths])

    return cases.finish("test_check_readmemh")


if __name__ == "__main__":
    sys.exit(main())
