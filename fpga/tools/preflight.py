#!/usr/bin/env python3
"""The gate a push has to pass: every claim in the docs, every bench.

Nothing here needs Quartus or the board, so it can run on any machine that
has iverilog. Three modes, and every one of them compiles something:

  python tools/preflight.py           # the guards and the whole suite
  python tools/preflight.py --medium  # the guards and the ARM9 benches
  python tools/preflight.py --fast    # the guards and the SPU bench, a
                                      # few minutes: the OSD bench is
                                      # most of it
  python tools/preflight.py --fast --refresh   # and write back what this
                                               # run measured: the record,
                                               # the caps and the quotes
  python tools/preflight.py --fast --verbose   # and name the verdicts
                                               # the mode did not compare

Installing it as this repository's pre-push hook:

  printf '#!/bin/sh\nexec python fpga/tools/preflight.py --fast\n' \
      > .git/hooks/pre-push && chmod +x .git/hooks/pre-push

The hook is local and is not committed; the suite it runs is the one the
documentation quotes, so a push cannot silently carry a stale figure or a
bench nobody compiles. Every line it prints is flushed, because a hook's
output is a pipe: a silent forty-minute pass looks like a hung push.
`--fix-quotes` writes the line a step printed back into the transcript
instead of failing on it, which is what a case count that moved needs:
the run that disproved the quote is the run that can correct it.
`--refresh` is that write-back whole: the record, the caps and the
quotes, from the run that measured them, so a slow host or a new case is
one command rather than three. `--repair-log` is the log's rewrite alone:
every row in one shape and no step run, which is what a hand edit that
left a line unreadable needs, and it keeps the file as it was beside it.
`--forget-prune` drops the newest prune note when the copy it names is
gone, since that note can never be undone and warns at every close.
"""

import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import readme_quotes
import run_benches

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARDS = [
    ("check_docs.py", []),
    ("check_memmap.py", []),
    ("check_benches.py", []),
    ("check_readmemh.py", []),
    ("check_style.py", []),
    ("check_generated.py", []),
    ("check_hook.py", []),
    ("test_check_docs.py", []),
    ("test_check_memmap.py", []),
    ("test_check_benches.py", []),
    ("test_check_readmemh.py", []),
    ("test_check_style.py", []),
    ("test_selftest.py", []),
    ("test_check_generated.py", []),
    ("test_check_hook.py", []),
    ("test_readme_quotes.py", []),
    ("test_quartus_status.py", []),
    ("test_doc_report_check.py", []),
    ("test_run_benches.py", []),
    ("test_area_audit.py", []),
    ("area_audit.py", ["--check-shipped"]),
    ("test_bump_build_id.py", []),
    ("test_check_osd_align.py", []),
    ("test_check_preflight.py", []),
    # the OSD bench is the one bench cheap enough to sit in the guards, and
    # both halves of it are asked in one step: three frame heights and the
    # enable's parity, then the picture runs -- the bar across the edge, the
    # band inside it, the fill pair, the colour sweep, the taps ladder and
    # the controls that must reject. One step, because the two halves are
    # asked of the same two trees and a second entry would build them again.
    # The checker records the shipped height and ladder and compares
    # sys/osd.v against them before it builds anything, so a threshold that
    # moves fails in under a second instead of after the simulations
    ("check_osd_align.py", ["--rows", "--quick", "--pictures"]),
]


# A checker the bench suite runs instead of the gate. The suite's snippet
# already asks it, and it needs the RTL trees a push may not build, so a
# guard entry would ask the fast path for work it is not meant to do. It is
# named here so that a checker cannot be added and quietly run by nobody.
UNGUARDED = {
    "check_ascal_stage.py": "a step of the bench suite, not the gate",
}


# What a pass says it ran: a gate that hides its size cannot be trusted to
# have run the bench a reader assumes it did.
PASSES = {
    "full": "",
    "fast": " (guards and the SPU bench)",
    "medium": " (guards, the SPU bench and the ARM9 benches)",
}

# The same words for the verdicts the run did not compare: a gate that
# leaves benches out has to say how much of the transcript that is.
GATES = {
    "full": "the full gate",
    "fast": "the --fast gate",
    "medium": "the --medium gate",
}


def run(args):
    """Run one step; return (ok, its output lines)."""
    p = subprocess.run([sys.executable] + args, cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, errors="replace")
    return p.returncode == 0, [l for l in p.stdout.splitlines() if l.strip()]


def detail(lines):
    """What to repeat under a failing step: its cause, not just the verdict.

    A step's verdict is the last line it printed, so a step that prints its
    reasons first is covered by the two lines above that verdict. One that
    fails with its reason further back would show three lines of verdict to
    nobody's use, so the first line naming a failure is taken instead.

    The suite is the exception: its failing steps are `FAIL <name>` lines
    with their causes indented under them, so every one of those is kept.
    A run that failed four benches should not name only the first.
    """
    named, inside = [], False
    for line in lines:
        if line.startswith("FAIL "):
            named.append(line)
            inside = True
        elif inside and line.startswith(" "):
            named.append(line)
        else:
            inside = False
    if named:
        if named[-1] != lines[-1]:
            named.append(lines[-1])
        return named
    tail = lines[-3:]
    # the verdict is the last line and names a failure by itself, so only
    # the lines above it count as carrying a cause
    if any("fail" in l.lower() for l in tail[:-1]):
        return tail
    cause = next((l for l in lines[:-1] if "fail" in l.lower()), None)
    return [cause, lines[-1]] if cause else lines[-2:]


def say(line=""):
    """Print one line and flush it.

    The gate runs as a hook, so its output goes to a pipe or a file and
    not to a terminal, and Python buffers that. A full pass then said
    nothing for the forty minutes it took: the only sign of progress
    was the log files the suite writes. One flushed line per step is the
    report, and a reader of a redirected run gets it as it happens.
    """
    print(line, flush=True)


def clock(secs):
    """How long a pass took: `41 s`, or `41 min 22 s`."""
    secs = int(round(secs))
    if secs < 60:
        return "%d s" % secs
    return "%d min %02d s" % (secs // 60, secs % 60)


def step_time(secs):
    """A step's own line: how long it took, under its verdict.

    The pass's total says forty minutes went somewhere; only a line per
    step says where, so a step that grew is a number to read rather than
    a difference to guess at from two runs.
    """
    return "     time: %s" % clock(secs)


# The usual slow step is asked of the newest passes: a season-old row
# describes work that is already done, not the wait a reader is choosing.
RECENT_PASSES = 5


def usual_step(rows, wanted=RECENT_PASSES):
    """The step most of the newest full passes spent their time in.

    Each row carries the step its pass spent most of its time in, so the
    answer to "what is slow here" is a count over the last few passes
    rather than one run's accident. A row with no step -- written before
    the field existed -- is not evidence either way and is left out.
    """
    full = [row for row in rows if row[3] == "full"][-wanted:]
    counts = {}
    for row in full:
        if row[4] and row[4] != "-":
            counts[row[4]] = counts.get(row[4], 0) + 1
    if not counts:
        return None
    return max(counts.items(), key=lambda pair: (pair[1], pair[0]))


def slowest_name(timed):
    """The slowest step by itself, for the row a pass leaves behind.

    The close names it with its time; the log has room for the name only,
    and that is enough to say which step a slow pass spent its time in.
    """
    if not timed:
        return "-"
    return max(timed, key=lambda pair: pair[0])[1]


def slowest(timed):
    """The step that took most of the pass, for the closing line.

    One long simulation is most of a full gate, and the total alone
    cannot say which step it was. The name and its own time are printed
    beside the total, so the answer is on the last line of the log.
    """
    if not timed:
        return ""
    secs, label = max(timed, key=lambda pair: pair[0])
    return "%s %s" % (label, clock(secs))


# The full pass's own time, kept beside the bench samples: the README
# states a range, and a range nothing measures is a claim that rots.
GATE_LOG = os.path.join(tempfile.gettempdir(), "benchlogs", "gate_times.txt")
# Each step's own time at the last pass of each mode: the close names the
# step that moved most, so a step that grew is a number, not a memory.
STEP_LOG = os.path.join(tempfile.gettempdir(), "benchlogs", "gate_steps.txt")
# A change smaller than this is measurement noise, not a move: the bench
# harness varies by a second or two between runs of the same tree.
MOVE_FLOOR = 5
# A step this short in both passes cannot move by more than this, so its
# difference is the harness, not the step.
STEP_FLOOR = 1
# The newest backups a prune keeps: a few repairs back is enough to return
# to, and the folder is not a museum.
BACKUPS_KEEP = 3
# What a prune writes in the log's header, so an undo can find its copy.
PRUNE_NOTE = "# prune kept the log as "
# How many prune notes the header keeps. One note would go with the next
# prune, and the days are the only record once the copies are gone.
PRUNE_NOTES_KEEP = 3
# The newest passes only: a range is about this machine now, and a row
# from months ago describes a different one.
PASS_KEEP = 20
# And a window in days: a quarter is long enough to see a slow host, short
# enough that a row from last year does not set the low end of the range.
# README states the same window in the sentence that states the range, and
# the gate fails if the two numbers are not the one number.
PASS_DAYS = 90


class Pass(tuple):
    """One pass row: seconds, day, outcome, mode and slow step.

    The log also keeps the step that moved most, but that is the one
    field a reader may ask for by name rather than by position, so it
    sits beside the five the row is compared by. The row still compares
    as a plain five-field tuple, which is what every caller expects.
    """

    def __new__(cls, secs, day, outcome, mode, slow, moved="-"):
        row = super().__new__(cls, (secs, day, outcome, mode, slow))
        row.moved = moved
        return row


def reading(path=GATE_LOG):
    """Every pass the log holds, and the lines that did not read as one.

    A failed pass is in the log too: it ran the suite and took the time a
    push would wait, so leaving it out would make the range look better
    than the machine is. The mode is the gate that ran, and a row written
    before it had a mode is a full pass: that was the only kind logged.
    The sixth field is the step that moved, and a row from before it
    existed reads as `-`.

    A line a reader cannot parse is returned instead of skipped: a hand
    edit or an older format is then reported, rather than quietly making
    the log look shorter than it is.
    """
    out, bad = [], []
    if not os.path.exists(path):
        return out, bad
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 4)
            if len(parts) < 2:
                bad.append(line)
                continue
            secs, day = parts[0], parts[1]
            outcome = parts[2].strip() if len(parts) > 2 else "ok"
            mode = parts[3].strip() if len(parts) > 3 else "full"
            # both step names carry spaces, so the moved one follows a
            # `|` the writer puts there; a row from before the mark is all
            # slow step
            tail = parts[4].strip() if len(parts) > 4 else ""
            slow, moved = tail or "-", "-"
            pair = tail.split(" | ", 1)
            if len(pair) == 1:
                # the field before the mark was written after two spaces
                pair = re.split(r"\s{2,}", tail, maxsplit=1)
            if len(pair) == 2:
                slow, moved = pair[0].strip(), pair[1].strip()
            try:
                secs = float(secs)
                datetime.date.fromisoformat(day)
            except ValueError:
                bad.append(line)
                continue
            out.append(Pass(secs, day, outcome or "ok", mode or "full",
                            slow or "-", moved or "-"))
    return out, bad


def passages(path=GATE_LOG):
    """Every pass this machine has timed, as (seconds, day, outcome,
    mode, slow step).

    The third field is the outcome of a pass that ran, and the fifth is
    the step that took most of it -- the same name the close of one run
    prints, so a row that grew can be asked which step months later.
    """
    return reading(path)[0]


def notes(path=GATE_LOG):
    """The comment lines a log carries: what it is and where it came from.

    The first rows of the log beside the bench samples were written by
    hand from older gate logs, and a comment naming that is the only
    record of it. A rewrite writes those lines back, so remembering it
    does not depend on nobody touching the file again.
    """
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith("#"):
                out.append(line.rstrip("\r\n"))
    return out


def write_log(path, rows, unreadable):
    """Write the log: the header it carries, each row, then what did not
    read.

    The header comes from the file itself, so the note saying which rows
    came from older logs survives every rewrite. A line that did not read
    as a pass is kept as a comment rather than deleted: a hand edit is
    reported once and never quietly lost.
    """
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    header = notes(path) or [
        "# seconds, day, outcome, mode, slow step and moved step for",
        "# each gate, oldest first: the range README states is checked",
        "# against the full passes here"]
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for line in header:
            handle.write(line + "\n")
        for row in rows:
            handle.write("%7.1f  %s  %s  %s  %s | %s\n"
                         % (row[0], row[1], row[2], row[3], row[4],
                            getattr(row, "moved", "-")))
        for line in unreadable:
            handle.write("# unreadable: %s\n" % line)


def recent(day, today):
    """Whether a row's day is inside the window the log keeps."""
    try:
        return (today - datetime.date.fromisoformat(day)).days <= PASS_DAYS
    except (TypeError, ValueError):
        return False


def remember_pass(secs, path=GATE_LOG, day=None, outcome="ok", mode="full",
                  slow="-", moved="-"):
    """Add this pass to the log; return (rows, dropped older ones).

    The log keeps the newest `PASS_KEEP` rows of each mode: a fast row
    cannot push out the full passes the range is made of. A row older
    than `PASS_DAYS` goes whatever its mode, so a pass from last year
    cannot set the low end of the range. What it drops is counted, so the
    file never shrinks without a word.

    The comment lines the file already carries are written back as they
    were, because the note saying which rows came from older logs is the
    only record of that, and a rewrite must not be what erases it. A line
    that does not read as a pass is kept too, as a comment: a hand edit is
    reported once and never deleted.
    """
    day = day or datetime.date.today().isoformat()
    today = datetime.date.fromisoformat(day)
    old, unreadable = reading(path)
    rows = [row for row in old if recent(row[1], today)]
    aged = len(old) - len(rows)
    rows.append(Pass(secs, day, outcome, mode, slow or "-", moved or "-"))
    totals = {}
    for row in rows:
        totals[row[3]] = totals.get(row[3], 0) + 1
    room = {kind: total - PASS_KEEP for kind, total in totals.items()}
    kept, dropped = [], aged
    for row in rows:
        if room.get(row[3], 0) > 0:
            room[row[3]] -= 1
            dropped += 1
            continue
        kept.append(row)
    write_log(path, kept, unreadable)
    return kept, dropped


def backup_name(path):
    """The next backup name: `.bak` first, then one past the highest.

    A repair is the one write with no pass behind it, and an older copy
    is the only thing a reader can go back to. A fresh name for each one
    means that copy is never replaced by the next repair. The number is
    taken past the highest in use, and not from the first gap, because a
    prune can leave a gap: a fresh copy must sort after the copies here.
    """
    top = 0
    for one in backups(path):
        found = re.search(r"\.bak(?:\.(\d+))?$", one)
        if found:
            top = max(top, int(found.group(1) or 1))
    if not top:
        return path + ".bak"
    return "%s.bak.%d" % (path, top + 1)


def repair(path=GATE_LOG):
    """Rewrite the log in its canonical shape; return (rows, fixed, saved).

    A hand edit can leave a line that reads as a pass only by eye, and the
    rewrite after a gate keeps such a line as a comment instead of
    dropping it. Running that rewrite by itself is this: every row in one
    shape, the header kept, and each line that did not read moved under
    `# unreadable:` once, with the count returned. No row's numbers are
    changed and no row is added. The file as it was is copied to a new
    backup first, for the same reason.
    """
    rows, bad = reading(path)
    if not rows and not bad:
        return rows, 0, None
    saved = backup_name(path)
    shutil.copyfile(path, saved)
    write_log(path, rows, bad)
    return rows, len(bad), saved


def backups(path=GATE_LOG):
    """Every copy of the log beside it, oldest first.

    A copy is any file named after the log: `.bak`, `.bak.2`, or a
    hand-made suffix such as `.before-move-repair`. A copy under another
    name is still a copy, so it sits inside the count the close prints
    and the prune keeps rather than outside them.

    The order is the repair's own: `.bak` is the first, `.bak.2` the next.
    A file's time is not used, because a sync or a copy can change it and
    the prune would then keep an old copy and remove a newer one. A copy
    with another suffix has no number to read, so it sorts after every
    numbered one and a prune keeps it rather than guess its place.
    """
    folder = os.path.dirname(path) or "."
    stem = os.path.basename(path) + "."
    out = []
    if not os.path.isdir(folder):
        return out
    for name in os.listdir(folder):
        full = os.path.join(folder, name)
        if name.startswith(stem) and os.path.isfile(full):
            out.append(full)

    def place(one):
        """Where a copy sits: its `.bak` number, or last if it has none."""
        found = re.search(r"\.bak(?:\.(\d+))?$", one)
        if found:
            return (0, int(found.group(1) or 1), one)
        return (1, 0, one)

    return sorted(out, key=place)


def log_for(argv, flag):
    """The log a command names: `<folder>/gate_times.txt`, or the default.

    A folder after the flag lets a case run the real command against a
    temp log instead of stubbing it, which is the only way a case sees
    what the command prints and which files it leaves behind.
    """
    at = argv.index(flag)
    if at + 1 < len(argv) and not argv[at + 1].startswith("-"):
        return os.path.join(argv[at + 1], os.path.basename(GATE_LOG))
    return GATE_LOG


def prune(path=GATE_LOG, keep=BACKUPS_KEEP):
    """Remove the oldest backups; return (names removed, copy of the log).

    The log itself is copied first, when something is about to go, so a
    prune that takes the wrong file can be undone from that copy. The copy
    is a backup like the rest, so it is inside the count the caller prints
    and it is one of the newest copies this keeps.

    The names come back so the caller can print them: a removed copy is
    gone for good, so what went has to be on the line that removed it.

    Pruning is asked for and never automatic: a repair keeps every copy
    it makes until this removes one.
    """
    saved = None
    old = backups(path)
    if keep and os.path.exists(path) and len(old) > keep:
        saved = backup_name(path)
        shutil.copyfile(path, saved)
        old = backups(path)
    old = old[:-keep] if keep else old
    for name in old:
        os.remove(name)
    if saved:
        note_prune(path, saved)
    return old, saved


def note_prune(path, saved, day=None):
    """Put the copy the last prune kept in the log's header, with the day.

    The day stays in the log after the copies are gone, so it is the only
    record of when a prune ran. The notes are the last header lines, so
    they sit with the other notes and not after the rows, newest last. A
    note comes after the copy is made, so the copy does not carry it: an
    undo brings back the log as it was before that prune, with whatever
    notes that log had. The newest PRUNE_NOTES_KEEP notes are kept, so the
    days outlast a few prunes; the one past that is dropped.
    """
    day = day or datetime.date.today().isoformat()
    note = "%s%s (%s)" % (PRUNE_NOTE, os.path.basename(saved), day)
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.readlines()
    old = [one for one in lines if one.startswith(PRUNE_NOTE)]
    old = old[-(PRUNE_NOTES_KEEP - 1):]
    lines = [one for one in lines if not one.startswith(PRUNE_NOTE)]
    at = 0
    while at < len(lines) and lines[at].startswith("#"):
        at += 1
    lines[at:at] = old + [note + "\n"]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.writelines(lines)


def note_parts(line):
    """The copy's name and day in a prune note, or (None, None)."""
    rest = line[len(PRUNE_NOTE):].strip()
    name = rest.split(" (", 1)[0].strip()
    day = None
    if rest.endswith(")") and " (" in rest:
        day = rest.rsplit(" (", 1)[1][:-1].strip()
    return name or None, day


def prune_note(path=GATE_LOG):
    """The copy the newest note names, or None when the log names none.

    A note from before the day was written has no `(day)` at the end, and
    reads to the same name. The newest note is the last one in the header.
    """
    found = None
    for line in notes(path):
        if line.startswith(PRUNE_NOTE):
            found = note_parts(line)[0]
    return found


def prune_day(path=GATE_LOG):
    """The day the newest prune ran, or None when the log does not say."""
    found = None
    for line in notes(path):
        if line.startswith(PRUNE_NOTE):
            found = note_parts(line)[1]
    return found


def prune_age(path=GATE_LOG):
    """Days since the last prune, and its day; (None, None) if unsaid.

    The undo drops the note it used, so the age has to be read before it:
    after that the day is only in the copy the log came from.
    """
    day = prune_day(path)
    if not day:
        return None, None
    try:
        then = datetime.date.fromisoformat(day)
    except ValueError:
        return None, None
    return (datetime.date.today() - then).days, day


def prune_copy(path=GATE_LOG):
    """The path the last prune's note names, or None if it names none."""
    name = prune_note(path)
    if not name:
        return None
    return os.path.join(os.path.dirname(path) or ".", name)


def rows_only_in(saved, path=GATE_LOG):
    """How many of a copy's pass rows the log does not hold.

    A row that repeats counts once per copy, so a log that holds a row
    twice and a copy that holds it once owes nothing back.
    """
    have = list(reading(path)[0])
    back = 0
    for row in reading(saved)[0]:
        if row in have:
            have.remove(row)
        else:
            back += 1
    return back


def lost_notes(saved, path=GATE_LOG):
    """Prune notes a copy holds and the log does not: [(name, day), ...].

    The log a copy carries is the one from before the prune that kept it,
    so an undo can put back a note that was dropped after that prune, and
    the close then warns again. The undo says so, or the warning would
    look cleared and then return from nowhere.
    """
    have = [one for one in notes(path) if one.startswith(PRUNE_NOTE)]
    out = []
    for line in notes(saved):
        if not line.startswith(PRUNE_NOTE) or line in have:
            continue
        name, day = note_parts(line)
        if name:
            out.append((name, day))
    return out


def undo_prune(path=GATE_LOG):
    """Put the copy the last prune kept back; return (copy, replaced, back).

    `back` is the number of pass rows only the copy holds: the rows the
    undo brings back and the log has lost. `(None, None, 0)` means the log
    names no prune; `(None, name, 0)` means it names a copy that is not
    beside it. The log as it was is copied first, by the rule every other
    write here follows: what an undo replaces must not be gone with it.
    """
    saved = prune_copy(path)
    if not saved:
        return None, None, 0
    if not os.path.exists(saved):
        return None, saved, 0
    back = rows_only_in(saved, path)
    replaced = backup_name(path)
    shutil.copyfile(path, replaced)
    shutil.copyfile(saved, path)
    return saved, replaced, back


def dead_notes(path=GATE_LOG):
    """Every prune note whose copy is not here, as (name, day, line).

    Newest last, the order the log keeps them in, so the caller can name
    each one: a dead note under a live one is still dead, and the undo
    never reaches it.
    """
    out = []
    for line in notes(path):
        if not line.startswith(PRUNE_NOTE):
            continue
        name, day = note_parts(line)
        if not name:
            continue
        here = os.path.join(os.path.dirname(path) or ".", name)
        if not os.path.exists(here):
            out.append((name, day, line))
    return out


def say_prune_state(path=GATE_LOG):
    """Say when the last prune ran, and name every dead prune note.

    The newest note is the one an undo uses, so it is named with the day.
    An older note still warns: a dead note under a live one can no longer
    be reached by --undo-prune, so silence about it would be a lie.
    """
    named = prune_copy(path)
    if named:
        day = prune_day(path)
        when = ("the last prune ran on %s" % day if day
                else "the last prune has no day in the log")
        say("passes: %s; %s %s" % (when, os.path.basename(named),
                                    "is here" if os.path.exists(named)
                                    else "is not here"))
    dead = dead_notes(path)
    for name, day, _ in dead:
        if named and name == os.path.basename(named):
            continue
        say("passes: the note%s names %s, which is not here"
            % (" of %s" % day if day else "", name))
    if dead:
        say("passes: --forget-prune drops a note whose copy is not here")


def say_notes(path=GATE_LOG):
    """Say the prune notes the log keeps, and whether each copy is here.

    After a drop the reader wants the state without a gate run, and the
    close's line about "the last prune" would not do: the note just taken
    out may have been the newest one.
    """
    left = [one for one in notes(path) if one.startswith(PRUNE_NOTE)]
    if not left:
        say("passes: no prune note is left")
        return
    say("passes: %d prune note(s) left" % len(left))
    for line in left:
        name, day = note_parts(line)
        here = os.path.join(os.path.dirname(path) or ".", name or "")
        say("passes: the note%s names %s, which is %s"
            % (" of %s" % day if day else "", name,
               "here" if os.path.exists(here) else "not here"))


def forget_prune(path=GATE_LOG):
    """Drop a prune note whose copy is gone; return (name, day, dropped).

    Any note can be dead, not only the newest: an older note whose copy is
    gone sits under a live one with nothing to take it out. The newest
    dead note goes first, since the close names that one, and each run
    takes one, so a log with several is cleared run by run. A note whose
    copy is here stays: an undo still works then, and a note taken out by
    hand cannot come back. `dropped` is False when no note is dead.
    """
    dead = dead_notes(path)
    if not dead:
        return prune_note(path), prune_day(path), False
    name, day, line = dead[-1]
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.readlines()
    at = max(i for i, one in enumerate(lines)
             if one.rstrip("\r\n") == line)
    del lines[at]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.writelines(lines)
    return name, day, True


def step_times(path=STEP_LOG):
    """The last pass of each mode: {mode: {step: seconds}}.

    The pass log keeps only the slowest step, which says what one pass
    waited for and not what moved. The times here are the whole plan, so
    the next pass can name the step whose own number changed most.
    """
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 2)
            if len(parts) < 3:
                continue
            try:
                secs = float(parts[0])
            except ValueError:
                continue
            out.setdefault(parts[1], {})[parts[2].strip()] = secs
    return out


def moved(timed, before):
    """The step whose time changed most since the last pass of its mode.

    Only a step in both passes can be compared: a step that is new, or
    that the earlier pass did not run, has no number to move from. A step
    under a second in both passes is left out: its whole time is the
    harness's noise, so it cannot have moved by more. The change is
    signed, so a step that got faster is named as well, and a tie goes to
    the later step in the plan.
    """
    if not timed or not before:
        return None
    changes = [(secs - before[label], label) for secs, label in timed
               if label in before and max(secs, before[label]) >= STEP_FLOOR]
    if not changes:
        return None
    delta, label = max(changes, key=lambda pair: (abs(pair[0]), pair[1]))
    return label, delta


def change(secs):
    """A signed change in time: `+1 min 20 s`, `-4 s`."""
    return ("+" if secs >= 0 else "-") + clock(abs(secs))


def worth_naming(delta):
    """Whether a step's change is more than measurement noise."""
    return abs(delta) >= MOVE_FLOOR


def remember_steps(which, timed, path=STEP_LOG):
    """Write this pass's step times, leaving the other modes as they were.

    One pass overwrites its own mode's rows only, so a `--fast` run does
    not erase the full pass's numbers the next full run compares with.
    """
    rows = step_times(path)
    rows[which] = {label: secs for secs, label in timed}
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# each mode's last pass: seconds, mode and step\n")
        handle.write("# so the close can name the step that moved\n")
        for kind in sorted(rows):
            for label, secs in rows[kind].items():
                handle.write("%7.1f  %s  %s\n" % (secs, kind, label))


def sample_windows(text):
    """The sample windows README states, in days, one per sentence.

    Two sentences state the age of a sample: one "more than a week old"
    is dropped, and one "older than a week" cannot confirm a move. They
    are read only in the paragraph that names the sample file, so the
    same words in another paragraph -- a bench's closing line, or a build's
    date -- cannot stand in for the rule. What is found is returned as it
    is; the caller asks for both sentences, so a missing one fails rather
    than passing on the one that is left.
    """
    at = text.find("The sample file's window")
    if at < 0:
        return []
    end = re.search(r"\n[ \t]*\r?\n", text[at:])
    body = text[at:at + end.start()] if end else text[at:]
    out = []
    for words, number in re.findall(
            r"(?:more|older) than (a week|(\d+) days)(?: old)?", body):
        out.append(7 if words == "a week" else int(number))
    return out


def seeded_days(lines):
    """The days a log's header says were seeded from older logs."""
    out = set()
    for line in lines:
        found = re.search(r"rows dated (.*?) were seeded", line)
        if found:
            out.update(re.findall(r"\d{4}-\d{2}-\d{2}", found.group(1)))
    return out


def seeded_silent(rows, lines):
    """Old-format rows before the seed note's newest day that it does not
    name.

    A row with no slow step was written before the field existed: by a
    hand seed or by an older gate. The header is the only account, and a
    note about one day does not answer for a row dated another, so each
    such row up to the newest seeded day needs its own day named. A row
    after that day postdates the seeding: the header says the gate itself
    wrote the rows that follow, so it is not seeded and is not asked for a
    day the note could not have named. A day in the note with no row is
    history -- the row it describes may have aged out -- so only rows are
    asked.
    """
    days = seeded_days(lines)
    if not days:
        return [row for row in rows if row[4] == "-"]
    newest = max(days)
    return [row for row in rows if row[4] == "-" and row[1] <= newest
            and row[1] not in days]


def claimed(text):
    """The full pass's range as README states it: (low, high) in minutes."""
    found = re.search(r"(\d+) to (\d+) minutes on this machine", text)
    return (int(found.group(1)), int(found.group(2))) if found else None


def window_days(text):
    """The pass window README states beside the range, in days.

    The log drops a row past `PASS_DAYS`, so a range made of another
    window than the document promises is a claim about rows the gate no
    longer keeps. The number in the prose is the one the code uses, or
    the gate fails, which is how the two stay one fact.

    Other windows are in the document -- the bench samples keep their own
    -- so the one taken is the first after the range's sentence, which is
    where the range's window is written.
    """
    spot = re.search(r"\d+ to \d+ minutes on this machine", text)
    found = list(re.finditer(r"the last (\d+) days", text))
    if not found:
        return None
    if spot is not None:
        after = [m for m in found if m.start() > spot.end()]
        if after:
            return int(min(after, key=lambda m: m.start()).group(1))
    return int(found[0].group(1))


def span_fits(rows, claim):
    """Whether every logged pass fits the claim, and the span it covers.

    The claim is whole minutes, so the span is rounded to whole minutes
    too: a pass of 25 min 53 s is the 26 the README promises, and a pass
    of 45 minutes is not.
    """
    full = [secs for secs, _day, _how, mode, _slow in rows
            if mode == "full"]
    if not full:
        return False, "no full pass logged"
    low = int(round(min(full) / 60.0))
    high = int(round(max(full) / 60.0))
    lo, hi = claim or (0, 0)
    return (lo <= low and high <= hi,
            "%d to %d minutes" % (low, high))


def kept(lines):
    """A bench step's own account of the run, which its verdict leaves out.

    The suite ends with a count, so `tree:` and `samples:` -- the digest
    it measured and the rows it dropped -- are never the last line. They
    are the two things a reader of a gate log cannot get anywhere else,
    so they are shown above the verdict with the rows they name.
    """
    out, rows = [], False
    for line in lines:
        if line.startswith(("tree: ", "samples: ")):
            out.append(line)
            rows = line.startswith("samples: ")
        elif rows and line.startswith("     "):
            out.append(line)
        else:
            rows = False
    return out


def report(label, result, failed):
    """One guard's line, and its cause again underneath when it failed."""
    ok, lines = result
    for line in kept(lines):
        say(line if line.startswith("     ") else "     " + line)
    say("%s %-36s %s" % ("ok  " if ok else "FAIL", label,
                          lines[-1] if lines else "(no output)"))
    if not ok:
        for line in detail(lines)[:-1]:
            say("     %s" % line)
        failed.append(label)


def bench_args(mode, refresh=False):
    """The bench step: the whole suite, or the benches a mode keeps.

    A gate made only of file readers is a gate that never compiles an RTL
    file, so neither lighter mode drops the benches. `--fast` keeps the one
    whose two trees build and run in seconds. `--medium` keeps that one and
    the three ARM9 benches -- where a change to the CPU, the RTL that moves
    most often, is measured -- for about five minutes more; the rest stay
    behind the full suite, where the long simulations belong.

    `refresh` adds the write-back flags: the suite still runs the same
    steps, and `--write-times --write-caps` writes the record from what
    they measured, with `--only` refreshing only the rows it ran.
    """
    args = {"fast": ["--only", "tb_spu"],
            "medium": ["--only", "tb_spu", "--only", "tb_arm9"],
            "full": []}[mode]
    return args + (["--write-times", "--write-caps"] if refresh else [])


def mode(argv):
    """Which gate to run: `--fast`, `--medium`, or the whole suite."""
    flags = [f for f in argv if f in ("--fast", "--medium")]
    if len(flags) > 1:
        raise SystemExit("preflight: pick one of --fast and --medium")
    return flags[0][2:] if flags else "full"


def command_of(args):
    """The command README writes for a step, whatever we built it from.

    The plan builds paths with this machine's separator; the transcript is
    written with `/`, and a key that does not match is a quote that is
    silently never checked.
    """
    return ("python " + " ".join(args)).replace(os.sep, "/")


def plan(which="full", refresh=False):
    """Every step the gate runs, in order, as (label, arguments).

    The mode is part of the label: the same checker twice with different
    flags would otherwise print two lines that look like one.
    """
    steps = []
    for script, extra in GUARDS:
        label = script + (" " + " ".join(extra) if extra else "")
        steps.append((label, [os.path.join("tools", script)] + extra))
    args = bench_args(which, refresh)
    steps.append(("run_benches.py" + (" " + " ".join(args) if args else ""),
                  [os.path.join("tools", "run_benches.py")] + args))
    return steps


def refreshing(argv):
    """Whether this run writes the record back: `--refresh`.

    The steps are the mode's own; the flags it adds are the ones the
    suite already takes, so the one-command form cannot write something
    `--write-times` and `--write-caps` would not.
    """
    return "--refresh" in argv


def fix_quotes(argv):
    """Whether a stale quote is corrected instead of failing the gate."""
    return "--fix-quotes" in argv or refreshing(argv)


def suite_quotes(which):
    """The quoted commands the bench step compares by running them.

    `run_benches.py` holds each bench's transcript line to the log its
    step has just written, so a quoted `vvp` command under a step this
    gate runs is compared -- by the suite, not by the loop in `main`,
    which only sees the guards. The steps it runs are the snippet's own,
    narrowed by the mode's `--only` flags.
    """
    named = run_benches.steps(os.path.join(ROOT, "README.md"))
    args = bench_args(which)
    only = [args[i + 1] for i, a in enumerate(args) if a == "--only"]
    picked = (set(run_benches.matched(named, only)) if only
              else set(name for name, _cc, _run in named))
    return set(" ".join(run.split()) for name, _cc, run in named
               if run and name in picked)


def compared(which):
    """Every quoted command this gate compares, whichever step holds it.

    A guard is compared by the loop in `main` as it runs, a bench by the
    suite step. The difference between this set and the transcript is
    what the run has to say it did not look at, so a green `--fast`
    names the benches it left out instead of reading as the whole suite.
    """
    keys = set(command_of(args) for _label, args in plan(which))
    return keys | suite_quotes(which)


def family(command):
    """The shape a quoted command shares with its siblings.

    Fifty-two sims in a column is a wall, and most of them differ only in
    which bench they run: the group is what a reader scans to decide
    whether the full gate is worth its half hour. A `vvp` sim is named by
    the bench prefix it shares, a python step by the script without its
    arguments, and anything else by its program.
    """
    words = command.split()
    if not words:
        return command
    if words[0] == "vvp" and len(words) > 1:
        stem = os.path.basename(words[1])
        return "vvp /tmp/%s_*" % stem.split("_")[0]
    if words[0].startswith("python") and len(words) > 1:
        return "%s %s" % (words[0], words[1])
    return words[0]


def groups(commands):
    """The commands collected by family, the largest group first."""
    by = {}
    for command in commands:
        by.setdefault(family(command), []).append(command)
    return sorted(by.items(), key=lambda pair: (-len(pair[1]), pair[0]))


def unread(which):
    """The quoted commands this gate leaves out, in transcript order.

    The count is what tells a reader the gate did not look at the whole
    transcript; the families are what decides whether the full gate is
    worth the time it takes, so `--verbose` groups and prints them.
    """
    seen = compared(which)
    quotes = readme_quotes.quoted(readme_quotes.snippet(ROOT))
    return [command for command in quotes if command not in seen]


def main():
    """Every step, and the README's own count for each one that has one.

    The counts live in the transcript beside the commands, so a step that
    prints a different number from the one documented has made the docs
    stale -- and the step that knows the real count is already running, so
    comparing costs nothing but the line it prints.
    """
    argv = sys.argv[1:]
    if "--repair-log" in argv:
        log = log_for(argv, "--repair-log")
        rows, fixed, saved = repair(log)
        say("passes: %d row(s) read, %d line(s) kept as a comment;"
            " the file before this is kept as %s" % (len(rows), fixed,
                                                     saved))
        return 0
    if "--prune-backups" in argv:
        log = log_for(argv, "--prune-backups")
        gone, saved = prune(log)
        say("passes: %d backup(s) removed, %d kept"
            % (len(gone), len(backups(log))))
        if gone:
            say("passes: removed %s" % ", ".join(
                os.path.basename(one) for one in gone))
        if saved:
            say("passes: the log before this is kept as %s"
                % os.path.basename(saved))
        return 0
    if "--undo-prune" in argv:
        log = log_for(argv, "--undo-prune")
        copy = prune_copy(log)
        back_notes = (lost_notes(copy, log)
                      if copy and os.path.exists(copy) else [])
        age, day = prune_age(log)
        saved, replaced, back = undo_prune(log)
        if saved:
            say("passes: restored the log from %s"
                % os.path.basename(saved))
            if day:
                say("passes: %s was written %s (%s)"
                    % (os.path.basename(saved),
                       "today" if age <= 0
                       else "1 day ago" if age == 1
                       else "%d days ago" % age, day))
            say("passes: the log before this is kept as %s"
                % os.path.basename(replaced))
            if back:
                say("passes: %d pass row(s) only in %s come back with it"
                    % (back, os.path.basename(saved)))
            for name, when in back_notes:
                say("passes: the note%s for %s comes back"
                    % (" of %s" % when if when else "", name))
            if back_notes:
                say("passes: --forget-prune drops it again")
            return 0
        if replaced:
            say("passes: nothing to undo: the copy %s is not here"
                % os.path.basename(replaced))
        else:
            say("passes: nothing to undo: the log names no prune")
        return 1
    if "--forget-prune" in argv:
        log = log_for(argv, "--forget-prune")
        name, day, gone = forget_prune(log)
        if not name:
            say("passes: nothing to forget: the log names no prune")
            return 1
        when = " of %s" % day if day else ""
        if not gone:
            say("passes: nothing to forget: every note names a copy that"
                " is here")
            return 1
        say("passes: dropped the note%s that named %s" % (when, name))
        say_notes(log)
        return 0
    which = mode(argv)
    fix = fix_quotes(argv)
    refresh = refreshing(argv)
    verbose = "--verbose" in argv
    snippet = readme_quotes.snippet(ROOT)
    quotes = readme_quotes.quoted(snippet)
    doubles = readme_quotes.doubled(snippet)
    failed, stale, fixes = [], [], {}
    steps = plan(which, refresh)
    began = time.monotonic()
    # the day the gate began: a pass that crosses midnight is still the
    # run that started yesterday
    today = datetime.date.today()
    timed = []
    for label, args in steps:
        at = time.monotonic()
        result = run(args)
        secs = time.monotonic() - at
        report(label, result, failed)
        say(step_time(secs))
        timed.append((secs, label))
        command = command_of(args)
        if command in quotes:
            trouble = readme_quotes.missing(command, result[1], quotes)
            if trouble and fix and result[1]:
                fixes[command] = result[1][-1]
                say("     quote updated: %s" % result[1][-1])
            elif trouble:
                stale.append(trouble)
    for command in sorted(doubles):
        say("     %s quotes %d verdicts: %s"
            % (command, len(doubles[command]),
               ", ".join(doubles[command])))
    if fixes:
        readme_quotes.rewrite_file(fixes, os.path.join(ROOT, "README.md"))
        say("     %d quote(s) rewritten in README.md" % len(fixes))
    for trouble in stale:
        say("     " + trouble)
    seen = compared(which)
    left = unread(which)
    say("readme: %d of %d quoted verdict(s) checked, %d stale, %d doubled"
        % (sum(1 for command in quotes if command in seen), len(quotes),
           len(stale), len(doubles)))
    if left:
        say("not compared: %d quoted verdict(s) belong to step(s) %s did"
            " not run" % (len(left), GATES[which]))
        if verbose:
            for name, members in groups(left):
                if len(members) == 1 and members[0] != name:
                    say("   %3d  %s" % (1, members[0]))
                else:
                    say("   %3d  %s" % (len(members), name))
    if refresh:
        say("refresh: the record and the caps were written by this run")
    # a pass that says how long it took cannot read as hung, which is what
    # a silent forty minutes in a push hook looks like
    total = time.monotonic() - began
    tail = "; slowest: " + slowest(timed) if timed else ""
    say("time: %s for %d step(s)%s" % (clock(total), len(steps), tail))
    before = step_times().get(which, {})
    moved_step = moved(timed, before)
    moved_name = "-"
    if not before:
        say("moved: no earlier %s pass to compare" % which)
    elif moved_step and worth_naming(moved_step[1]):
        moved_name = moved_step[0]
        say("moved: %s %s since the last %s pass"
            % (moved_step[0], change(moved_step[1]), which))
    elif moved_step:
        say("moved: no step moved by %d s, so only noise" % MOVE_FLOOR)
    else:
        say("moved: no step shared with the last %s pass" % which)
    spare = backups()
    if len(spare) > BACKUPS_KEEP:
        say("passes: %d backup(s) beside the log; --prune-backups keeps"
            " the newest %d" % (len(spare), BACKUPS_KEEP))
    say_prune_state()
    for one in spare:
        extra = rows_only_in(one)
        if extra:
            say("passes: %s holds %d pass row(s) the log does not"
                % (os.path.basename(one), extra))
    remember_steps(which, timed)
    if stale:
        failed.append("README.md counts")
    if doubles:
        failed.append("README.md double quotes")
    unreadable = len(reading(GATE_LOG)[1])
    day = today.isoformat()
    slow = slowest_name(timed)
    # every check below reads the log as it will be: this pass is a row
    # too, so a range the run breaks is caught by the run that broke it
    rows = passages(GATE_LOG) + [(total, day, "ok", which, slow)]
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8",
              errors="replace") as handle:
        text = handle.read()
    claim = claimed(text)
    window = window_days(text)
    fits, span = span_fits(rows, claim)
    full = [row for row in rows if row[3] == "full"]
    if window != PASS_DAYS:
        say("passes: README says the range covers %s; PASS_DAYS is %d"
            % ("the last %d days" % window if window else "no window",
               PASS_DAYS))
        failed.append("README.md's pass window")
    held = sample_windows(text)
    if len(held) != 2 or any(days != run_benches.SAMPLE_DAYS
                             for days in held):
        say("samples: README states %s; SAMPLE_DAYS is %d, and both"
            " sentences in the sample paragraph must state it"
            % (", ".join("%d day(s)" % days for days in held) if held
               else "no window", run_benches.SAMPLE_DAYS))
        failed.append("README.md's sample window")
    silent = seeded_silent(rows, notes(GATE_LOG))
    if silent:
        say("passes: %d row(s) carry no step, and the log's header does"
            " not name their day" % len(silent))
        failed.append("the seeded rows' note")
    if not fits:
        failed.append("no full pass on this machine" if not full
                      else "the gate's range")
    rows, older = remember_pass(total, day=day,
                                outcome="fail" if failed else "ok",
                                mode=which, slow=slow, moved=moved_name)
    full = [row for row in rows if row[3] == "full"]
    if older:
        say("passes: dropped %d older pass(es) of this kind, kept the"
            " newest %d" % (older, len([row for row in rows
                                        if row[3] == which])))
    if unreadable:
        say("passes: %d log line(s) did not read as a pass; kept as"
            " comments" % unreadable)
    bad = sum(1 for _s, _d, how, _m, _slow in full if how != "ok")
    says = "%d to %d minutes" % claim if claim else "no range"
    if not full:
        say("passes: no full pass on this machine's log yet, so %s is"
            " unproven here, not stale -- run the full gate once" % says)
    else:
        say("passes: %d full pass(es) logged%s, %s; README says %s%s"
            % (len(full), ", %d failed" % bad if bad else "", span,
               says, "" if fits else " -- README's range is stale"))
        usual = usual_step(full)
        if usual:
            say("passes: %s took most of %d of them" % usual)
    if failed:
        say("\npreflight: FAIL (%s)" % ", ".join(failed))
        return 1
    say("\npreflight: PASS%s" % PASSES[which])
    return 0


if __name__ == "__main__":
    sys.exit(main())
