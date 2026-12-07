#!/usr/bin/env python3
"""Every `$readmemh` in the tree names a file the run can reach.

A simulation starts in `fpga/`, so a path inside `$readmemh` is read
relative to it -- `rtl/cart/save_blank.hex` is how the save benches find
their blank part, and it is why the suite cannot start a simulator
anywhere else. A path that leaves the tree, or is absolute, breaks the
moment a bench runs somewhere the path was not written for, and a missing
file is worse than a missing path: `$readmemh` warns and leaves the array
as it was, so the bench fails later on the data rather than on the read.
This checks the paths before any bench runs.

  python tools/check_readmemh.py             # one verdict for the tree
  python tools/check_readmemh.py --verbose   # every path found

Its cases are `test_check_readmemh.py`.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))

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


def scan(root=ROOT):
    """The tree's paths, the calls that are not literals, and file count."""
    found, loose, files = [], [], 0
    for folder in FOLDERS:
        for dirpath, dirs, names in os.walk(os.path.join(root, folder)):
            dirs.sort()
            for name in sorted(names):
                if not name.endswith(SUFFIXES):
                    continue
                files += 1
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, root).replace("\\", "/")
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
                for literal, line in calls(text):
                    found.append((literal, "%s:%d" % (rel, line)))
                for line in unread(text):
                    loose.append("%s:%d" % (rel, line))
    return found, loose, files


def main():
    verbose = "--verbose" in sys.argv[1:]
    paths, loose, files = scan()
    if verbose:
        for literal, where in paths:
            print("  %-28s %s" % (literal, where))
        for where in loose:
            print("  %-28s %s" % ("(not a string)", where))
    bad = problems(paths)
    for line in bad:
        print("FAIL " + line)
    print("check_readmemh: %d path(s) in %d file(s), %d not read"
          % (len(paths), files, len(loose)))
    print("check_readmemh: %s" % ("FAIL" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
