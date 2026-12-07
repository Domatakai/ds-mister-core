#!/usr/bin/env python3
"""Self-test for the Quartus log reader.

Two of the mistakes this reader exists to prevent are cases here: a
NUL-padded log that reads as empty, and a failed fit that reads as clean.
Each case builds a throwaway build folder, so nothing outside one is read or
written:

  python fpga/tools/test_quartus_status.py

One line per case; exits 1 if any of them fails.
"""

import contextlib
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import quartus_status as qs
import selftest

cases = selftest.Cases()
check = cases.check

CLEAN_FIT = ("Info: Fitter was successful. 0 errors, 12 warnings\n"
             "Info: routing operations ending at 12:34:56\n")
CLEAN_ASM = "Info: Assembler was successful. 0 errors, 1 warnings\n"
TIMING = ("Info: Worst-case setup slack is -8.313\n"
          "Info: Worst-case hold slack is 0.244\n")


def build(fit="", asm="", sta="", maprpt=None, rbf=None, pad=False,
          empty=False):
    """A throwaway build folder; `pad` interleaves the NULs Quartus writes.

    The map report is written only when one is given: a folder from before
    analysis is a folder without it.
    """
    root = tempfile.mkdtemp(prefix="ndsqs")
    if empty:
        return root
    out = os.path.join(root, "output_files")
    os.makedirs(out)
    files = [("NDS.fit.rpt", fit), ("NDS.asm.rpt", asm),
             ("NDS.sta.rpt", sta)]
    if maprpt is not None:
        files.append(("NDS.map.rpt", maprpt))
    for name, text in files:
        data = text.encode()
        if pad:
            data = b"".join(bytes([byte]) + b"\x00" for byte in data)
        with open(os.path.join(out, name), "wb") as handle:
            handle.write(data)
    if rbf is not None:
        with open(os.path.join(out, "NDS.rbf"), "wb") as handle:
            handle.write(b"x" * rbf)
    return root


def looked(**kw):
    """Build the folder, read it, and take the folder away again."""
    root = build(**kw)
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = qs.main(["--dir", root])
        return code, buf.getvalue().splitlines()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    code, lines = looked(fit=CLEAN_FIT, asm=CLEAN_ASM, sta=TIMING, rbf=1234)
    check("a clean fitter and its timing is exit 0", code == 0, (code, lines))
    check("and the verdict line says clean",
          "verdict : clean" in lines, lines)
    check("the rbf size is printed",
          "rbf     : 1234 bytes" in lines, lines)
    check("the stages are read from the fit log",
          any(line.startswith("stages  : routing") for line in lines), lines)

    # the defect this reader's docstring claims it cannot have
    failed_fit = "Info: Fitter was unsuccessful. 4 errors, 1 warnings\n"
    code, lines = looked(fit=failed_fit, sta=TIMING)
    check("a failed fitter is not clean", code == 1, (code, lines))
    check("and its verdict line says errors",
          "verdict : errors" in lines, lines)

    code, lines = looked(fit=CLEAN_FIT + "Error: who has my memory\n",
                         sta=TIMING)
    check("an error line counts", code == 1, (code, lines))
    check("and is printed with its count",
          "errors  : 1" in lines, lines)

    code, lines = looked(fit=CLEAN_FIT, sta="")
    check("a clean fitter with no timing has no verdict yet", code == 2,
          (code, lines))

    code, lines = looked(empty=True)
    check("nothing on disk is no verdict yet", code == 2, (code, lines))

    # Quartus pads its logs with NULs, so a pattern can be present and still
    # not match until the padding is stripped
    code, lines = looked(fit=CLEAN_FIT, sta=TIMING, pad=True)
    check("a NUL-padded report is still read", code == 0, (code, lines))
    code, lines = looked(fit=CLEAN_FIT + "Error: padded\n", sta=TIMING,
                         pad=True)
    check("and a NUL-padded error line is found", code == 1, (code, lines))

    # the map report is read without being asked for: its errors used to be
    # dropped unless --map-log named it, which hid a build error
    code, lines = looked(maprpt="Error: cannot resolve altpll\n",
                         fit=CLEAN_FIT, asm=CLEAN_ASM, sta=TIMING)
    check("a map report error is found without --map-log", code == 1,
          (code, lines))
    code, lines = looked(maprpt="Info: Analysis & Synthesis report\n",
                         fit=CLEAN_FIT, asm=CLEAN_ASM, sta=TIMING)
    check("and a clean map report leaves the verdict alone",
          code == 0 and "map     : read" in lines, (code, lines))

    # a failed map is a verdict of its own: a flow that stopped in analysis
    # never writes the fitter's verdict, and the map's own line says so
    failed_map = ("Info: Quartus Prime Analysis & Synthesis was "
                  "unsuccessful. 2 errors, 0 warnings\n")
    code, lines = looked(maprpt=failed_map, fit=CLEAN_FIT, asm=CLEAN_ASM,
                         sta=TIMING)
    check("a failed map is not clean", code == 1, (code, lines))
    code, lines = looked(
        maprpt="Info: Analysis & Synthesis was successful. 0 errors, 0"
               " warnings\n", sta=TIMING)
    check("and a successful map alone is not a verdict", code == 2,
          (code, lines))

    check("slacks reads each kind under its own name",
          qs.slacks(TIMING) == {"setup": "-8.313", "hold": "0.244"},
          qs.slacks(TIMING))
    check("the pulse width keeps its full name",
          qs.slacks("Worst-case minimum pulse width slack is 1.5")
          == {"minimum pulse width": "1.5"},
          qs.slacks("Worst-case minimum pulse width slack is 1.5"))

    found = qs.error_lines("Error: a\nWarning: b\nCritical Warning (188026)"
                           ": c\n")
    check("error_lines takes Error and the 188026 warning",
          found == ["Error: a", "Critical Warning (188026): c"], found)

    buf_in, buf_err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(buf_in), \
                contextlib.redirect_stderr(buf_err):
            qs.main(["--not-an-option"])
        code = None
    except SystemExit as stopped:
        code = stopped.code
    check("a bad option exits 3, not 2", code == 3, code)

    return cases.finish("test_quartus_status")


if __name__ == "__main__":
    sys.exit(main())
