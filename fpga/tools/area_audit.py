#!/usr/bin/env python3
"""Match every table row in AREA.md to a build that still has evidence.

The figures in AREA.md come from Quartus runs whose report directories live
outside the repository, and a later fit reuses a directory. That is how a
number can end up in the document with nothing left to check it against:
the row is not wrong, it is unverifiable, and the two look identical to a
reader.

This tool separates them. It takes the fitted LAB/ALM/register counts, the
`emu` setup slack, TNS and hold, the worst hold, the `pll_hdmi` slack and
the bitstream size from every build directory under --builds and from the
ledger of archived runs, then walks the document's tables and says, row by
row:

  ok         a build agrees on every column the row carries
  DIFF       a build that is demonstrably the same one disagrees
  close      a build shares the LAB count but is a different build
  no report  nothing on disk or in the ledger carries that LAB count
  declared   nothing carries it either, and the row says so with a dagger:
             its report is gone for good, which is not the same statement
             as a row nobody has checked
  shadows    a live build directory carries a ledger row's name and
             different figures, so it replaced that row and the rows that
             quoted it now read as `no report`

Exit code 1 means at least one row claims something a build contradicts.
The other three categories are listed but pass: several rows predate the
pinned build stamp and could not rebuild to their recorded figures anyway,
and the ones that know their reports are gone carry a dagger so that the
gap left in the audit is a real one.

The ledger is how a row stops being unverifiable. `--record` appends one
line per finished fit -- counts, slacks, bitstream size and the settings
that produced them -- so the evidence survives the report directory:

  python tools/area_audit.py --record %TEMP%\\nds-tds-s2b
  python tools/area_audit.py --builds %TEMP%

`build.bat` calls --record after a successful flow, so a build banked
through it is in the ledger without anyone remembering.

`--paths` adds the fit's own worst path to that line -- the from and to
nodes, the clock skew and the data delay of the first setup path on
`pll_hdmi` -- and how many destination nodes the domain misses by, read
from `output_files/NDS.paths.rpt`, or written there by running
`quartus_sta` when the file is missing or thinner than `--depth`.
Quartus's own `NDS.sta.rpt` carries the per-clock slack table and not the
paths, so a row can only say what its worst path was from a report that
asked for it:

  python tools/area_audit.py --paths %TEMP%\\nds-hcpt-s4 --label nds-hcpt-s4

`--depth` is how many paths to ask for, 100 by default, because one
path can only answer 0 or 1: a count from a report thinner than the
depth is a floor, and the row records the depth beside it so the two
can be told apart. `--paths` needs the line `--record` writes; it
never invents a label.

Every line also carries `PHYSICAL_SYNTHESIS_REGISTER_RETIMING`, because a
fit of a design at one retiming setting is not evidence for the same design
at the other: the knob moves thousands of registers in the fitter's own
count and 47 ps of `pll_hdmi` on a tree it does not change. The rows
recorded before the column existed were filled with the setting `NDS.qsf`
has carried since the first commit, `on`, except the rows that exist to
price the knob turned `off`; `--bind-tree` overwrites the fill with a build
directory's own answer wherever that directory is still there.

`NUM_PARALLEL_PROCESSORS` is a column for the same reason and one more:
the fitter's processor count is a choice about the fit, but it stays in the
tree fingerprint, because there is no way to tell a fit made with a
processor setting the row does not name from one made with any other. A
pair fitted at four processors and the release fitted at `ALL` are then
two trees, which is what they are: the shipped-row check accepts neither
as evidence for the other.

The same holds for the two other physical-synthesis switches, `p`
(`PHYSICAL_SYNTHESIS_COMBO_LOGIC`) and `d`
(`PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION`). Rows written before those
columns existed carry `on`, which is what `NDS.qsf` has always set; the six
setting-trial rows carry their own build's answer.

A fit that stopped before TimeQuest wrote its summary is recorded with
`status` `failed`, the LAB, ALM and register counts the fitter reported,
and blank slack and bitstream columns. That keeps a failed seed sweep in
the ledger, where `--builds` can never see it, and lets the audit match its
row without inventing slacks that do not exist.
"""

import argparse
import csv
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import sys

TOLERANCE = {"setup": 0.0006, "tns": 0.0006, "hold": 0.0006,
             "glhold": 0.0006, "hdmi": 0.0006}

COUNTS = ("labs", "alms", "regs", "rbf")
SLACKS = ("setup", "tns", "hold", "glhold", "hdmi")
# The worst `pll_hdmi` path each fit's timing report named, and how many
# endpoints that report found failing. A document row quotes a path by
# name rather than by a number, so these are not columns the audit can
# check a table against; they are here so that a ledger row says what it
# was up against without a second document beside it. `path_count` is a
# count and not a name, and it is only exact when `path_depth` -- how many
# paths the report asked for -- covers every failing one, so both are
# recorded: a 1 from a one-path report is a floor, not a measurement.
PATHS = ("path_from", "path_to", "path_skew", "path_data",
         "path_count", "path_depth")
LEDGER_HEADER = (["label", "tree", "seed", "tds", "effort", "procs",
                  "retiming", "p", "d", "status"] + list(COUNTS)
                 + list(SLACKS) + list(PATHS))


def number(text):
    """The value of a table cell or ledger field, or None if not a number."""
    token = (text.strip().replace(",", "").replace("`", "")
             .split()[0] if text.strip() else "")
    return float(token) if re.match(r"^[+-]?\d+(?:\.\d+)?$", token) else None


def read(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


def sta_summary(path):
    """Setup/Hold slacks per clock, keyed by (section, clock name)."""
    found = {}
    current = None
    for line in read(path).splitlines():
        if line.startswith("Type  :"):
            match = re.match(r"Type  : (Setup|Hold) '([^']+)'", line)
            current = (match.group(1), match.group(2)) if match else None
        elif current and line.startswith("Slack :"):
            found.setdefault(current, {})["slack"] = number(
                line.split(":", 1)[1])
        elif current and line.startswith("TNS"):
            found.setdefault(current, {})["tns"] = number(
                line.split(":", 1)[1])
    return found


def slack(sta, section, needle, field="slack"):
    for (sec, clock), values in sta.items():
        if sec == section and needle in clock:
            return values.get(field)
    return None


def build_metrics(directory):
    """What one finished build's reports say, or None if it did not finish."""
    out = os.path.join(directory, "output_files")
    fit = os.path.join(out, "NDS.fit.rpt")
    summary = os.path.join(out, "NDS.sta.summary")
    if not (os.path.isfile(fit) and os.path.isfile(summary)):
        return None
    text = read(fit)
    labs = re.search(r"Total LABs:[^;]*;\s*([\d,]+)\s*/", text)
    alms = re.search(r"Logic utilization \(in ALMs\)\s*;\s*([\d,]+)\s*/", text)
    regs = re.search(r"; Total registers\s*;\s*([\d,]+)", text)
    if not labs:
        return None
    sta = sta_summary(summary)
    holds = [v["slack"] for (sec, _clock), v in sta.items()
             if sec == "Hold" and v.get("slack") is not None]
    rbf = os.path.join(out, "NDS.rbf")
    return {
        "labs": number(labs.group(1)),
        "alms": number(alms.group(1)) if alms else None,
        "regs": number(regs.group(1)) if regs else None,
        "setup": slack(sta, "Setup", "emu|u_pll"),
        "tns": slack(sta, "Setup", "emu|u_pll", "tns"),
        "hold": slack(sta, "Hold", "emu|u_pll"),
        "glhold": min(holds) if holds else None,
        "hdmi": slack(sta, "Setup", "pll_hdmi"),
        "rbf": os.path.getsize(rbf) if os.path.isfile(rbf) else None,
    }


def failed_metrics(directory):
    """Counts from a fit that stopped on the device's LAB limit.

    A failed fit has `NDS.fit.rpt` and no timing summary. The fitter's
    Error (170012) names the LABs it needs; the summary table beside it
    carries the ALM and register counts. Nothing else is a finish, so a
    directory without that error still returns None.
    """
    out = os.path.join(directory, "output_files")
    fit = os.path.join(out, "NDS.fit.rpt")
    if not os.path.isfile(fit):
        return None
    text = read(fit)
    error = re.search(
        r"Error \(170012\): Fitter requires\s+([\d,]+)\s+LABs", text)
    if not error:
        return None
    alms = re.search(
        r"Logic utilization \(in ALMs\)\s*;\s*([\d,]+)\s*/", text)
    regs = re.search(r"; Total registers\s*;\s*([\d,]+)", text)
    return {
        "labs": number(error.group(1)),
        "alms": number(alms.group(1)) if alms else None,
        "regs": number(regs.group(1)) if regs else None,
        "rbf": None,
        "setup": None,
        "tns": None,
        "hold": None,
        "glhold": None,
        "hdmi": None,
    }


PATHS_REPORT = ("output_files", "NDS.paths.rpt")


def paths_report(directory):
    return os.path.join(directory, *PATHS_REPORT)


def path_rows(directory):
    """Every row of the report's path table, worst first.

    Quartus's own `NDS.sta.rpt` carries the per-clock slack table and not
    the paths, so this reads the report `--paths` asks TimeQuest for. The
    summary's rows read `; slack ; from ; to ; launch ; latch ;
    relationship ; skew ; data ;`, and the first one is the worst path the
    fit has on the clock the report was filtered to. How many rows there
    are is how deep `--paths` asked.
    """
    path = paths_report(directory)
    if not os.path.isfile(path):
        return []
    header = False
    found = []
    for line in read(path).splitlines():
        text = line.strip()
        if not text.startswith(";"):
            continue
        cells = [cell.strip() for cell in text.strip(";").split(";")]
        if not header:
            header = bool(cells) and cells[0].lower() == "slack" and any(
                cell.lower() == "from node" for cell in cells)
            continue
        if len(cells) >= 8 and number(cells[0]) is not None:
            found.append({"slack": number(cells[0]),
                          "path_from": cells[1], "path_to": cells[2],
                          "path_skew": "%.3f" % number(cells[6]),
                          "path_data": "%.3f" % number(cells[7])})
    return found


def worst_path(directory):
    """The first row: from, to, skew and data of the worst path."""
    found = path_rows(directory)
    if not found:
        return None
    first = dict(found[0])
    first.pop("slack")
    return first


def path_breadth(found):
    """How many endpoints the domain misses by, over the parsed paths.

    TimeQuest's table counts paths and TNS counts endpoints, and a wide
    cone puts several paths on one endpoint, so the row records distinct
    destination nodes with negative slack rather than rows. A report one
    path deep can only answer 0 or 1; `--depth` is what asks for more.
    """
    return len({row["path_to"] for row in found if row["slack"] < 0})


def builds(root):
    found = {}
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isdir(path):
            metrics = build_metrics(path)
            if metrics:
                found[name] = metrics
    return found


def ledger_rows(path):
    """The archived runs, one dictionary per line, header keys only."""
    if not os.path.isfile(path):
        return []
    rows = []
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("label"):
                rows.append({key: row.get(key, "") for key in LEDGER_HEADER})
    return rows


def ledger_metrics(path):
    """Archived runs as the same metric dictionaries the reports produce."""
    found = {}
    for row in ledger_rows(path):
        found[row["label"]] = {key: (number(row[key]) if row[key] else None)
                               for key in COUNTS + SLACKS}
    return found


DESIGN_FILES = ("NDS.qsf", "NDS.sdc", "NDS.sv", "files.qip")
DESIGN_DIRS = ("rtl", "sys")
# The release stamp is a label baked into one constant, not logic. Counting
# it would retire every row whenever the date in the core is bumped, and
# force a re-fit per release for a metadata edit; `NDS.rbf.stamp` records
# the stamp itself, so it is checked where it belongs.
DESIGN_SKIP = ("sys/build_id.txt",)


def normalised(path):
    """A file's bytes with the line endings flattened.

    A staged build is copied and then edited in place -- `sed` for the seed,
    the timing switch, the effort -- and some of those edits rewrite every
    line ending in the file. That is not a change to the design, and the
    fingerprint should not call it one.
    """
    with open(path, "rb") as handle:
        return b"\n".join(handle.read().splitlines())


def design_files(folder):
    """Every file that decides what the fit contains, in a stable order."""
    found = []
    for name in DESIGN_FILES:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            found.append(path)
    for name in DESIGN_DIRS:
        for root, folders, files in os.walk(os.path.join(folder, name)):
            folders.sort()
            for entry in sorted(files):
                path = os.path.join(root, entry)
                rel = os.path.relpath(path, folder).replace(os.sep, "/")
                if rel not in DESIGN_SKIP:
                    found.append(path)
    return sorted(found, key=lambda path: os.path.relpath(path, folder))


SETTINGS_ASSIGNMENTS = ("SEED", "SYNTH_TIMING_DRIVEN_SYNTHESIS",
                        "PLACEMENT_EFFORT_MULTIPLIER")


def qsf_design(path):
    """The .qsf with the parts that are not the design taken out.

    Comments and the three settings the ledger already records as their own
    columns are choices made about a fit, not part of what is fitted. Two
    fits of one design at different seeds are the same tree, and a comment
    edited after a fit does not stop that row being evidence for it. Pins
    and everything else stay in.
    """
    lines = []
    for line in read(path).splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        parts = text.split()
        if (len(parts) >= 4 and parts[0] == "set_global_assignment"
                and parts[2] in SETTINGS_ASSIGNMENTS):
            continue
        lines.append(" ".join(parts))
    return "\n".join(lines).encode("utf-8")


def tree_id(folder):
    """A short fingerprint of the design a fit was built from.

    A ledger row outlives the report directory it came from, and a row
    measured on one tree matches a document describing another without
    complaint: the figures have the same shape either way. The fingerprint
    is what lets a row say which tree produced it, so the shipped-row check
    can refuse a row that is evidence for a different design. Paths go in
    with the contents, so a renamed module and an edited one are both a
    different tree; the seed, the effort and the release stamp do not,
    since a label must not retire a measurement.
    """
    digest = hashlib.sha256()
    for path in design_files(folder):
        rel = os.path.relpath(path, folder).replace(os.sep, "/")
        body = qsf_design(path) if rel == "NDS.qsf" else normalised(path)
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(body)
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def write_ledger(ledger, rows):
    """Rewrite the ledger, one line per label, in a stable order."""
    folder = os.path.dirname(os.path.abspath(ledger))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    rows.sort(key=lambda row: row["label"])
    with open(ledger, "w", newline="") as handle:
        writer = csv.DictWriter(handle, LEDGER_HEADER)
        writer.writeheader()
        writer.writerows(rows)


def qsf_value(qsf, name):
    """The value a build's own .qsf gave an assignment, or an empty string."""
    if not os.path.isfile(qsf):
        return ""
    for line in read(qsf).splitlines():
        parts = line.split()
        if (len(parts) >= 4 and parts[0] == "set_global_assignment"
                and parts[2] == name):
            return parts[3]
    return ""


def qsf_retiming(qsf):
    """`on`, `off`, or empty when the .qsf says neither."""
    value = qsf_value(qsf, "PHYSICAL_SYNTHESIS_REGISTER_RETIMING").lower()
    return value if value in ("on", "off") else ""


def qsf_switch(qsf, name):
    """`on`, `off`, or empty for one physical-synthesis assignment."""
    value = qsf_value(qsf, name).lower()
    return value if value in ("on", "off") else ""


METRIC_KEYS = COUNTS + SLACKS


def same_capture(entry, rows):
    """An existing line that carries exactly the figures this fit measured.

    One capture under two labels is still one capture, and in the ledger it
    would read as two fits agreeing on every column -- the strongest
    evidence an audit can show, from one bitstream. The quartus flow is
    deterministic, so a re-run of one configuration reproduces these figures
    too; that is still not a second witness, and is refused the same way.
    """
    for row in rows:
        if row["label"] != entry["label"] and all(
                row[key] == entry[key] for key in METRIC_KEYS):
            return row
    return None


def record(directory, ledger, label, allow_duplicate=False):
    """Append one finished fit to the ledger, replacing any earlier line."""
    metrics = build_metrics(directory)
    status = "ok"
    if metrics is None:
        metrics = failed_metrics(directory)
        status = "failed"
    if metrics is None:
        sys.stderr.write("no finished fit in %s (and no failed fit either):"
              " needs output_files/NDS.fit.rpt\n"
                         "and output_files/NDS.sta.summary\n" % directory)
        return 2
    qsf = os.path.join(directory, "NDS.qsf")
    entry = {"label": label or os.path.basename(os.path.abspath(directory)),
             "seed": qsf_value(qsf, "SEED"),
             "tds": ("on" if qsf_value(
                 qsf, "SYNTH_TIMING_DRIVEN_SYNTHESIS").lower() == "on"
                 else "off"),
             "effort": qsf_value(qsf, "PLACEMENT_EFFORT_MULTIPLIER"),
             "procs": qsf_value(qsf, "NUM_PARALLEL_PROCESSORS"),
             "retiming": qsf_retiming(qsf),
             "p": qsf_switch(qsf, "PHYSICAL_SYNTHESIS_COMBO_LOGIC"),
             "d": qsf_switch(qsf, "PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION"),
             "status": status}
    entry["tree"] = tree_id(directory)
    for key in COUNTS:
        value = metrics.get(key)
        entry[key] = "" if value is None else str(int(value))
    for key in SLACKS:
        value = metrics.get(key)
        entry[key] = "" if value is None else "%.3f" % value
    found = worst_path(directory) or {}
    for key in PATHS:
        entry[key] = found.get(key, "")

    rows = [row for row in ledger_rows(ledger)
            if row["label"] != entry["label"]]
    if not allow_duplicate:
        twin = same_capture(entry, rows)
        if twin is not None:
            sys.stderr.write("%s already holds these figures for tree %s "
                             "(seed %s, tds %s, effort %s): that is one "
                             "capture, not two. Pass --allow-duplicate to "
                             "record it anyway.\n"
                             % (twin["label"], twin["tree"],
                                twin["seed"] or "?", twin["tds"],
                                twin["effort"] or "?"))
            return 2
    rows.append(entry)
    write_ledger(ledger, rows)
    print("recorded %s: %s LABs, %s setup, %s pll_hdmi, %s bytes "
          "(seed %s, tds %s, effort %s, procs %s, retiming %s, p %s, "
          "d %s, status %s, tree %s)"
          % (entry["label"], entry["labs"], entry["setup"], entry["hdmi"],
             entry["rbf"], entry["seed"] or "?", entry["tds"],
             entry["effort"] or "?", entry["procs"] or "?",
             entry["retiming"] or "?", entry["p"] or "?",
             entry["d"] or "?", entry["status"], entry["tree"]))
    return 0


def agrees(row, metrics):
    """Is this directory still the fit the row describes?"""
    for key in ("labs", "regs", "rbf"):
        value = number(row[key]) if row[key] else None
        if (value is not None and metrics.get(key) is not None
                and value != metrics[key]):
            return False
    for key in ("setup", "hdmi", "hold"):
        value = number(row[key]) if row[key] else None
        if (value is not None and metrics.get(key) is not None
                and abs(value - metrics[key]) > TOLERANCE[key]):
            return False
    return True


def ledger_header(ledger):
    """The ledger's own column names, as written, or empty if there is none."""
    if not os.path.isfile(ledger):
        return []
    with open(ledger, newline="") as handle:
        return next(csv.reader(handle), [])


def bind_tree(root, ledger):
    """Give every row the fingerprint of the tree it was built from.

    A row can only be bound to the tree it was built from, so this reads the
    staged directory the row names instead of trusting its label -- and only
    when that directory still reproduces the row's own figures, since a
    directory gets reused by later fits. A row whose build is gone stays
    unbound, and the shipped-row check goes on refusing it: that is the
    honest state, not a gap to paper over.
    """
    header = ledger_header(ledger)
    rows = ledger_rows(ledger)
    bound, unbound, moved, reports = [], [], [], []
    for row in rows:
        directory = os.path.join(root, row["label"])
        metrics = (build_metrics(directory)
                   if os.path.isdir(directory) else None)
        if metrics is None:
            if not row["tree"]:
                unbound.append(row["label"])
            continue
        # a directory that holds the reports and no design is the build but
        # not the tree it came from; binding it would give every such row one
        # id, the empty one, and look like evidence
        if not design_files(directory):
            reports.append(row["label"])
            continue
        if not agrees(row, metrics):
            moved.append(row["label"])
            row["tree"] = ""
            continue
        tree = tree_id(directory)
        if row["tree"] != tree:
            row["tree"] = tree
            bound.append((row["label"], tree))
        # the settings come from the build that is still here, which is the
        # only place they can come from: a filled-in column is not evidence
        qsf = os.path.join(directory, "NDS.qsf")
        dup = "PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION"
        for key, setting in (("retiming", qsf_retiming(qsf)),
                             ("procs", qsf_value(
                                 qsf, "NUM_PARALLEL_PROCESSORS")),
                             ("p", qsf_switch(
                                 qsf, "PHYSICAL_SYNTHESIS_COMBO_LOGIC")),
                             ("d", qsf_switch(qsf, dup))):
            if row[key] != setting:
                row[key] = setting
                bound.append((row["label"], tree))
    if bound or moved or header != LEDGER_HEADER:
        write_ledger(ledger, rows)
    for label, tree in bound:
        print("bound %s to tree %s" % (label, tree))
    if moved:
        print("directory now holds another fit: %s" % ", ".join(sorted(moved)))
    if reports:
        print("no design left in: %s -- those rows keep their ids"
              % ", ".join(sorted(reports)))
    if unbound:
        print("still unbound: %s" % ", ".join(sorted(unbound)))
    print("bound %d row(s), %d left unbound, in %s"
          % (len(bound), len(unbound), ledger))
    return 0


def shipped_settings(folder):
    """The settings that identify the configuration the core ships."""
    qsf = os.path.join(folder, "NDS.qsf")
    synthesis = qsf_value(qsf, "SYNTH_TIMING_DRIVEN_SYNTHESIS").lower()
    return {"seed": qsf_value(qsf, "SEED"),
            "tds": "on" if synthesis == "on" else "off",
            "effort": qsf_value(qsf, "PLACEMENT_EFFORT_MULTIPLIER"),
            "procs": qsf_value(qsf, "NUM_PARALLEL_PROCESSORS"),
            "retiming": qsf_retiming(qsf),
            "p": qsf_switch(qsf, "PHYSICAL_SYNTHESIS_COMBO_LOGIC"),
            "d": qsf_switch(qsf,
                            "PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION")}


# The date the red confirmation was recorded as this release's exception,
# from the AREA.md round that made it -- "The control: HEAD at four
# processors" (2026-12-04). It is printed beside the exception so an old
# one cannot read as a decision: a date is what tells a standing exception
# from a habit.
EXCEPTION_SINCE = "2026-12-04"


def age_text(since, today=None):
    """The exception's date and age, in the words the gate prints."""
    start = datetime.date.fromisoformat(since)
    days = ((today or datetime.date.today()) - start).days
    return "%s (%d day%s)" % (since, days, "" if days == 1 else "s")


def seed_confirmation(ledger, tree):
    """Two seeds or no claim: the release seed plus one confirmation.

    The release seed is the one in NDS.qsf, and the shipped row is fitted at
    it. This asks for the second fit README's seed policy calls the
    confirmation. A red confirmation does not fail the gate -- the policy
    records that exception in writing -- but a missing one does, because then
    nothing says how much of the margin was placement.
    """
    rows = [row for row in ledger_rows(ledger) if row["tree"] == tree]
    seeds = {}
    for row in rows:
        seeds.setdefault(row["seed"], row)
    if len(seeds) < 2:
        sys.stderr.write("tree %s has %d seed(s) in %s (%s): the seed policy "
                         "needs a confirmation fit at another seed\n"
                         % (tree, len(seeds),
                            ledger, ", ".join(sorted(seeds)) or "none"))
        return 1
    seed, row = min(seeds.items(),
                    key=lambda item: number(item[1]["hdmi"])
                    if item[1]["hdmi"] else float("-inf"))
    slack = number(row["hdmi"])
    print("seed policy: tree %s has %d seeds, worst seed %s (%s) at %s"
          % (tree, len(seeds), seed, row["label"], row["hdmi"]))
    if slack is not None and slack < 0:
        print("  that confirmation is red: the release stands as a recorded "
              "exception since %s until a tree reads green at both seeds"
              % age_text(EXCEPTION_SINCE))
    return 0


def check_shipped(document, ledger, folder):
    """Does the row the document calls shipped agree with a
    build it shipped?"""
    settings = shipped_settings(folder)
    qsf = os.path.join(folder, "NDS.qsf")
    if not settings["seed"]:
        sys.stderr.write("no SEED assignment in %s\n" % qsf)
        return 1
    found = None
    for lineno, header, cells in rows(document):
        if cells and cells[0].strip().lower() == "both bank writes captured":
            found = (lineno, header, cells)
            break
    if found is None:
        sys.stderr.write("no 'both bank writes captured'"
              " row in %s\n" % document)
        return 1
    lineno, header, cells = found
    values = claimed(header, cells)
    matching = [row for row in ledger_rows(ledger)
                if row["seed"] == settings["seed"]
                and row["tds"] == settings["tds"]
                and row["effort"] == settings["effort"]
                and row["procs"] == settings["procs"]
                and row["retiming"] == settings["retiming"]
                and row["p"] == settings["p"]
                and row["d"] == settings["d"]]
    if not matching:
        sys.stderr.write("no archived fit with seed %s, timing-driven"
              " synthesis "
                         "%s, effort %s, processors %s, retiming %s, p %s, "
                         "d %s: record one, or fix %s\n"
                         % (settings["seed"], settings["tds"],
                            settings["effort"], settings["procs"] or "?",
                            settings["retiming"] or "?",
                            settings["p"] or "?", settings["d"] or "?", qsf))
        return 1
    # A row is evidence for one tree. The settings identify the build; the
    # fingerprint says what it was a build of, and a fit of another tree can
    # reproduce every setting and still say nothing about this design.
    current = tree_id(folder)
    same = [row for row in matching if row["tree"] == current]
    if not same:
        unbound = [row["label"] for row in matching if not row["tree"]]
        if unbound:
            sys.stderr.write("the fit(s) with these settings"
                  " are unbound (%s): "
                             "recorded before rows carried a tree,"
                                   " so they are "
                             "not evidence for this one -- bind them with "
                             "--bind-tree, or record a fit of this tree\n"
                             % ", ".join(unbound))
        else:
            sys.stderr.write("the fit(s) with these settings"
                  " are from tree %s; "
                             "this tree is %s -- record a fit of this tree\n"
                             % (", ".join(sorted(
                                 {row["tree"] for row in matching})),
                                current))
        return 1
    closest = None
    for row in same:
        metrics = {key: (number(row[key]) if row[key] else None)
                   for key in COUNTS + SLACKS}
        bad = disagrees(metrics, values)
        if not bad:
            print("shipped row (line %d) matches %s on tree %s: %s LABs, "
                  "%s setup, %s pll_hdmi"
                  % (lineno, row["label"], row["tree"], row["labs"],
                     row["setup"], row["hdmi"]))
            return seed_confirmation(ledger, current)
        if closest is None or len(bad) < len(closest[1]):
            closest = (row["label"], bad)
    sys.stderr.write("the shipped row (line %d) disagrees with %s: %s\n"
                     % (lineno, closest[0], closest[1]))
    return 1


PATHS_SCRIPT = """project_open NDS -revision NDS
create_timing_netlist
read_sdc
update_timing_netlist
report_timing -setup -npaths %d -to_clock [get_clocks *pll_hdmi*]"""
PATHS_SCRIPT += " -detail summary -file %s"
PATHS_SCRIPT += "\ndelete_timing_netlist\nproject_close\n"



def quartus_sta(given=None):
    """Where `quartus_sta` is: --quartus, then PATH, then QUARTUS_ROOTDIR."""
    if given:
        return given
    for name in ("quartus_sta", "quartus_sta.exe"):
        found = shutil.which(name)
        if found:
            return found
    root = os.environ.get("QUARTUS_ROOTDIR", "")
    for name in ("quartus_sta.exe", "quartus_sta"):
        candidate = os.path.join(root, "bin64", name) if root else ""
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def make_paths_report(directory, quartus=None, depth=1):
    """Write the report `--paths` reads, by running TimeQuest on the fit.

    The fit database has to still be in the directory: this opens the
    project and asks for the timing netlist, it does not re-fit anything.
    """
    tool = quartus_sta(quartus)
    if tool is None:
        sys.stderr.write("no timing report in %s and no quartus_sta on PATH: "
                         "pass --quartus\n" % directory)
        return None
    report = os.path.abspath(paths_report(directory)).replace(os.sep, "/")
    script = os.path.join(directory, "paths.tcl")
    with open(script, "w") as handle:
        handle.write(PATHS_SCRIPT % (depth, report))
    try:
        done = subprocess.run([tool, "-t", script], cwd=directory,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as error:
        sys.stderr.write("could not run %s: %s\n" % (tool, error))
        return None
    if done.returncode != 0 or not os.path.isfile(paths_report(directory)):
        sys.stderr.write("quartus_sta did not write %s:\n%s\n"
                         % (paths_report(directory),
                            done.stdout.decode("utf-8", "replace")[-2000:]))
        return None
    return paths_report(directory)


def paths(directory, ledger, label, quartus=None, depth=100):
    """Fill one ledger row's path columns from its timing report."""
    if build_metrics(directory) is None:
        sys.stderr.write("no finished fit in %s:"
              " needs output_files/NDS.fit.rpt\n"
                         "and output_files/NDS.sta.summary\n" % directory)
        return 2
    name = label or os.path.basename(os.path.abspath(directory))
    rows = ledger_rows(ledger)
    row = next((entry for entry in rows if entry["label"] == name), None)
    if row is None:
        sys.stderr.write("%s is not in %s: --record it first, then --paths\n"
                         % (name, ledger))
        return 2
    # A row belongs to one tree. Writing another tree's worst path into it
    # would be a number nothing downstream can catch: the audit compares
    # counts, slacks and the bitstream, not the path columns.
    tree = tree_id(directory)
    if row.get("tree") and design_files(directory) and row["tree"] != tree:
        sys.stderr.write("%s in %s belongs to tree %s; %s is a different "
                         "tree (%s). --paths would write one fit's worst "
                         "path into another fit's row: --record %s under its "
                         "own label first.\n"
                         % (name, ledger, row["tree"], directory, tree,
                            directory))
        return 2
    found = path_rows(directory)
    if len(found) < depth:
        if make_paths_report(directory, quartus, depth) is None:
            return 2
        found = path_rows(directory)
    if not found:
        sys.stderr.write("%s has no 'Summary of Paths' table\n"
                         % paths_report(directory))
        return 2
    row.update({key: found[0][key] for key in
                ("path_from", "path_to", "path_skew", "path_data")})
    row["path_count"] = str(path_breadth(found))
    row["path_depth"] = str(len(found))
    write_ledger(ledger, rows)
    print("paths %s: %s -> %s, skew %s, data %s, %s failing endpoint(s) "
          "in %s paths"
          % (name, row["path_from"], row["path_to"], row["path_skew"],
             row["path_data"], row["path_count"], row["path_depth"]))
    return 0


def rows(document):
    """Yield (line number, header cells, row cells) for every table row."""
    header = None
    for lineno, line in enumerate(read(document).splitlines(), 1):
        text = line.strip()
        if not text.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        if cells and all(re.match(r"^:?-{2,}:?$", cell)
                         for cell in cells if cell):
            continue
        if header is None:
            header = cells
            continue
        yield lineno, header, cells


def claimed(header, cells):
    """The numeric columns a row carries, keyed the way the reports are.

    Order matters: one header can carry two of these words, and `emu` TNS is
    the emu domain's TNS, not its setup slack -- the same collision that put
    a stale figure in the document once already.
    """
    values = {}
    for index, cell in enumerate(header):
        if index >= len(cells):
            break
        value = number(cells[index])
        if value is None:
            continue
        low = cell.lower()
        if "tns" in low:
            key = "tns"
        elif "worst" in low and "hold" in low:
            key = "glhold"
        elif "labs" in low:
            key = "labs"
        elif "alm" in low:
            key = "alms"
        elif "register" in low or "regs" in low:
            key = "regs"
        elif "pll_hdmi" in low or "hdmi" in low:
            key = "hdmi"
        elif "rbf" in low:
            key = "rbf"
        elif "emu" in low or "setup" in low:
            key = "setup"
        elif "hold" in low:
            key = "hold"
        else:
            continue
        values[key] = value
    return values


# The document's own statement that a row can never be checked again: the
# build it came from is gone, so its figures survive only in the text. A
# dagger in the row's first cell is that statement, and it is the
# difference between a row nobody has verified and a row that cannot be.
# Nothing else about the row changes -- it is still read, still matched
# against builds that carry the same count, and still contradicts one.
LOST = "\u2020"


def declared_lost(cells):
    """Does this row say, itself, that its report is gone?"""
    return bool(cells) and cells[0].rstrip().endswith(LOST)


def disagrees(metrics, values):
    """Columns where a build and a row disagree."""
    bad = []
    for key, value in values.items():
        actual = metrics.get(key)
        if (actual is not None
                and abs(actual - value) > TOLERANCE.get(key, 0.5)):
            bad.append((key, value, actual))
    return bad


def shadows(archived, live):
    """Live directories that replace a ledger row of the same name.

    A live report outranks the line it was recorded on, which is what makes
    a re-fitted directory usable. When that directory is named after another
    row's label it also removes that row's evidence: the figures a table
    quotes are gone and the row reads as "no report", which is the same
    output as a lost fit. Naming it is the whole difference, and it is a
    warning rather than a failure because re-fitting a directory under a new
    seed is a normal thing to do.
    """
    out = []
    for name in sorted(live):
        if name not in archived:
            continue
        keys = [key for key in COUNTS + SLACKS
                if archived[name].get(key) is not None
                and live[name].get(key) is not None]
        if any(archived[name][key] != live[name][key] for key in keys):
            out.append((name, keys))
    return out


def audit(document, root, ledger, verbose):
    live = builds(root) if os.path.isdir(root) else {}
    archived = ledger_metrics(ledger)
    found = dict(archived)
    found.update(live)  # a live report outranks the line it was recorded on
    print("%d completed build(s) under %s, %d archived row(s) in %s"
          % (len(live), root, len(archived), ledger))
    shadowed = shadows(archived, live)
    for name, keys in shadowed:
        print("shadows   %s: the build directory holds a ledger row's name "
              "and" % name)
        print("          disagrees on %s, so that row's own figures are "
              "gone from" % ", ".join(keys))
        print("          this run; rename the directory after the label it "
              "will hold")
    checked = matched = 0
    diffs, close, missing, lost = [], [], [], []
    for lineno, header, cells in rows(document):
        values = claimed(header, cells)
        if "labs" not in values:
            continue
        checked += 1
        candidates = [(name, m) for name, m in found.items()
                      if m["labs"] == values["labs"] and
                      (values.get("alms") is None
                       or m["alms"] == values["alms"])]
        if not candidates:
            (lost if declared_lost(cells) else missing).append(
                (lineno, cells))
            continue
        scored = sorted((len(disagrees(m, values)), name, disagrees(m, values))
                        for name, m in candidates)
        count, name, detail = scored[0]
        if not count:
            matched += 1
            if verbose:
                print("ok        line %-5d %-46s <- %s"
                      % (lineno, " | ".join(cells)[:46], name))
            continue
        # A row can only be contradicted by a build that is demonstrably the
        # same one, and a LAB count alone does not establish that: several
        # fits share a count by accident. Two identifying columns, all equal,
        # do -- the rest are then a real disagreement.
        identity = [key for key in ("labs", "alms", "regs")
                    if key in values and found[name].get(key) is not None]
        if (len(identity) >= 2
                and not {key for key, _a, _b in detail} & set(identity)):
            diffs.append((lineno, cells, name, detail))
        else:
            close.append((lineno, cells, name, detail))
    print("\nrows checked: %d  matched: %d  contradicted: %d  "
          "declared lost: %d  no report: %d  shadows: %d"
          % (checked, matched, len(diffs), len(lost), len(missing),
             len(shadowed)))
    for lineno, cells, name, bad in close:
        print("close     line %d: %s" % (lineno, " | ".join(cells)))
        print("          build %s shares the count"
              ", disagrees on %s" % (name, bad))
    for lineno, cells in missing:
        print("no report line %d: %s" % (lineno, " | ".join(cells)))
    if verbose:
        for lineno, cells in lost:
            print("declared  line %d: %s" % (lineno, " | ".join(cells)))
    for lineno, cells, name, bad in diffs:
        print("DIFF      line %d: %s" % (lineno, " | ".join(cells)))
        print("          build %s disagrees on %s" % (name, bad))
    return 1 if diffs else 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--doc", default="AREA.md")
    parser.add_argument("--builds", default=os.environ.get("TEMP", "."),
                        help="directory holding the staged fit directories")
    parser.add_argument("--ledger", default="reports/fits.csv",
                        help="archived runs, written by --record")
    parser.add_argument("--record", metavar="BUILD_DIR",
                        help="append this build's figures to the ledger")
    parser.add_argument("--label",
                        help="ledger name (default: directory name)")
    parser.add_argument("--allow-duplicate", action="store_true",
                        help="with --record, keep a fit whose figures another "
                             "line already holds")
    parser.add_argument("--check-shipped", action="store_true",
                        help="check the shipped row against the ledger")
    parser.add_argument("--paths", metavar="BUILD_DIR",
                        help="fill this fit's worst-path columns"
                              " in the ledger")
    parser.add_argument("--quartus",
                        help="quartus_sta to run when --paths finds no report")
    parser.add_argument("--depth", type=int, default=100, metavar="N",
                        help="paths to ask for, so --paths can count the "
                             "failing endpoints (default: 100)")
    parser.add_argument("--bind-tree", metavar="BUILD_ROOT",
                        help="give rows recorded before the tree column an id")
    parser.add_argument("--folder", default=".",
                        help="directory holding the NDS.qsf to read")
    parser.add_argument("--verbose", action="store_true",
                        help="print every matching row, not just the summary")
    args = parser.parse_args(argv)
    if args.record:
        return record(args.record, args.ledger, args.label,
                      args.allow_duplicate)
    if args.paths:
        return paths(args.paths, args.ledger, args.label, args.quartus,
                     args.depth)
    if args.bind_tree:
        return bind_tree(args.bind_tree, args.ledger)
    if not os.path.isfile(args.doc):
        sys.stderr.write("document not found: %s\n" % args.doc)
        return 2
    if args.check_shipped:
        return check_shipped(args.doc, args.ledger, args.folder)
    if not os.path.isdir(args.builds) and not os.path.isfile(args.ledger):
        sys.stderr.write("neither a build directory (%s) nor a ledger (%s)\n"
                         % (args.builds, args.ledger))
        return 2
    return audit(args.doc, args.builds, args.ledger, args.verbose)


if __name__ == "__main__":
    sys.exit(main())
