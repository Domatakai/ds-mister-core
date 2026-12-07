#!/usr/bin/env python3
"""Run the benches exactly as the README documents them, with a memory guard.

The README's *Simulation* section is the single source of truth: its shell
snippet compiles and runs every bench. This script extracts that snippet and
runs each bench's compile and simulation as its own step, reporting one line
per bench from the verdicts the benches print ("TB <name> PASS" /
"tb_<name>: PASS").

Each step is watched by tools/bench_guard.py, which kills it if available
memory falls below --min-free or it outlives --max-seconds. That matters on a
small machine: a runaway bench once committed 28 GB here, and Windows answers
commit exhaustion with a freeze and a bugcheck instead of an allocation
failure, so an unguarded run takes the whole session with it.

Every step writes its own log under %TEMP%/benchlogs (or /tmp/benchlogs), which
keeps a `$display` loop out of this process's memory. A simulation's `.vcd`
dump is moved into %TEMP%/benchlogs/vcd as soon as its step ends: the dumpers
name the file without a directory, and the save benches need to run where
`save_spi.sv` can reach `rtl/cart/save_blank.hex`, so the working directory
cannot move and the file has to.

  python tools/run_benches.py                 # everything
  python tools/run_benches.py --only tb_spu   # one bench
  python tools/run_benches.py --min-free 400  # tighter/looser guard
  python tools/run_benches.py --measure       # print each step's seconds

A cap is not picked: `--measure` prints `time <step> <seconds>` for a run
of the suite, `bench_times.txt` is that output on this host, and a step's
cap has to leave twice its recorded time. Refresh the file when a bench
changes, and the cases fail if a cap and the record disagree.
"""
import argparse
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_guard  # noqa: E402
import readme_quotes  # noqa: E402


def snippet(text):
    sec = text[text.index("### Simulation"):]
    m = re.search(r"```(?:bash|sh)?\n(.*?)```", sec, re.S)
    if not m:
        raise SystemExit("no shell snippet found under '### Simulation'")
    return m.group(1)


def commands(text):
    """The snippet's commands, with backslash continuations joined."""
    joined, buf = [], ""
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.endswith("\\"):
            buf += s[:-1].strip() + " "
            continue
        joined.append((buf + s).strip())
        buf = ""
    if buf:
        joined.append(buf.strip())
    return [c for c in joined
            if c and not c.startswith("#") and c != "cd fpga"]


def steps(readme):
    """Split the snippet into (name, compile command, run command) triples."""
    sh = snippet(open(readme, encoding="utf-8").read().replace("\r\n", "\n"))
    out, cur = [], None
    for s in commands(sh):
        if s.startswith("iverilog "):
            cur = {"cc": s, "run": None}
        elif s.startswith("vvp ") and cur is not None:
            cur["run"] = s
            out.append(cur)
            cur = None
        elif s.startswith(("python tools/check_", "python tools/test_")):
            # a checker or a guard's own test: one command, its own verdict
            out.append({"cc": s, "run": None})
    named, seen = [], {}
    for n, st in enumerate(out, 1):
        m = re.search(r"-o\s+(\S+)", st["cc"])
        if m:
            name = os.path.basename(m.group(1))
        elif st["cc"].startswith("python "):
            name = os.path.basename(st["cc"].split()[1]).replace(".py", "")
        else:
            name = "bench%02d" % n
        # three check_ascal_stage steps differ only by their flags, so the
        # later ones are numbered: the times record is one line per step
        count = seen.get(name, 0) + 1
        seen[name] = count
        if count > 1:
            name = "%s#%d" % (name, count)
        named.append((name, st["cc"], st["run"]))
    return named


DEFAULT_SECONDS = 300     # what a bench is expected to take

# A step may take four times that: twenty minutes, twice the longest cap
# the record holds, and a step that wants more is not a bench. The ceiling
# is derived so that raising the default raises it too, and the suite's own
# cases check it against the snippet.
MAX_CAP = 4 * DEFAULT_SECONDS


HEADROOM = 2          # a cap leaves twice the time the step measured
TIMES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "bench_times.txt")


def record(rows):
    """The text of `bench_times.txt` for (name, seconds) pairs."""
    head = ("# Seconds per step, from `python tools/run_benches.py --measure`"
            " on this\n# host, written back by --write-times. A step's cap is"
            " twice its number\n# here, rounded up to the next minute. The"
            " cases hold every cap to\n# this record.\n")
    return head + "".join("%-22s %6.1f\n" % row for row in rows)


def measured(path=TIMES):
    """The seconds each step took, recorded by `--measure` on this host.

    A cap is a measurement, not a preference: it is twice the recorded
    run. `--measure` prints the lines, and this reads them back so that
    the cases can hold every cap to the record.
    """
    times = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            name, secs = line.split()
            times[name] = float(secs)
    return times


def cap_of(command):
    """A step's own time cap, from a `# cap N` comment on its line.

    The cap has to fit the step's work: the longest one here measured five
    minutes, and twice that is its cap. It is read from the line the step
    is written on, so the number sits beside the command it applies to. A
    cap past `MAX_CAP` is refused rather than
    honoured: a typo like `# cap 60000` would hold the suite for most of a
    day, and a step that really needs that long is not a bench.
    """
    found = re.search(r"#\s*cap\s+(\d+)\b", command)
    if not found:
        return None
    cap = int(found.group(1))
    if cap < 1:
        raise SystemExit("run_benches: '# cap %d' is not a time" % cap)
    if cap > MAX_CAP:
        raise SystemExit("run_benches: '# cap %d' is longer than the %d s"
                         " a step may take" % (cap, MAX_CAP))
    return cap


def check_caps(named):
    """Read every step's own cap before any bench runs.

    `cap_of` is the parse and the ceiling; asking it about all the steps up
    front means a typo in a step that `--only` would have skipped still
    stops the run in milliseconds, rather than after the benches written
    ahead of it, or not at all.
    """
    for _name, cc, _run in named:
        cap_of(cc)


# A bench prints its own banner (`TB SPU PASS`), a guard prints
# `test_x: PASS`, and that may carry a count. The three shapes are read
# together: a previous edit replaced the list with the last pattern's
# matches, so every bench banner went unread and 33 steps that passed their
# own benches were counted as failures.
# The banner form allows text after the verdict (`TB FLASH SAVE FAIL (1
# errors)`), which a count-typed bench prints; anchored at the end it read
# as no verdict at all, so a failed banner next to a passing one went
# unnoticed.
VERDICTS = (
    r"^\s*TB\s+(\S+).*?\b(PASS|FAIL)\b",
    r"^\s*(tb_\S+?):\s*(PASS|FAIL)",
    r"^\s*([A-Za-z0-9_.\-]+):\s*(PASS|FAIL)(?:\s*\(.*\))?\s*$",
)


def verdicts(text):
    """Each verdict a step printed, in the order it printed them.

    One pass over the lines, so the list ends with the step's last word
    rather than with the last match of the last pattern.
    """
    found = []
    for line in text.splitlines():
        for pattern in VERDICTS:
            m = re.match(pattern, line)
            if m:
                pair = (m.group(1), m.group(2))
                if pair not in found:
                    found.append(pair)
                break
    return found


def accepted(vs):
    """True when a step's verdicts end in PASS and none of them failed.

    The last one is the step's own word: an earlier banner from a helper
    or a first bench does not stand in for the verdict that ends the log.
    """
    return bool(vs) and vs[-1][1] == "PASS" \
        and all(v == "PASS" for _, v in vs)


def move_dumps(folder, into):
    """Move every `.vcd` in `folder` into `into`; how many moved.

    A `$dumpfile` names its file without a directory, so it lands in the
    working directory. The simulation cannot be started elsewhere -- the
    save benches reach `rtl/cart/save_blank.hex` by that same relative
    path -- so the dump is taken out of the tree once the step is done.
    """
    moved = 0
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".vcd"):
            continue
        target = os.path.join(into, name)
        if os.path.exists(target):
            os.remove(target)
        shutil.move(os.path.join(folder, name), target)
        moved += 1
    return moved


def stale(run, text, quotes):
    """README's quoted verdict for a bench, when its log no longer prints it.

    The transcript is where each bench's verdict and check count are
    written down, so a renamed bench or a stale count is caught by the run
    that produced the log rather than by a reader comparing two files.
    """
    if not run:
        return ""
    return readme_quotes.missing(run, [l.strip() for l in text.splitlines()],
                                 quotes)


def parser():
    """The command line, built where its default can be checked."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="substring of a step name")
    ap.add_argument("--min-free", type=int, default=0,
                    help="optional physical floor (MB); 0 = commit only")
    ap.add_argument("--min-commit", type=int, default=600,
                    help="kill a step below this commit headroom (MB)")
    ap.add_argument("--max-seconds", type=int, default=DEFAULT_SECONDS,
                    help="per-step cap; a step may say '# cap N' to raise it")
    ap.add_argument("--verbose", action="store_true", help="print every log")
    ap.add_argument("--measure", action="store_true",
                    help="print each step's seconds for bench_times.txt")
    ap.add_argument("--write-times", action="store_true",
                    help="write bench_times.txt from this run")
    return ap


def main():
    a = parser().parse_args()
    if a.write_times and a.only:
        # a record of one bench would delete every other step's number, and
        # the cases would then have no cap to hold to it
        raise SystemExit("run_benches: --write-times needs the whole suite")

    logs = os.path.join(tempfile.gettempdir(), "benchlogs")
    os.makedirs(logs, exist_ok=True)
    dumps = os.path.join(logs, "vcd")
    os.makedirs(dumps, exist_ok=True)

    named = steps("README.md")
    check_caps(named)
    quotes = readme_quotes.quoted(readme_quotes.snippet())
    total, failed, passed = 0, 0, 0
    timing = []
    for name, cc, run in named:
        if a.only and a.only not in name:
            continue
        total += 1
        own = cap_of(cc)
        limit = a.max_seconds if own is None else own
        c = bench_guard.run(cc, os.path.join(logs, name + ".cc.log"),
                            a.min_free, limit, min_commit_mb=a.min_commit)
        r = None
        if c.ok and run:
            # the cap belongs to the step, not to each of its commands
            left = max(1, int(limit - c.seconds))
            r = bench_guard.run(run, os.path.join(logs, name + ".run.log"),
                                a.min_free, left, min_commit_mb=a.min_commit)
        text = ""
        for f in (os.path.join(logs, name + ".cc.log"),
                  os.path.join(logs, name + ".run.log")):
            if os.path.exists(f):
                text += open(f, encoding="utf-8", errors="replace").read()

        moved = move_dumps(os.getcwd(), dumps)
        vs = verdicts(text)
        said = stale(run, text, quotes)
        good = (c.ok and (r is None or r.ok) and accepted(vs) and not said)
        if good:
            passed += 1
            status = "ok  "
        else:
            failed += 1
            status = "FAIL"

        cost = (c.line() if r is None else
                "compile %s | run %s" % (c.line(), r.line()))
        print("%s %-22s %s" % (status, name, cost))
        if a.measure or a.write_times:
            secs = c.seconds + (r.seconds if r is not None else 0)
            print("time %-22s %7.1f" % (name, secs))
            if a.write_times:
                timing.append((name, secs))
        for vname, v in vs:
            print("     %s %s" % (vname, v))
        if said:
            print("     " + said)
        if moved:
            print("     moved %d dump(s) to %s" % (moved, dumps))
        if status != "ok  " or a.verbose:
            tail = [l for l in text.splitlines()
                    if l.startswith(("FAIL", "error", "Error"))][:6]
            for l in tail:
                print("     " + l.strip())
            if not text:
                print("     (no output; see %s)" % logs)
        sys.stdout.flush()

    print("\n%d step(s), %d passed, %d failed" % (total, passed, failed))
    if a.write_times:
        with open(TIMES, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(record(timing))
        print("times written: %d step(s) to %s" % (len(timing), TIMES))
    return 0 if failed == 0 and total else 1


if __name__ == "__main__":
    sys.exit(main())
