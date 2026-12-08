#!/usr/bin/env python3
"""Every `$readmemh` a run reaches names a file the run can reach.

A simulation starts in `fpga/`, so a path inside `$readmemh` is read
relative to it -- `rtl/cart/save_blank.hex` is how the save benches find
their blank part, and it is why the suite cannot start a simulator
anywhere else. A path that leaves the tree, or is absolute, breaks the
moment a bench runs somewhere the path was not written for, and a missing
file is worse than a missing path: `$readmemh` warns and leaves the array
as it was, so the bench fails later on the data rather than on the read.

The files read are the ones a bench compiles or a build lists: the
Simulation snippet `run_benches.py` executes, `files.qip` and `NDS.qsf`,
and the few `ELSEWHERE` names that a checker builds from a prepared copy
or the framework builds from its own list. A source in none of those is
counted as outside the scope and named rather than judged: the sweep is
not the authority on what runs.

  python tools/check_readmemh.py             # one verdict for the tree
  python tools/check_readmemh.py --verbose   # every path found

Its cases are `test_check_readmemh.py`.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import run_benches  # noqa: E402

# The literal form is what can be checked. A path held in a parameter is
# named as unread rather than passed over in silence: a path that moved into
# one would otherwise leave the guard reporting fewer paths and no gap.
CALL = re.compile(r'\$readmem[hb]\s*\(\s*"([^"]*)"')
ANY = re.compile(r"\$readmem[hb]\s*\(")

# A path that is not in the tree on purpose. `sys/hps_io.sv` is the
# framework's config ROM and reads `cfgstr.hex` only when CONF_STR is
# empty; this tree always passes one, so the file is the framework's build
# to write and never a simulation's to find.
WRITTEN = {
    "cfgstr.hex": "read only when CONF_STR is empty; the framework writes it",
}

FOLDERS = ("rtl", "tb", "sys")
SUFFIXES = (".sv", ".v")

# What names a file a run builds: the design's own lists, and any source
# path written inside a checker -- the OSD checker patches `sys/osd.v` and
# compiles a variant, which neither list contains.
LISTS = ("files.qip", "NDS.qsf")
# The suffix has to end where the name does: `sys/ascal.vhd` is VHDL, and a
# loose `\.v` read it as a source `sys/ascal.v` that no build holds.
SOURCE = re.compile(r"(?:rtl|tb|sys)/[A-Za-z0-9_/]+\."
                    r"(?:sv|v)(?![A-Za-z0-9_])")


def calls(text):
    """Each literal path a file reads, with the line it is on."""
    return [(m.group(1), text.count("\n", 0, m.start()) + 1)
            for m in CALL.finditer(text)]


def unread(text):
    """Each `$readmemh` whose first argument is not a string, by line."""
    literal = {m.start() for m in CALL.finditer(text)}
    return [text.count("\n", 0, m.start()) + 1
            for m in ANY.finditer(text) if m.start() not in literal]


def outside(path):
    """True when a path is not relative to the run's own folder."""
    p = path.replace("\\", "/")
    return (p.startswith("/") or re.match(r"^[A-Za-z]:", p) is not None
            or ".." in p.split("/"))


def problems(paths, exists=os.path.isfile):
    """What is wrong with (path, where) pairs; empty means reachable."""
    out, seen = [], set()
    for path, where in paths:
        if path in seen:
            continue
        seen.add(path)
        if outside(path):
            out.append("%s: %s is not under the run's folder"
                       % (where, path))
        elif path in WRITTEN:
            continue
        elif not exists(os.path.join(ROOT, path)):
            out.append("%s: %s is not here" % (where, path))
    return out


def walked(root=ROOT):
    """Every source file under the watched folders, relative to `root`."""
    out = []
    for folder in FOLDERS:
        for dirpath, dirs, names in os.walk(os.path.join(root, folder)):
            dirs.sort()
            for name in sorted(names):
                if name.endswith(SUFFIXES):
                    full = os.path.join(dirpath, name)
                    out.append(os.path.relpath(full, root).replace("\\", "/"))
    return out


def named(text):
    """The source paths a build list or a command line names.

    Only `.sv` and `.v` end a name: a `.vhd` file is a different toolchain
    and is not a build's source, so `sys/ascal.vhd` must not be read as
    the `sys/ascal.v` of a build that never names it.
    """
    return set(SOURCE.findall(text))


# Sources outside the two lists that a build or a run still reaches, and
# why. A checker that builds from a prepared copy names its source in a
# constant rather than in a command, so the fact cannot be read back out
# of the code; declaring it here keeps the scope exact. Scanning every
# checker for paths instead widened the scope with prose: this file names
# `sys/hps_io.sv` to explain its one exception, and `check_benches.py`
# names the IP it excuses.
ELSEWHERE = {
    "sys/hps_io.sv": "the framework's config ROM, built from its own list",
    "sys/osd.v": "check_osd_align compiles a prepared variant of it",
    "tb/tb_osd_align.sv": "check_osd_align compiles a prepared variant",
}


def built(root=ROOT):
    """The sources a bench compiles or a build lists, as `/` paths.

    Three things name a file. The Simulation snippet is exactly what
    `run_benches.py` runs. `files.qip` and `NDS.qsf` are the two lists
    this design is built from. `ELSEWHERE` names the handful a checker
    builds from a prepared copy, or that the framework compiles from a
    list this repository does not have.
    """
    names = set()
    for _, cc, _ in run_benches.steps(os.path.join(root, "README.md")):
        names |= named(cc)
    for rel in LISTS:
        path = os.path.join(root, rel)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                names |= named(handle.read())
    return names | set(ELSEWHERE)


def scan(root=ROOT, scope=None):
    """The paths read, the calls that are not literals, and the counts.

    With `scope`, only the files a build names are read and the rest of
    the tree comes back as skipped, so the run can say how much it left
    out. A scoped file outside the watched folders is read too: a build
    may name a source the sweep would not find by itself.
    """
    tree = walked(root)
    if scope is None:
        names, skipped = tree, []
    else:
        names = [p for p in tree if p in scope]
        names += sorted(p for p in scope
                        if p not in set(tree)
                        and os.path.isfile(os.path.join(root, p)))
        skipped = [p for p in tree if p not in scope]
    found, loose = [], []
    for rel in names:
        with open(os.path.join(root, rel), encoding="utf-8",
                  errors="replace") as handle:
            text = handle.read()
        for literal, line in calls(text):
            found.append((literal, "%s:%d" % (rel, line)))
        for line in unread(text):
            loose.append("%s:%d" % (rel, line))
    return found, loose, len(names), skipped


def main():
    verbose = "--verbose" in sys.argv[1:]
    paths, loose, files, skipped = scan(scope=built())
    if verbose:
        for literal, where in paths:
            print("  %-28s %s" % (literal, where))
        for where in loose:
            print("  %-28s %s" % ("(not a string)", where))
        for rel in skipped:
            print("  %-28s %s" % ("(outside a build)", rel))
    bad = problems(paths)
    for line in bad:
        print("FAIL " + line)
    print("check_readmemh: %d path(s) in %d built file(s), %d not read,"
          " %d outside a build"
          % (len(paths), files, len(loose), len(skipped)))
    print("check_readmemh: %s" % ("FAIL" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
