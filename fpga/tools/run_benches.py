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

  python tools/run_benches.py                   # everything
  python tools/run_benches.py --only tb_spu     # one bench (repeatable)
  python tools/run_benches.py --min-free 400    # tighter/looser guard
  python tools/run_benches.py --measure         # each step's seconds
  python tools/run_benches.py --write-times     # and refresh the record
  python tools/run_benches.py --write-caps      # the caps it asks for
  python tools/run_benches.py --check-caps      # and whether they agree
  python tools/run_benches.py --restamp         # stamp the last samples
  python tools/run_benches.py --only tb_sc --write-times  # just tb_sc

A cap is not picked: `--measure` prints `time <step> <seconds>` for a run
of the suite, and `--write-times` writes those numbers to
`bench_times.txt` keyed by the command each step runs, so adding or
moving a step in the snippet cannot hand its number to another. A cap has
to leave twice its recorded time, and the cases fail when a cap and the
record disagree. `--only <name> --write-times` refreshes just the rows
it ran, each with the day it was measured, and a normal run prints
`drift` under a step that is well off its record -- but only once the
run before it agrees, since one slow run is contention. A step off only
once is counted in a closing line rather than left silent. A run
narrowed with `--only` names the steps its substrings matched before it
starts, since
one substring can match several, and a step killed by its own cap says
`SLOW` rather than `FAIL`: it did not finish, but nothing in it failed.
`--write-caps` writes the `# cap N` the record asks for into the
snippet, so a refresh and the caps it implies are one command.
"""
import argparse
import datetime
import hashlib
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


def matched(named, only):
    """The steps an `--only` run runs, in the snippet's own order.

    `--only` is a substring, and one substring can name more than one
    step: `--only tb_sc` also runs `tb_sclk`. A partial refresh writes
    every row it ran, so the run says which steps it matched before the
    first compile rather than after the record has moved.
    """
    return [name for name, _, _ in named
            if any(pick in name for pick in only)]


DEFAULT_SECONDS = 300     # what a bench is expected to take

# A step may take twelve times that: an hour, which covers a step that
# runs the whole suite -- 41 min 22 s on the last full pass -- and still
# keeps a typo like `# cap 60000` out. Four times that was 1200 s, less
# than a full pass, and the ceiling is derived so that raising the default
# raises it too.
MAX_CAP = 12 * DEFAULT_SECONDS


HEADROOM = 2          # a cap leaves twice the time the step measured
TIMES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "bench_times.txt")


def record(rows):
    """The text of `bench_times.txt` for (seconds, day, key) rows.

    Each row carries the day it was measured. A single date in the
    header could not survive a partial refresh: it moved every time one
    row did, so 72 numbers taken last week claimed this morning.
    """
    head = ("# Seconds per step, keyed by the command that runs it: the\n"
            "# `vvp` line, or the checker's own command. From\n"
            "# `python tools/run_benches.py --measure` on this host, "
            "written\n# back by --write-times. Each row carries the day "
            "it was\n# measured, so a partial refresh dates only what it "
            "ran. A\n# step's cap is twice its number here, rounded up to "
            "the next\n# minute, and the cases hold every cap to this "
            "record.\n")
    return head + "".join("%7.1f  %s  %s\n" % row for row in rows)


def key_of(command):
    """The record's key for a step: the command that runs it.

    A key is a command, not a position. `check_ascal_stage#2` meant the
    second step with that script, so inserting a step above it renamed
    it and the next record put an old time on new work. A command cannot
    drift that way. A trailing `# cap N` comment is not part of it: the
    cap comes from the record, so a key that carried the cap would change
    whenever the cap did.
    """
    return " ".join(re.sub(r"\s+#.*$", "", command).split())


def rows(path=TIMES):
    """The record's rows: (seconds, the day measured, the command key)."""
    out = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            secs, day, key = line.split(None, 2)
            out.append((float(secs), day, key.strip()))
    return out


def measured(path=None):
    """The seconds each step took, by the key of the command it ran.

    A cap is a measurement, not a preference: it is twice the recorded
    run. `--measure` prints the lines, and this reads them back so that
    the cases can hold every cap to the record. The path is read when
    the call is made, not when this is defined, so a run that writes a
    record elsewhere reads that one back.
    """
    return {key: secs for secs, _day, key in rows(path or TIMES)}


def aged(day, today=None):
    """How old a row is: '2026-12-04 (3 day(s) ago)', or ''.

    A drift line is only actionable if a reader knows the age of the
    number it disagrees with: today's measurement makes a change, last
    week's may be the machine.
    """
    if not day:
        return ""
    try:
        then = datetime.date.fromisoformat(day)
    except ValueError:
        return ""
    today = today or datetime.date.today()
    return "%s (%d day(s) ago)" % (day, (today - then).days)


DRIFT = 0.25          # a step this far off its record is worth a line
DRIFT_FLOOR = 5.0     # ... and this many seconds, so tiny steps stay quiet


def outside(secs, was):
    """True when a measurement is past the band a drift line uses.

    More than a quarter and more than a few seconds: below that is the
    noise of a shared machine, above it is a step that moved. A missing
    measurement on either side is not a move: there is nothing to be off.
    """
    if secs is None or was is None:
        return False
    moved = abs(secs - was)
    return moved >= DRIFT_FLOOR and moved > DRIFT * was


def drift(name, secs, was, day=None, before=None):
    """A line when a run is far off its recorded time, '' when it is near.

    The record is one measurement from an earlier run on a shared
    machine, and this host measured one bench at 13.4 s and 19.2 s ten
    minutes apart without anything changing. So one run outside the band
    is not a move: the record is called stale only when this run and the
    one before it are both outside it, and a contention spike prints
    nothing. The row's own day is named when it has one, because an old
    number and a fresh one are different things to chase.
    """
    if not outside(secs, was) or not outside(before, was):
        return ""
    when = aged(day)
    return "drift %s: %.1f s recorded%s, %.1f s now after %.1f s" % (
        name, was, " on " + when if when else "", secs, before)


LAST = os.path.join(tempfile.gettempdir(), "benchlogs", "last_times.txt")
SAMPLE_DAYS = 7       # a sample older than this is not the run before
NAMED = 12            # dropped rows named under the count, then a count


def dropped(kept, gone):
    """The lines a run prints about the samples it could not keep.

    The count names the reasons, and the rows under it say which bench
    lost its second sample; past `NAMED` the rest are only counted,
    because a first migration can drop all seventy-four at once.
    """
    if not gone:
        return []
    reasons = {}
    for _key, why in gone:
        reasons[why] = reasons.get(why, 0) + 1
    lines = ["samples: %d kept, %d dropped (%s)" % (
        kept, len(gone),
        ", ".join("%d %s" % (count, why)
                  for why, count in sorted(reasons.items())))]
    for key, why in gone[:NAMED]:
        lines.append("     %s (%s)" % (key, why))
    if len(gone) > NAMED:
        lines.append("     and %d more" % (len(gone) - NAMED))
    return lines
# tools no step runs: a helper a reader calls by hand, or a generator
# whose output is already counted as RTL, cannot move a step's time, and
# counting one would reset every sample for a change no bench can feel
# Scripts a reader runs or a step calls, not steps of their own: naming
# one here leaves it out of the digest, so each carries the reason a
# change to it cannot move a step's time. A helper added without one
# fails its case rather than quietly resetting every sample.
HELPERS = {
    "confstr_len.py": "measures the strnlen constant the firmware uses",
    "gen_arm9_programs.py": "writes the ARM9 programs a bench loads",
    "gen_clk_program.py": "writes the clock program a bench steps through",
    "gen_cp15_program.py": "writes the CP15 program the cache bench runs",
    "gen_fw_default.py": "writes the firmware words a bench starts from",
    "gen_save_blank.py": "writes the blank save the save bench mounts",
    "gen_spu_vectors.py": "writes the sound vectors the SPU bench compares",
    "gen_tcm_program.py": "writes the TCM program the memory bench runs",
    "memreport.py": "prints where memory went when a build is stopped",
    "osd_align_model.py": "models the OSD height and ladder the checker holds",
    "quartus_log.py": "reads a Quartus log's timing and area lines",
}

# Modules the steps import rather than steps of their own: counted, since
# a change to one can move what a step does, but not named as a helper.
# Each says what it does for a step, and one added without a reason fails
# its case, so the list cannot grow by guess.
SUPPORT = {
    "bench_guard.py": "runs each step and kills it past its cap",
    "bump_build_id.py": "stamps the build id a step reads",
    "doc_report_check.py": "compares the report a step writes",
    "preflight.py": "runs the steps this digest describes",
    "quartus_status.py": "reads the Quartus fit the area step checks",
    "readme_quotes.py": "holds each quote to the log its step wrote",
    "selftest.py": "counts and prints the cases a test file ran",
}


def tree(base=None):
    """A short digest of what a run measured: the snippet and the sources.

    A commit names a pointer, not a tree: the gate that measures a full
    pass usually runs before its own commit, so every sample it writes
    would be foreign to the next run. Hashing the files that decide a
    bench's time -- the Simulation snippet, the sources under `rtl/`,
    `tb/` and `sys/`, and the checkers under `tools/` -- makes an amend,
    a rebase and a run before committing all describe the same code,
    which is what the sample is about. Under `tools/` only the scripts a
    step can run are counted: a case file, a helper a reader calls by
    hand and the record are left out, because none of them can move a
    step's time and counting them would reset every sample for a change
    no bench can feel.
    """
    base = base or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    digest = hashlib.sha1()
    with open(os.path.join(base, "README.md"), encoding="utf-8",
              errors="replace") as handle:
        block = snippet(handle.read().replace("\r\n", "\n"))
    digest.update(block.encode("utf-8"))
    for folder in ("rtl", "tb", "sys", "tools"):
        for dirpath, dirs, names in os.walk(os.path.join(base, folder)):
            dirs[:] = sorted(name for name in dirs if name != "__pycache__")
            for name in sorted(names):
                if folder == "tools" and (
                        not name.endswith(".py") or name.startswith("test_")
                        or name in HELPERS):
                    continue
                full = os.path.join(dirpath, name)
                digest.update(os.path.relpath(full, base)
                              .replace("\\", "/").encode("utf-8"))
                with open(full, "rb") as handle:
                    digest.update(handle.read())
    return digest.hexdigest()[:12]


def fresh(day, today=None):
    """True when a sample's day can still stand as the run before.

    The two-sample rule compares a run with the run before it, and a
    sample from last month is a different machine. A week covers a bench
    measured weekly; a sample older than that cannot vouch for the run
    after it, so it is dropped rather than counted.
    """
    if not day:
        return False
    try:
        then = datetime.date.fromisoformat(day)
    except ValueError:
        return False
    today = today or datetime.date.today()
    return (today - then).days <= SAMPLE_DAYS


def samples(path=LAST):
    """Every row of the sample file this version can read, in file order.

    A missing file only means the next run is the first sample, and a
    line that does not read as one -- an older file with no day on it --
    is dropped without a word: guessing at it would be worse than not
    having it. Whether the stamp is one this version can compare is not
    asked here; `latest()` asks, and `keep()` counts what it leaves out.
    """
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                secs, day, where, key = line.split(None, 3)
                # the day and the tree are what make the line a sample:
                # `13.0  vvp /tmp/tb_spu` would otherwise read "vvp" as
                # its day, and `13.0  -  vvp  x` as "vvp" its tree
                datetime.date.fromisoformat(day)
                secs = float(secs)
            except ValueError:
                continue
            out.append((secs, day, where, key.strip()))
    return out


def stamped(where):
    """Whether a stamp is a tree digest this version can compare.

    Rows written before the stamp was a digest carry a commit instead,
    and a commit can never equal a tree: carrying one would mean that
    step reports `another tree` on every drift, which is the same as
    having no sample, only noisier. `-` is a tree that could not say
    which it was, and is taken at its word.
    """
    return where == "-" or re.fullmatch(r"[0-9a-f]{12}", where) is not None


def latest(path=LAST):
    """The seconds, day and tree each step took on its most recent run.

    A drift line needs two samples and the record holds one, so the last
    measurement is kept beside the bench logs: this machine's scratch
    state, not the tree's. A row whose stamp is a commit rather than a
    digest is not read at all, so it can neither confirm nor deny a move.
    """
    out = {}
    for secs, day, where, key in samples(path):
        if stamped(where):
            out[key] = (secs, day, where)
    return out


def save(rows, path=LAST):
    """Write the sample file: (seconds, day, tree, key) rows, by key."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# seconds per step on its most recent run, with the\n"
                     "# day and tree it was measured on: the drift line's\n"
                     "# second sample, which a week is as old as and\n"
                     "# which only speaks for its own tree\n")
        for secs, when, was, key in sorted(rows, key=lambda row: row[3]):
            handle.write("%7.1f  %s  %s  %s\n" % (secs, when, was, key))


def keep(timing, day, stamp, path=LAST):
    """Add this run's seconds, dated and stamped, to the last ones.

    A partial run updates only the steps it ran: overwriting the file
    with one bench's number would make every other step's next run its
    first sample again. A sample older than `SAMPLE_DAYS` is dropped as
    the file is written: it can neither confirm nor deny a move, and to
    keep it would be to keep a number this machine cannot stand behind.
    A row whose stamp is not a digest is dropped as well, so one partial
    run leaves the file in one format instead of two. What went is
    counted by reason and handed back, so a run that loses samples can
    say so rather than shrinking the file quietly.
    """
    seen, gone = {}, []
    for _secs, when, was, key in samples(path):
        if key in timing:
            continue          # this run measured it, so its old row is moot
        why = "" if fresh(when) else "older than a week"
        if not why and not stamped(was):
            why = "stamped with a commit"
        if why:
            gone.append((key, why))
        else:
            seen[key] = (_secs, when, was)
    for key, secs in timing.items():
        seen[key] = (secs, day, stamp)
    save([(secs, when, was, key)
          for key, (secs, when, was) in seen.items()], path)
    return len(seen), gone


def restamp(path=LAST, stamp=None, today=None):
    """Stamp every fresh sample with this tree, keeping its number and day.

    A change under `tools/` moves the digest without changing a bench, so
    the next run cannot confirm a drift it should have seen. That is a
    claim about the bench, not about the clock: the rows it moves are
    counted, and a sample too old or stamped with a commit is dropped as
    a run would drop it rather than carried under a new name.
    """
    today = today or datetime.date.today()
    stamp = stamp or tree()
    rows, gone, froms = [], [], set()
    for secs, day, was, key in samples(path):
        why = "" if fresh(day, today) else "older than a week"
        if not why and not stamped(was):
            why = "stamped with a commit"
        if why:
            gone.append((key, why))
        else:
            rows.append((secs, day, stamp, key))
            froms.add(was)
    save(rows, path)
    return len(rows), gone, sorted(froms)


def restamp_now(path=LAST):
    """The `--restamp` command: how many rows moved, and which were lost."""
    kept, gone, was = restamp(path)
    print("restamped: %d sample(s) to %s%s"
          % (kept, tree(), " from " + ", ".join(was) if was else ""))
    for line in dropped(kept, gone):
        print(line)
    return 0


def confirm(seen, today, stamp):
    """Why a sample cannot confirm a move: '', or the reason it cannot.

    The closing line names a step off its record only once, and this is
    what it is waiting for. A sample that is missing, a week old, or from
    another tree is not the run before this one; the reason is carried so
    the line says which, rather than leaving a reader to guess.
    """
    if not seen:
        return "no earlier sample"
    _secs, day, was = seen
    if not fresh(day, today):
        return "its sample is older than a week"
    if was != "-" and stamp != "-" and was != stamp:
        return "its sample is from another tree"
    return ""


def merge(named, recorded, timed, day):
    """The record's rows: fresh numbers where measured, the rest kept.

    A partial refresh names one step and has to leave every other row
    alone, its day included: one-bench runs used to re-date the whole
    record, which made every untouched number claim a day it was not
    measured on. A step with neither a fresh number nor a recorded one
    is returned as missing rather than invented, and a key no step uses
    any more is dropped: the record is the snippet's steps, not a
    history of them.
    """
    keys = [key_of(run or cc) for _, cc, run in named]
    table, missing = [], []
    for (name, _cc, _run), key in zip(named, keys):
        if key in timed:
            table.append((timed[key], day, key))
        elif key in recorded:
            secs, was = recorded[key]
            table.append((secs, was, key))
        else:
            missing.append(name)
    dropped = sum(1 for key in recorded if key not in keys)
    return table, missing, dropped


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


def cap_wanted(secs, floor=DEFAULT_SECONDS):
    """The cap a recorded time asks for, or None when the default covers it.

    Twice the measurement, rounded up to the next minute, and only where
    that is longer than the default: the same rule `test_run_benches.py`
    holds every step to, so this writes exactly what the cases require
    rather than a number typed a second time.
    """
    want = 60 * int((HEADROOM * secs + 59) // 60)
    return want if want > floor else None


def command_lines(block):
    """Each command in snippet text with the lines it occupies.

    `commands()` joins a line ending in a backslash to the next, which is
    what a step is. This keeps the same joins and the first and last line
    of each, so a cap can be written on the line that finishes a command.
    """
    out, buf, first, number = [], "", None, 0
    for line in block.splitlines():
        number += 1
        s = line.strip()
        if not s:
            continue
        if first is None:
            first = number
        if s.endswith("\\"):
            buf += s[:-1].strip() + " "
            continue
        out.append((" ".join((buf + s).split()), first, number))
        buf, first = "", None
    return out


def caps_written(block, caps):
    """The snippet with each step's `# cap N` set to what `caps` asks.

    `caps` maps a command, with single spaces, to the cap it needs, or to
    None when the default covers it. Only the number moves: the note
    after the colon is the author's. A step with no cap that needs one
    gets `# cap N` on the line that finishes its command. A cap the
    record no longer asks for is left in place and returned as a
    leftover, because deleting its note is not a change this tool can
    make.
    """
    lines = block.splitlines()
    changed, leftover = [], []
    for command, _first, last in command_lines(block):
        if command not in caps:
            continue
        at = last - 1
        found = re.search(r"#\s*cap\s+(\d+)\b", lines[at])
        want = caps[command]
        if want is None:
            if found:
                leftover.append((command, int(found.group(1))))
        elif found is None:
            lines[at] = lines[at].rstrip() + "  # cap %d" % want
            changed.append((command, None, want))
        elif int(found.group(1)) != want:
            lines[at] = (lines[at][:found.start()] + "# cap %d" % want
                         + lines[at][found.end():])
            changed.append((command, int(found.group(1)), want))
    new = "\n".join(lines)
    if block.endswith("\n"):
        new += "\n"
    return new, changed, leftover


def cap_plan(named, path="README.md"):
    """What a cap write would do: the caps, the names, and the text.

    `caps` is what the record asks of each step's command, `by_command`
    turns a command back into the step's name for the output, and `text`
    is the whole document with `\n` endings, which is what `snippet()`
    and `caps_written()` work on.
    """
    times = measured()
    by_command = {" ".join(cc.split()): (name, key_of(run or cc))
                  for name, cc, run in named}
    caps = {cc: cap_wanted(times[key])
            for cc, (_name, key) in by_command.items() if key in times}
    with open(path, encoding="utf-8", newline="") as handle:
        raw = handle.read()
    return caps, by_command, snippet(raw.replace("\r\n", "\n")), raw


def check_caps_now(named, path="README.md"):
    """Report every cap the record and the snippet disagree on; write none.

    The comparison `test_run_benches.py` makes as a case, asked as a
    question: a caps mismatch can be seen without starting a run or
    touching the document.
    """
    caps, by_command, block, _raw = cap_plan(named, path)
    _new, changed, leftover = caps_written(block, caps)
    for command, was, want in changed:
        print("cap %-22s %s -> %d" % (by_command[command][0],
                                      "none" if was is None else was, want))
    for command, was in leftover:
        print("cap %-22s %d is more than the record asks for"
              % (by_command[command][0], was))
    if not changed and not leftover:
        print("caps: %d step(s) agree with the record" % len(caps))
        return 0
    print("caps: %d change(s), %d leftover(s); --write-caps applies the"
          " changes" % (len(changed), len(leftover)))
    return 1


def wrote_caps(named, path="README.md"):
    """Write the cap each recorded time asks for into the snippet.

    The caps live beside the commands, so this edits `README.md` rather
    than a file of its own, and puts the document's own line endings
    back: everything here works on a text with `\n`.
    """
    caps, named_by_command, block, raw = cap_plan(named, path)
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    new, changed, leftover = caps_written(block, caps)
    for command, was, want in changed:
        print("cap %-22s %s -> %d" % (named_by_command[command][0],
                                      "none" if was is None else was, want))
    for command, was in leftover:
        print("cap %-22s %d is more than the record asks for; remove the"
              " comment" % (named_by_command[command][0], was))
    if not changed:
        print("caps: %d step(s) checked, nothing to write" % len(caps))
        return
    text = text.replace(block, new, 1)
    if crlf:
        text = text.replace("\n", "\r\n")
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    print("caps written: %d change(s) in %s" % (len(changed), path))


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


def status_of(good, timed, vs):
    """A step's status word: passed, over its cap, or failed.

    A step killed by its own time cap did not finish, so it is not a
    pass; but no check of its own failed, and calling that `FAIL` sends a
    reader looking for a wrong assertion that is not there. A step that
    printed a FAIL is a failure whether or not it also ran out of time.
    """
    if good:
        return "ok  "
    if timed and not any(v == "FAIL" for _, v in vs):
        return "SLOW"
    return "FAIL"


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
    ap.add_argument("--only", action="append", default=[],
                    help="substring of a step name; repeat for more")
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
                    help="write bench_times.txt from this run (with"
                    " --only, only the steps it runs)")
    ap.add_argument("--write-caps", action="store_true",
                    help="write the snippet's '# cap N' from the record")
    ap.add_argument("--check-caps", action="store_true",
                    help="report caps the record disagrees with, write none")
    ap.add_argument("--restamp", action="store_true",
                    help="stamp the saved samples with this tree, and run"
                    " nothing")
    return ap


def main():
    a = parser().parse_args()

    logs = os.path.join(tempfile.gettempdir(), "benchlogs")
    os.makedirs(logs, exist_ok=True)
    dumps = os.path.join(logs, "vcd")
    os.makedirs(dumps, exist_ok=True)

    named = steps("README.md")
    check_caps(named)
    quiet = not (a.write_times or a.only or a.measure)
    if a.restamp:
        if not quiet:
            raise SystemExit("run_benches: --restamp writes no sample from"
                             " a run; give it alone")
        return restamp_now()
    if a.check_caps and quiet:
        # a cap is derived from the record, so the question runs nothing
        return check_caps_now(named)
    if a.write_caps and quiet:
        # and writing them alone must not start the whole suite either
        wrote_caps(named)
        return 0
    quotes = readme_quotes.quoted(readme_quotes.snippet())
    recorded = {key: (secs, day) for secs, day, key in rows()}
    before = latest()
    today, stamp = datetime.date.today(), tree()
    total, failed, passed, over = 0, 0, 0, 0
    timing, late, once = {}, [], []
    if a.only:
        # before the first compile: a refresh writes every row it ran
        names = matched(named, a.only)
        print("only: %d step(s) match %s: %s"
              % (len(names), ", ".join(repr(p) for p in a.only),
                 ", ".join(names) or "(none)"))
    for name, cc, run in named:
        if a.only and not any(p in name for p in a.only):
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
        timed = [x for x in (c, r) if x is not None and x.timed_out]
        good = (c.ok and (r is None or r.ok) and accepted(vs) and not said)
        status = status_of(good, bool(timed), vs)
        if good:
            passed += 1
        else:
            failed += 1
            if status == "SLOW":
                over += 1

        cost = (c.line() if r is None else
                "compile %s | run %s" % (c.line(), r.line()))
        print("%s %-22s %s" % (status, name, cost))
        if timed:
            print("     over cap: %d s allowed, and the step did not"
                  " finish; rerun it, or raise its cap" % limit)
        secs = c.seconds + (r.seconds if r is not None else 0)
        key = key_of(run or cc)
        if a.measure or a.write_times:
            print("time %-22s %7.1f" % (name, secs))
        if good:
            # a step that failed measured the failure, not the bench
            timing[key] = secs
        if good and not a.write_times:
            was, on = recorded.get(key, (None, None))
            seen = before.get(key)
            why = confirm(seen, today, stamp)
            was_before = None if why else seen[0]
            trouble = drift(name, secs, was, on, was_before)
            if trouble:
                late.append(name)
                print("     " + trouble)
            elif outside(secs, was):
                # off the record once: the closing line says so, with the
                # reason, or the run looks like it found nothing at all
                once.append("%s: %s" % (name, why))
        for vname, v in vs:
            print("     %s %s" % (vname, v))
        if said and not timed:
            # a killed step prints no verdict, so its missing quote is the
            # cap talking, not a second problem to chase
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

    if a.only and not total:
        raise SystemExit("run_benches: no step matched %s"
                         % ", ".join(repr(p) for p in a.only))
    if a.write_times:
        table, missing, pruned = merge(named, recorded, timing,
                                       datetime.date.today().isoformat())
        if missing:
            raise SystemExit("run_benches: --write-times has no time for"
                             " %s; run those steps too, or without --only"
                             % ", ".join(missing))
        with open(TIMES, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(record(table))
        print("times written: %d step(s) to %s (%d refreshed%s)"
              % (len(table), TIMES, len(timing),
                 ", %d dropped" % pruned if pruned else ""))
    # the write-back and the drift notes come before the closing line: the
    # suite's summary is what a caller reads as the step's verdict, so
    # nothing printed after it can take that place
    if a.write_caps:
        wrote_caps(named)
    if not a.write_times and late:
        print("drift: %d step(s) off the record (%s); refresh it with"
              " --write-times" % (len(late), ", ".join(late)))
    if not a.write_times and once:
        print("drift: %d step(s) off once and not confirmed (%s); a second"
              " run decides it" % (len(once), ", ".join(once)))
    if timing:
        kept, gone = keep(timing, today.isoformat(), stamp)
        for line in dropped(kept, gone):
            print(line)
    print("tree: %s" % stamp)
    print("\n%d step(s), %d passed, %d failed%s"
          % (total, passed, failed,
             ", %d over cap" % over if over else ""))
    return 0 if failed == 0 and total else 1


if __name__ == "__main__":
    sys.exit(main())
