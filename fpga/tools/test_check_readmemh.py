#!/usr/bin/env python3
"""Cases for `check_readmemh.py`.

The tree case is the one that matters: every `$readmemh` path in a file
a bench compiles or a build lists has to be reachable from `fpga/`, and
the save benches depend on `rtl/cart/save_blank.hex` being among them.
The rest are the shapes: a literal is read with its line, a path that
leaves the folder is refused, a file the build writes is named rather
than missed, and a file no build names is counted out of the scope
instead of being judged.

  python fpga/tools/test_check_readmemh.py

One line per case; exits 1 if any of them fails.
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_readmemh
import selftest

cases = selftest.Cases()
check = cases.check


# a VHDL file is not a source this tree builds: a loose `\.v` read
# `sys/ascal.vhd` as `sys/ascal.v`, a file no build holds
check("a .vhd file is not read as a .v source",
      check_readmemh.named("ghdl sys/ascal.vhd tb/tb_ascal_stage.vhd")
      == set(), check_readmemh.named("ghdl sys/ascal.vhd"))
check("a source is still named where its name ends",
      check_readmemh.named("iverilog rtl/a.sv tb/tb_x.v")
      == {"rtl/a.sv", "tb/tb_x.v"},
      check_readmemh.named("iverilog rtl/a.sv tb/tb_x.v"))


def scope_cases():
    """A tree where one file is in the build and one is not."""
    root = tempfile.mkdtemp(prefix="readmemh")
    try:
        os.makedirs(os.path.join(root, "rtl"))
        for name in ("in.sv", "out.sv"):
            with open(os.path.join(root, "rtl", name), "w",
                      encoding="utf-8") as handle:
                handle.write('$readmemh("gone.hex", mem);\n')
        paths, loose, files, skipped = check_readmemh.scan(
            root=root, scope={"rtl/in.sv"})
        check("a scoped scan reads the file a build names",
              files == 1 and [p for p, _ in paths] == ["gone.hex"],
              (files, paths))
        check("and names the file it did not read",
              skipped == ["rtl/out.sv"], skipped)
        check("the skipped file's path is not judged",
              len(paths) == 1 and loose == [], loose)
    finally:
        shutil.rmtree(root, ignore_errors=True)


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

    # the sweep finds the watched folders and writes them the way a build
    # does, so a path in the scope and a path in the tree compare equal
    tree = check_readmemh.walked()
    check("a walked path has forward slashes",
          all("\\" not in p for p in tree), tree)
    check("and every watched folder is in it",
          all(any(p.startswith(f + "/") for p in tree)
              for f in check_readmemh.FOLDERS), check_readmemh.FOLDERS)

    # the scope is what a run builds: a bench's source, and a source the
    # design lists but no bench compiles
    names = check_readmemh.built()
    check("the scope holds a bench's source",
          "rtl/cart/save_spi.sv" in names, "")
    check("and a source only the build lists",
          "sys/hps_io.sv" in names, "")
    check("and a source a checker builds from a prepared copy",
          "sys/osd.v" in names, "")

    # the scope is the three lists and the declaration, not any path a
    # checker happens to write down: prose used to widen it
    check("a path named only in prose is not in the scope",
          "rtl/pll.v" not in names, "rtl/pll.v" in names)
    check("every declared source is here",
          all(os.path.isfile(os.path.join(check_readmemh.ROOT, p))
              for p in check_readmemh.ELSEWHERE),
          [p for p in check_readmemh.ELSEWHERE
           if not os.path.isfile(os.path.join(check_readmemh.ROOT, p))])
    check("every declared source says why",
          all(check_readmemh.ELSEWHERE.values()), check_readmemh.ELSEWHERE)

    # a declaration that a list has since taken over is stale, and saying
    # so is what keeps the table from quietly growing
    listed = check_readmemh.named(open(os.path.join(
        check_readmemh.ROOT, "files.qip"), encoding="utf-8").read())
    for _name, cc, _run in check_readmemh.run_benches.steps(
            os.path.join(check_readmemh.ROOT, "README.md")):
        listed |= check_readmemh.named(cc)
    stale = sorted(set(check_readmemh.ELSEWHERE) & listed)
    check("a declared source is not already in the snippet or the build",
          not stale, stale)

    scope_cases()

    # the real tree: one pass, and the path the save benches need is in it
    paths, loose, files, skipped = check_readmemh.scan(
        scope=check_readmemh.built())
    bad = check_readmemh.problems(paths, exists=os.path.isfile)
    check("every path in a built file is reachable", not bad, bad)
    check("the built files were read", files > 0 and paths, (files,
                                                             len(paths)))
    check("no call in a built file hides its path", loose == [], loose)
    check("the files outside the build are counted, not judged",
          len(skipped) > 0 and len(skipped) < len(tree), len(skipped))
    check("the save benches' blank part is checked",
          any(p == "rtl/cart/save_blank.hex" for p, _ in paths),
          [p for p, _ in paths])

    return cases.finish("test_check_readmemh")


if __name__ == "__main__":
    sys.exit(main())
