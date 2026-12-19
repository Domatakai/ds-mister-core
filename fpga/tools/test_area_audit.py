#!/usr/bin/env python3
"""Self-test for area_audit.py.

Builds throwaway fit directories and documents, runs the audit over them, and
checks each verdict -- a row a build reproduces, one it contradicts, one that
only shares a LAB count, one nothing covers, and the ledger that keeps a row
verifiable after its report directory is gone:

  python fpga/tools/test_area_audit.py

One line per case; exits 1 if any of them fails. Nothing outside a temporary
directory is touched, and nothing here needs Quartus.
"""

import area_audit
import csv
import datetime
import io
import os
import shutil
import subprocess
import sys

import selftest
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "area_audit.py")
EOL = chr(13) + chr(10)
LOST = chr(0x2020)   # the document's "my report is gone" mark

cases = selftest.Cases()
check = cases.check


def new():
    root = tempfile.mkdtemp(prefix="ndsaudit")
    os.makedirs(os.path.join(root, "tools"))
    shutil.copy2(TOOL, os.path.join(root, "tools", "area_audit.py"))
    return root


def write(root, name, text):
    path = os.path.join(root, name)
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    io.open(path, "wb").write(text.replace(chr(10), EOL).encode("utf-8"))
    return path


def clock(line_type, name, slack, tns):
    return ("Type  : %s '%s'\nSlack : %s\nTNS   : %s\n\n"
            % (line_type, name, slack, tns))


EMU = ("emu|u_pll|pll_inst|altera_pll_i|general[0].gpll~"
       "PLL_OUTPUT_COUNTER|divclk")
HDMI = ("pll_hdmi|pll_hdmi_inst|altera_pll_i|cyclonev_pll|"
        "counter[0].output_counter|divclk")


def fit(dirpath, labs="4,125", alms="37,668", regs="33,043", setup="-8.907",
        tns="-44808.642", hold="0.250", other_hold="0.160", hdmi="-0.064",
        rbf=3695232, seed="2", tds="OFF", effort="8.0", procs="ALL",
        retiming="ON", p="ON", d="ON"):
    """A build directory with the four files the audit reads."""
    out = os.path.join(dirpath, "output_files")
    os.makedirs(out)
    io.open(os.path.join(out, "NDS.fit.rpt"), "wb").write(
        ("Fitter was successful. 0 errors, 18 warnings\n"
         "    ; Total LABs:  partially or completely used  ; "
         "%s / 4,191 ; 98 %% ;\n"
         "    ; Logic utilization (in ALMs)     ; %s / 41,910 ( 90 %% ) ;\n"
         "    ; Total registers                 ; %s ;\n"
         % (labs, alms, regs)).replace(chr(10), EOL).encode("utf-8"))
    io.open(os.path.join(out, "NDS.sta.summary"), "wb").write(
        (clock("Setup", EMU, setup, tns) + clock("Setup", HDMI, hdmi, "0.000")
         + clock("Hold", EMU, hold, "0.000")
         + clock("Hold", HDMI, other_hold, "0.000")).replace(
             chr(10), EOL).encode("utf-8"))
    io.open(os.path.join(out, "NDS.rbf"), "wb").write(b"r" * rbf)
    io.open(os.path.join(dirpath, "NDS.qsf"), "wb").write(
        ("set_global_assignment -name SEED %s\n"
         "set_global_assignment -name SYNTH_TIMING_DRIVEN_SYNTHESIS %s\n"
         "set_global_assignment -name PLACEMENT_EFFORT_MULTIPLIER %s\n"
         "set_global_assignment -name NUM_PARALLEL_PROCESSORS %s\n"
         "set_global_assignment -name PHYSICAL_SYNTHESIS_"
         "REGISTER_RETIMING %s\n"
         "set_global_assignment -name PHYSICAL_SYNTHESIS_"
         "COMBO_LOGIC %s\n"
         "set_global_assignment -name PHYSICAL_SYNTHESIS_"
         "REGISTER_DUPLICATION %s\n"
         % (seed, tds, effort, procs,
            retiming, p, d)).replace(chr(10), EOL).encode("utf-8"))
    return dirpath


ROWH = ["LABs", "ALMs", "regs", "`emu` setup", "`emu` TNS", "hold",
        "`pll_hdmi`", "rbf"]
ROW = "4,125", "37,668", "33,043", "-8.907", "-44,808.642", "+0.250", \
      "-0.064", "3,695,232"


def document(*rows, header=None):
    head = header or ROWH
    body = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        body.append("| " + " | ".join(row) + " |")
    return chr(10).join(body) + chr(10)


def run(root, *args):
    done = subprocess.run([sys.executable, os.path.join(root, "tools",
                                                        "area_audit.py")]
                          + list(args),
                          cwd=root, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def audit(root, doc="AREA.md", builds="fits", ledger="reports/fits.csv"):
    return run(root, "--doc", doc, "--builds", builds, "--ledger", ledger)


def write_qsf(root, name, seed="2", tds="OFF", effort="8.0", procs="ALL",
              retiming="ON", p="ON", d="ON"):
    return write(root, name,
                 "set_global_assignment -name SEED %s\n"
                 "set_global_assignment -name "
                 "SYNTH_TIMING_DRIVEN_SYNTHESIS %s\n"
                 "set_global_assignment -name PLACEMENT_EFFORT_MULTIPLIER %s\n"
                 "set_global_assignment -name NUM_PARALLEL_PROCESSORS %s\n"
                 "set_global_assignment -name PHYSICAL_SYNTHESIS_"
                 "REGISTER_RETIMING %s\n"
                 "set_global_assignment -name PHYSICAL_SYNTHESIS_"
                 "COMBO_LOGIC %s\n"
                 "set_global_assignment -name PHYSICAL_SYNTHESIS_"
                 "REGISTER_DUPLICATION %s\n"
                 % (seed, tds, effort, procs, retiming, p, d))


def shipped(root, folder="fits/shipped", doc="AREA.md"):
    return run(root, "--check-shipped", "--doc", doc, "--ledger",
               "reports/fits.csv", "--folder", folder)


def ledger_of(root, path="reports/fits.csv"):
    with io.open(os.path.join(root, path), encoding="utf-8",
                 newline="") as handle:
        return list(csv.DictReader(handle))


def strip_trees(root, path="reports/fits.csv"):
    """A ledger as it was written before rows carried a tree."""
    rows = ledger_of(root, path)
    with io.open(os.path.join(root, path), "w", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0].keys()))
        writer.writeheader()
        for row in rows:
            row["tree"] = ""
            writer.writerow(row)


def add_seed(root, seed, hdmi, path="reports/fits.csv"):
    """Append a confirmation fit of the same tree, as --record would."""
    rows = ledger_of(root, path)
    source = next((row for row in rows if row["tree"]), rows[0])
    row = dict(source)
    row["label"] = source["label"] + "-s" + seed
    row["seed"] = seed
    row["hdmi"] = hdmi
    kept = [old for old in rows if old["label"] != row["label"]]
    with io.open(os.path.join(root, path), "w", newline="") as handle:
        writer = csv.DictWriter(handle, list(row.keys()))
        writer.writeheader()
        for existing in kept + [row]:
            writer.writerow(existing)


SHIPPED_ROW = ("both bank writes captured",) + ROW
SHIPPED_HEAD = ["fit"] + ROWH

# One `report_timing -detail summary` page: the worst path on the clock.
PATHS_REPORT = (
    "Report Timing: Found 1 setup paths (0 violated).\n\n"
    "+-------+\n; Summary of Paths ;\n+-------+\n"
    "; Slack ; From Node ; To Node ; Launch Clock ; Latch Clock ; \n"
    "; Relationship ; Clock Skew ; Data Delay ;\n+-------+\n"
    "; 0.170 ; ascal:ascal|o_div[0][20] ; ascal:ascal|o_div[1][20] ; "
    "clk_a ; clk_b ; 6.732 ; -0.476 ; 5.886 ;\n+-------+\n")


# Three negative paths over two endpoints, and one that meets.
BREADTH_REPORT = (
    "+-------+\n; Summary of Paths ;\n+-------+\n"
    "; Slack ; From Node ; To Node ; Launch Clock ; Latch Clock ; \n"
    "; Relationship ; Clock Skew ; Data Delay ;\n+-------+\n"
    "; -0.060 ; a|from ; osd|to_x ; clk_a ; clk_b ; 6.732 ; -0.119 ; 6.473 ;\n"
    "; -0.020 ; b|from ; osd|to_x ; clk_a ; clk_b ; 6.732 ; -0.119 ; 6.473 ;\n"
    "; -0.010 ; c|from ; osd|to_y ; clk_a ; clk_b ; 6.732 ; -0.119 ; 6.473 ;\n"
    "; 0.015 ; d|from ; osd|to_z ; clk_a ; clk_b ; 6.732 ; -0.119 ; 6.473 ;\n"
    "+-------+\n")

def dated_cases():
    """The exception's date, which is the gate's only clock."""
    today = datetime.date(2026, 12, 7)
    check("the exception carries the date it was recorded",
          area_audit.age_text("2026-12-04", today) == "2026-12-04 (3 days)",
          area_audit.age_text("2026-12-04", today))
    check("one day reads as one day",
          area_audit.age_text("2026-12-06", today) == "2026-12-06 (1 day)",
          area_audit.age_text("2026-12-06", today))
    since = datetime.date.fromisoformat(area_audit.EXCEPTION_SINCE)
    check("the recorded date is a real date and not the future",
          since <= datetime.date.today(), area_audit.EXCEPTION_SINCE)


def main():
    dated_cases()
    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    write(root, "AREA.md", document(ROW))
    rc, out = audit(root)
    check("a reproduced row matches", rc == 0 and "matched: 1" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    drifted = list(ROW)
    drifted[4] = "-40,000.000"
    write(root, "AREA.md", document(tuple(drifted)))
    rc, out = audit(root)
    check("a same-build drift is contradicted and fails",
          rc == 1 and "contradicted: 1" in out and "tns" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    other = list(ROW)
    other[2] = "32,551"
    write(root, "AREA.md", document(tuple(other)))
    rc, out = audit(root)
    check("a shared LAB count with different registers only closes",
          rc == 0 and "contradicted: 0" in out and "close" in out, out)

    root = new()
    shadow_dir = os.path.join(root, "fits", "shadow")
    fit(shadow_dir)
    run(root, "--record", shadow_dir, "--label", "shadow")
    shutil.rmtree(shadow_dir)
    fit(shadow_dir, labs="4,190")
    write(root, "AREA.md", document(ROW))
    rc, out = audit(root)
    check("a directory that shadows a ledger row is named",
          rc == 0 and "shadows: 1" in out and "shadows   shadow" in out, out)

    root = new()
    shadow_dir = os.path.join(root, "fits", "shadow")
    fit(shadow_dir)
    run(root, "--record", shadow_dir, "--label", "shadow")
    write(root, "AREA.md", document(ROW))
    rc, out = audit(root)
    check("a directory holding its row's own figures is not a shadow",
          rc == 0 and "shadows: 0" in out and "matched: 1" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    missing = list(ROW)
    missing[0] = "4,096"
    write(root, "AREA.md", document(tuple(missing)))
    rc, out = audit(root)
    check("a row with no build is reported, not failed",
          rc == 0 and "no report: 1" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    gone = ["a tree from before the ledger" + LOST] + list(ROW)
    gone[1] = "4,096"            # no build carries this count
    write(root, "AREA.md", document(gone, header=["fit"] + ROWH))
    rc, out = audit(root)
    check("a daggered row nothing covers is declared lost",
          rc == 0 and "declared lost: 1" in out
          and "no report: 0" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    write(root, "AREA.md",
          document(("4,125", "-8.907", "-44,808.642", "3,695,232"),
                   header=["LABs", "`emu` setup", "`emu` TNS", "rbf"]))
    rc, out = audit(root)
    check("`emu` TNS is not read as the setup column",
          rc == 0 and "matched: 1" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    write(root, "AREA.md",
          document(("4,125", "+0.160", "+0.250"),
                   header=["LABs", "worst hold", "hold"]))
    rc, out = audit(root)
    check("`worst hold` is the worst clock, `hold` is the emu domain",
          rc == 0 and "matched: 1" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-tds-s2b"), seed="2", tds="ON")
    rc, out = run(root, "--record", build, "--ledger", "reports/fits.csv")
    check("--record writes one line for the fit",
          rc == 0 and "recorded nds-tds-s2b" in out, out)
    ok_rows = io.open(os.path.join(root, "reports", "fits.csv"),
                      encoding="utf-8").read().strip().splitlines()
    check("the ledger line carries settings and counts",
          len(ok_rows) == 2 and "4125" in ok_rows[1] and ",on," in ok_rows[1]
          and ok_rows[1].startswith("nds-tds-s2b,"), chr(10).join(ok_rows))

    write(root, "AREA.md", document(ROW))
    empty = os.path.join(root, "empty")
    os.makedirs(empty)
    rc, out = audit(root, builds="empty")
    check("a row stays verifiable from the ledger alone",
          rc == 0 and "matched: 1" in out and "1 archived" in out, out)

    rc, out = run(root, "--record", build, "--ledger", "reports/fits.csv")
    rows_again = io.open(os.path.join(root, "reports", "fits.csv"),
                         encoding="utf-8").read().strip().splitlines()
    check("recording the same build replaces its line",
          rc == 0 and len(rows_again) == 2, chr(10).join(rows_again))

    root = new()
    one = fit(os.path.join(root, "fits", "one"))
    twin = fit(os.path.join(root, "fits", "twin"))
    write(root, "fits/one/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/twin/rtl/core.sv", "module core; endmodule\n")
    run(root, "--record", one, "--ledger", "reports/fits.csv")
    rc, out = run(root, "--record", twin, "--ledger", "reports/fits.csv")
    check("one fit captured under a second label is refused",
          rc == 2 and "already holds these figures" in out
          and "one capture, not two" in out, out)
    check("the refused capture leaves one line",
          len(ledger_of(root)) == 1, ledger_of(root))

    rc, out = run(root, "--record", twin, "--allow-duplicate",
                  "--ledger", "reports/fits.csv")
    check("--allow-duplicate records it anyway",
          rc == 0 and len(ledger_of(root)) == 2, out)

    root = new()
    one = fit(os.path.join(root, "fits", "one"))
    other = fit(os.path.join(root, "fits", "other"), labs="4,096",
                regs="32,551", setup="-8.329")
    write(root, "fits/one/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/other/rtl/core.sv", "module core; endmodule\n")
    run(root, "--record", one, "--ledger", "reports/fits.csv")
    rc, out = run(root, "--record", other, "--ledger", "reports/fits.csv")
    check("a fit with its own figures still records",
          rc == 0 and len(ledger_of(root)) == 2, out)

    root = new()
    fit(os.path.join(root, "fits", "nds-tree-s2"))
    rc, out = run(root, "--record", os.path.join(root, "fits", "nothing"),
                  "--ledger", "reports/fits.csv")
    check("recording a directory with no fit is an error",
          rc == 2 and "no finished fit" in out, out)

    root = new()
    rc, out = audit(root, doc="missing.md")
    check("a missing document is an error",
          rc == 2 and "document not found" in out, out)

    root = new()
    write(root, "AREA.md", document(ROW))
    rc, out = run(root, "--doc", "AREA.md", "--builds", "nope",
                  "--ledger", "nope.csv")
    check("no evidence at all is an error",
          rc == 2 and "neither a build directory" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "a"))
    fit(os.path.join(root, "fits", "b"), labs="4,096", setup="-8.329")
    write(root, "AREA.md", document(ROW, ROW))
    rc, out = audit(root)
    check("the summary counts every row",
          rc == 0 and "rows checked: 2" in out and "matched: 2" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "shipped"))
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    rc, out = shipped(root)
    check("one seed is not a release: the confirmation is missing",
          rc == 1 and "confirmation fit" in out, out)

    add_seed(root, "6", "-0.526")
    rc, out = shipped(root)
    check("the shipped row matches the recorded build",
          rc == 0 and "matches shipped" in out and "seed policy" in out, out)
    check("a red confirmation is reported, not failed",
          "red" in out and "exception" in out, out)

    drifted = list(SHIPPED_ROW)
    drifted[5] = "-40,000.000"
    write(root, "AREA.md", document(tuple(drifted), header=SHIPPED_HEAD))
    rc, out = shipped(root)
    check("a shipped row that drifted fails the check",
          rc == 1 and "disagrees" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "seed6"), seed="6")
    write_qsf(root, "qsf/NDS.qsf")
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    rc, out = shipped(root, folder="qsf")
    check("a shipped setting with no recorded fit fails",
          rc == 1 and "no archived fit" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "off"), retiming="OFF")
    write_qsf(root, "qsf/NDS.qsf", retiming="ON")
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    rc, out = run(root, "--record", build, "--ledger", "reports/fits.csv")
    check("a fit records the retiming it was built with",
          rc == 0 and "retiming off" in out, out)
    rc, out = shipped(root, folder="qsf")
    check("a retiming-off fit is not the shipped setting",
          rc == 1 and "retiming on" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "four"), procs="4")
    write_qsf(root, "qsf/NDS.qsf", procs="ALL")
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    rc, out = run(root, "--record", build, "--ledger", "reports/fits.csv")
    check("a fit records the processor count it was fitted at",
          rc == 0 and "procs 4" in out, out)
    rc, out = shipped(root, folder="qsf")
    check("a fit at four processors is not the shipped setting",
          rc == 1 and "processors ALL" in out, out)

    root = new()
    fit(os.path.join(root, "fits", "shipped"))
    write(root, "AREA.md", document(ROW, header=SHIPPED_HEAD))
    rc, out = shipped(root)
    check("a document without the shipped row fails",
          rc == 1 and "no 'both bank writes captured' row" in out, out)

    root = new()
    one = fit(os.path.join(root, "fits", "one"))
    two = fit(os.path.join(root, "fits", "two"), labs="4,096")
    write(root, "/".join(["fits", "one", "rtl", "core.sv"]),
          "module core; endmodule\n")
    write(root, "/".join(["fits", "two", "rtl", "core.sv"]),
          "module core; endmodule\n")
    run(root, "--record", one, "--ledger", "reports/fits.csv")
    run(root, "--record", two, "--ledger", "reports/fits.csv")
    rows = ledger_of(root)
    check("a row records a twelve-digit tree id",
          len(rows) == 2 and all(len(row["tree"]) == 12 for row in rows), rows)
    check("two builds of one design share a tree id",
          rows[0]["tree"] == rows[1]["tree"], rows)

    write(root, "/".join(["fits", "two", "rtl", "core.sv"]),
          "module core (input a); endmodule\n")
    run(root, "--record", two, "--ledger", "reports/fits.csv")
    rows = ledger_of(root)
    check("a one-word edit is a different tree",
          rows[0]["tree"] != rows[1]["tree"], rows)

    root = new()
    build = fit(os.path.join(root, "fits", "shipped"))
    write(root, "/".join(["fits", "shipped", "rtl", "core.sv"]),
          "module core; endmodule\n")
    write_qsf(root, "qsf/NDS.qsf")
    write(root, "/".join(["qsf", "rtl", "core.sv"]),
          "module core; endmodule\n")
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    add_seed(root, "6", "-0.526")
    rc, out = shipped(root, folder="qsf")
    check("a fit of the same tree opens the gate",
          rc == 0 and "on tree" in out, out)

    write(root, "/".join(["qsf", "rtl", "core.sv"]),
          "module core (input a); endmodule\n")
    rc, out = shipped(root, folder="qsf")
    check("a fit of another tree does not stand in",
          rc == 1 and "from tree" in out, out)

    strip_trees(root)
    rc, out = shipped(root, folder="qsf")
    check("an unbound fit is not evidence for a tree",
          rc == 1 and "unbound" in out, out)

    rc, out = run(root, "--bind-tree", "fits", "--ledger", "reports/fits.csv")
    check("--bind-tree reads the directory a row names",
          rc == 0 and "bound 1 row(s)" in out, out)

    add_seed(root, "6", "-0.526")
    rc, out = shipped(root, folder="fits/shipped")
    check("the bound row then stands for its tree",
          rc == 0 and "matches shipped" in out, out)

    strip_trees(root)
    rc, out = run(root, "--bind-tree", "nowhere", "--ledger",
                  "reports/fits.csv")
    check("a row whose build is gone stays unbound",
          rc == 0 and "2 left unbound" in out, out)

    root = new()
    one = fit(os.path.join(root, "fits", "one"))
    two = fit(os.path.join(root, "fits", "two"), labs="4,096", seed="6")
    write(root, "fits/one/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/two/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/one/NDS.qsf",
          "# a note about the pins\n"
          "set_global_assignment -name SEED 2\n"
          "set_global_assignment -name SYNTH_TIMING_DRIVEN_SYNTHESIS OFF\n"
          "set_global_assignment -name PLACEMENT_EFFORT_MULTIPLIER 8.0\n"
          "set_global_assignment -name NUM_PARALLEL_PROCESSORS ALL\n"
          "set_global_assignment -name PHYSICAL_SYNTHESIS_"
          "REGISTER_RETIMING ON\n"
          "set_global_assignment -name PHYSICAL_SYNTHESIS_"
          "COMBO_LOGIC ON\n"
          "set_global_assignment -name PHYSICAL_SYNTHESIS_"
          "REGISTER_DUPLICATION ON\n")
    run(root, "--record", one, "--ledger", "reports/fits.csv")
    run(root, "--record", two, "--ledger", "reports/fits.csv")
    rows = ledger_of(root)
    check("a seed choice and a .qsf comment are not a new tree",
          rows[0]["tree"] == rows[1]["tree"], rows)

    root = new()
    one = fit(os.path.join(root, "fits", "one"))
    two = fit(os.path.join(root, "fits", "two"), labs="4,096")
    write(root, "fits/one/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/two/rtl/core.sv", "module core; endmodule\n")
    write(root, "fits/one/sys/build_id.txt", "# pin\n261108\n")
    write(root, "fits/two/sys/build_id.txt", "# pin\n261201\n")
    run(root, "--record", one, "--ledger", "reports/fits.csv")
    run(root, "--record", two, "--ledger", "reports/fits.csv")
    rows = ledger_of(root)
    check("a moved release stamp is not a new tree",
          rows[0]["tree"] == rows[1]["tree"], rows)

    write(root, "fits/two/sys/another.sv", "module another; endmodule\n")
    run(root, "--record", two, "--ledger", "reports/fits.csv")
    rows = ledger_of(root)
    check("any other sys file is part of the tree",
          rows[0]["tree"] != rows[1]["tree"], rows)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-path"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    write(root, "fits/nds-path/output_files/NDS.paths.rpt", PATHS_REPORT)
    rc, out = run(root, "--paths", build, "--depth", "1",
                  "--ledger", "reports/fits.csv")
    check("--paths writes the summary's first row",
          rc == 0 and "skew -0.476" in out, out)
    row = ledger_of(root)[0]
    check("the ledger row carries from, to, skew and data",
          row["path_from"] == "ascal:ascal|o_div[0][20]"
          and row["path_to"] == "ascal:ascal|o_div[1][20]"
          and row["path_skew"] == "-0.476"
          and row["path_data"] == "5.886", row)
    rc, out = run(root, "--paths", build, "--depth", "1", "--label",
                  "no-such-row", "--ledger", "reports/fits.csv")
    check("--paths invents no label: the row has to exist",
          rc == 2 and "is not in reports/fits.csv" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-tree-guard"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    write(root, "fits/nds-tree-guard/output_files/NDS.paths.rpt",
          PATHS_REPORT)
    other = fit(os.path.join(root, "fits", "nds-other-tree"))
    write(root, "fits/nds-other-tree/rtl/extra.v",
          "module extra; endmodule\n")
    rc, out = run(root, "--paths", other, "--depth", "1", "--label",
                  "nds-tree-guard", "--ledger", "reports/fits.csv")
    check("--paths refuses a row that belongs to another tree",
          rc == 2 and "different tree" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-breadth"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    write(root, "fits/nds-breadth/output_files/NDS.paths.rpt", BREADTH_REPORT)
    rc, out = run(root, "--paths", build, "--depth", "4",
                  "--ledger", "reports/fits.csv")
    row = ledger_of(root)[0]
    check("--paths counts failing endpoints, not failing paths",
          rc == 0 and row["path_count"] == "2", row)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-thin"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    write(root, "fits/nds-thin/output_files/NDS.paths.rpt", BREADTH_REPORT)
    rc, out = run(root, "--paths", build, "--quartus", "no-such-quartus_sta",
                  "--ledger", "reports/fits.csv")
    check("a thin report is a floor, so --paths asks for more",
          rc == 2 and "could not run" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-nopath"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    rc, out = run(root, "--paths", build, "--quartus", "no-such-quartus_sta",
                  "--ledger", "reports/fits.csv")
    check("--paths with no report and no runnable quartus_sta fails",
          rc == 2 and "could not run" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-nopath2"))
    run(root, "--record", build, "--ledger", "reports/fits.csv")
    rc, out = run(root, "--paths", os.path.join(root, "fits", "other"),
                  "--ledger", "reports/fits.csv")
    check("--paths on a directory with no fit is an error",
          rc == 2 and "no finished fit" in out, out)

    root = new()
    build = fit(os.path.join(root, "fits", "nds-p-off"), p="OFF", d="ON")
    write_qsf(root, "qsf/NDS.qsf", p="ON", d="ON")
    write(root, "AREA.md", document(SHIPPED_ROW, header=SHIPPED_HEAD))
    rc, out = run(root, "--record", build, "--ledger", "reports/fits.csv")
    check("a fit records the P and D switches it was built with",
          rc == 0 and "p off" in out and "d on" in out, out)
    row = ledger_of(root)[0]
    check("the P and D columns carry the .qsf values",
          row["p"] == "off" and row["d"] == "on"
          and row["status"] == "ok", row)
    rc, out = shipped(root, folder="qsf")
    check("a P-off fit is not the shipped setting",
          rc == 1 and "p on" in out, out)

    root = new()
    write(root, "fits/failed/output_files/NDS.fit.rpt",
          "Fitter Status : Failed\n"
          "; Logic utilization (in ALMs)     ; 42,325 / 41,910 ( 101 % ) ;\n"
          "; Total registers ; 39976 ;\n"
          "Error (170012): Fitter requires 4282 LABs to implement the "
          "design, but the device contains only 4191 LABs\n")
    write_qsf(root, "fits/failed/NDS.qsf", seed="1", p="OFF", d="OFF")
    rc, out = run(root, "--record", os.path.join(root, "fits", "failed"),
                  "--ledger", "reports/fits.csv")
    check("--record archives a failed fit",
          rc == 0 and "4282 LABs" in out and "status failed" in out, out)
    row = ledger_of(root)[0]
    check("the failed row carries its counts and blank slacks",
          row["status"] == "failed" and row["labs"] == "4282"
          and row["alms"] == "42325" and row["regs"] == "39976"
          and row["setup"] == "" and row["rbf"] == "", row)
    write(root, "AREA.md",
          document(("4,282", "42,325"),
                   header=["LABs needed", "ALMs needed"]))
    empty = os.path.join(root, "empty")
    os.makedirs(empty)
    rc, out = audit(root, builds="empty")
    check("a failed fit's row matches the archived ledger",
          rc == 0 and "matched: 1" in out and "no report: 0" in out, out)

    return cases.finish("test_area_audit")


if __name__ == "__main__":
    sys.exit(main())
