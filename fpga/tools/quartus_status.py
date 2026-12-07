#!/usr/bin/env python3
"""Read a Quartus build's state from its logs and reports, without grep.

The hand-written pipelines this replaces were the source of most of the
mistakes during the area work, and each mistake has a cause worth naming:

  * Quartus pads its logs with NUL bytes, so a pattern can be present and
    still not match until the padding is stripped;
  * rows in its reports are indented, so a pattern anchored at the line
    start (`^Error`, `^; Total LABs`) silently matches nothing;
  * an alternation handed to a shell tool unquoted splits differently than
    intended, and `tail -2` can cut away the one line that decided the
    verdict;
  * a log Quartus has not flushed yet reads as "nothing happened" while the
    build is running perfectly well.

This reader strips NULs, searches unanchored on stripped lines, reads whole
files, and distinguishes "no verdict yet" from "failed" and "clean".

Every stage has a default in output_files/: map reads NDS.map.rpt, and the
fitter, assembler and timing reports read their own. A build is therefore
read without flags, and the status lines name the path each one used.

Exit status: 0 clean, 1 errors, 2 no verdict yet, 3 bad usage.
"""
import argparse
import os
import re
import sys

from quartus_log import read

STAGE_NEEDLES = (
    "placement was successful",
    "placement operations ending",
    "routing operations beginning",
    "routing operations ending",
    "Fitter was successful",
    "Fitter was unsuccessful",
    "Assembler was successful",
    "Assembler was unsuccessful",
    "Timing requirements not met",
)


def rows(text):
    return [line.strip() for line in text.splitlines()]


def find(pattern, text, flags=re.I):
    return re.search(pattern, text, flags)


def slacks(text):
    out = {}
    for line in rows(text):
        match = re.search(
            r"Worst-case (setup|hold|recovery|removal|minimum pulse width)"
            r" slack is (-?[\d.]+)", line, re.I)
        if match:
            out[match.group(1).lower()] = match.group(2)
    return out


def error_lines(text):
    out = []
    for line in rows(text):
        low = line.lower()
        if (low.startswith("error")
                or low.startswith("critical warning (188026)")):
            out.append(line)
    return out


class _Parser(argparse.ArgumentParser):
    """Usage errors exit 3: 2 already means "no verdict yet"."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print("%s: error: %s" % (self.prog, message), file=sys.stderr)
        raise SystemExit(3)


def main(argv=None):
    parser = _Parser(description=__doc__,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", default=".",
                        help="project directory (default: .)")
    parser.add_argument("--map-log", default=None,
                        help="map report (default: output_files/NDS.map.rpt)")
    parser.add_argument("--fit-log", default=None)
    parser.add_argument("--asm-log", default=None)
    parser.add_argument("--sta-log", default=None)
    parser.add_argument("--errors", type=int, default=5,
                        help="how many error lines to print")
    args = parser.parse_args(argv)

    outputs = os.path.join(args.dir, "output_files")
    logs = {
        "map": args.map_log or os.path.join(outputs, "NDS.map.rpt"),
        "fit": args.fit_log or os.path.join(outputs, "NDS.fit.rpt"),
        "asm": args.asm_log or os.path.join(outputs, "NDS.asm.rpt"),
        "sta": args.sta_log or os.path.join(outputs, "NDS.sta.rpt"),
    }
    reports = {
        "fit report": os.path.join(outputs, "NDS.fit.rpt"),
        "rbf": os.path.join(outputs, "NDS.rbf"),
    }

    text = {}
    present = {}
    for stage, path in list(logs.items()) + list(reports.items()):
        text[stage], present[stage] = read(path)

    # a failed map, fitter or assembler is a verdict of its own: it is
    # reported even when nothing in the log starts with "Error", and a log
    # that says the flow failed must not be read as clean. Only the fitter
    # and the assembler can call a build clean: an analysis that succeeded
    # is not a verdict, because the flow can still stop after it.
    verdict = None
    for stage in ("map", "fit", "asm"):
        if find(r"was unsuccessful", text.get(stage, "")):
            verdict = "failed"
            break
    if verdict is None:
        fits = r"Fitter was successful\. (\d+) errors, (\d+) warnings"
        asms = r"Assembler was successful\. (\d+) errors, (\d+) warnings"
        for stage, pattern in (("fit", fits), ("asm", asms)):
            if find(pattern, text.get(stage, "")):
                verdict = "clean"

    print("project : %s" % os.path.abspath(args.dir))
    for stage in ("map", "fit", "asm", "sta"):
        path = logs[stage]
        if present[stage]:
            status = "read"
        elif path:
            status = "absent (%s)" % path
        else:
            status = "not given"
        print("%-8s: %s" % (stage, status))

    fit_text = text.get("fit", "")
    stages = [needle for needle in STAGE_NEEDLES
              if find(re.escape(needle), fit_text)]
    print("stages  : %s" % (", ".join(stages) if stages else "none recorded"))

    timing = slacks(text.get("sta", ""))
    if timing:
        order = ("setup", "hold", "recovery", "removal",
                 "minimum pulse width")
        print("slacks  : " + "  ".join(
            "%s %s ns" % (key, timing[key])
            for key in order if key in timing))
    else:
        print("slacks  : none reported")

    fitrpt = text.get("fit report", "")
    labs = find(r"Total LABs:[^;]*;\s*([\d,]+ / [\d,]+)", fitrpt)
    interconnect = find(r"Peak interconnect usage[^;]*;\s*([^;]+);", fitrpt)
    if labs:
        print("LABs    : %s" % labs.group(1))
    if interconnect:
        print("interconn: %s" % interconnect.group(1).strip())

    rbf = reports["rbf"]
    if os.path.exists(rbf):
        print("rbf     : %d bytes" % os.path.getsize(rbf))

    problems = []
    for stage in ("map", "fit", "asm"):
        problems += error_lines(text.get(stage, ""))
    if problems:
        print("errors  : %d" % len(problems))
        for line in problems[:args.errors]:
            print("          " + line[:160])
    else:
        print("errors  : none found")

    if problems or verdict == "failed":
        code = 1
    elif verdict == "clean" and timing:
        code = 0
    else:
        code = 2
    words = {0: "clean", 1: "errors"}
    print("verdict : %s" % words.get(
        code, "no verdict yet (still building, or not started)"))
    return code


if __name__ == "__main__":
    sys.exit(main())
