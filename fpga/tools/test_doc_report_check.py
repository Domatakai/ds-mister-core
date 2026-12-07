#!/usr/bin/env python3
"""Self-test for the figures checker's parsing and rewriting.

`format_like` is what --fix writes back into the document, so its cases are
the shapes AREA.md carries: grouped digits, a sign the document shows, and an
integer claim whose value is negative. `parse_sta` keeps the per-clock blocks
apart, which is what lets one claim name one clock's slack.

  python fpga/tools/test_doc_report_check.py

One line per case; exits 1 if any of them fails.
"""

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import doc_report_check as drc
import selftest

cases = selftest.Cases()
check = cases.check

# quartus_sta repeats the message code on every row of a block, so a row the
# parser can use puts the slack in the third field of a line carrying it
HEADER = "Info (332119): Slack TNS Clock"
ONE_CLOCK = HEADER + "\nInfo (332119): -8.313 -1234.500 emu|u_pll\n"
TWO_CLOCKS = (HEADER + "\nInfo (332119): -8.313 -1234.500 emu|u_pll\n"
              + HEADER + "\nInfo (332119): 0.244 0.000 emu|u_pll\n")


def parsed(text, pad=False):
    """parse_sta over a report written from `text`, then removed again.

    `pad` writes it the way Quartus does: every byte followed by a NUL.
    """
    data = text.encode("utf-8")
    if pad:
        data = b"".join(bytes([byte]) + b"\x00" for byte in data)
    handle = tempfile.NamedTemporaryFile("wb", suffix=".rpt", delete=False)
    try:
        handle.write(data)
        handle.close()
        return drc.parse_sta(handle.name)
    finally:
        if not handle.closed:
            handle.close()
        os.unlink(handle.name)


def main():
    check("a grouped slack keeps its grouping and sign",
          drc.format_like("-8,123.456", -8123.456) == "-8,123.456",
          drc.format_like("-8,123.456", -8123.456))
    check("a leading plus survives the rewrite",
          drc.format_like("+0.250", 0.25) == "+0.250",
          drc.format_like("+0.250", 0.25))
    check("and three places are kept without a sign",
          drc.format_like("0.244", 0.2446) == "0.245",
          drc.format_like("0.244", 0.2446))
    check("a grouped integer keeps its commas",
          drc.format_like("4,143", 4143) == "4,143",
          drc.format_like("4,143", 4143))
    # the integer branch used to prefix the sign onto a body that already
    # carried it, which writes "--12" into the document
    check("a negative integer takes one minus, not two",
          drc.format_like("-12", -12) == "-12",
          drc.format_like("-12", -12))
    check("and a grouped negative integer the same",
          drc.format_like("-3,000", -3000) == "-3,000",
          drc.format_like("-3,000", -3000))

    found = parsed(TWO_CLOCKS)
    check("each block is kept under its own section",
          found["clocks"][("setup", "emu|u_pll")] == (-8.313, -1234.5)
          and found["clocks"][("hold", "emu|u_pll")] == (0.244, 0.0),
          found["clocks"])

    summaries = parsed("Worst-case setup slack is -8.313\n"
                       "Worst-case hold slack is 0.244\n"
                       "Worst-case minimum pulse width slack is 1.500\n")
    check("the worst-case lines are numbers",
          summaries["setup"] == -8.313 and summaries["hold"] == 0.244,
          summaries)
    check("the pulse width is filed as pulse",
          summaries["pulse"] == 1.5, summaries)

    # a sixth block is past the five the sections name, so it is dropped
    six = "".join(HEADER + "\nInfo (332119): 1.000 0.000 c%d\n" % n
                  for n in range(6))
    check("only the five sections are kept", len(parsed(six)["clocks"]) == 5,
          len(parsed(six)["clocks"]))
    check("one block is not nothing", len(parsed(ONE_CLOCK)["clocks"]) == 1,
          parsed(ONE_CLOCK)["clocks"])

    # the reader this tool shares with quartus_status strips the NULs Quartus
    # pads reports with; this tool's own copy did not, and a padded report
    # parsed as empty
    padded = parsed(TWO_CLOCKS, pad=True)
    check("a NUL-padded report still parses",
          padded["clocks"][("setup", "emu|u_pll")] == (-8.313, -1234.5),
          padded["clocks"])

    blob = {"clocks": {("setup", "emu|u_pll"): (-8.313, -1234.5)}}
    check("a claim finds its clock by name",
          drc.resolve("slack@setup:u_pll", blob) == -8.313,
          drc.resolve("slack@setup:u_pll", blob))
    check("and can ask for the total instead",
          drc.resolve("tns@setup:u_pll", blob) == -1234.5,
          drc.resolve("tns@setup:u_pll", blob))
    check("a clock that is not there resolves to nothing",
          drc.resolve("slack@hold:u_pll", blob) is None,
          drc.resolve("slack@hold:u_pll", blob))

    check("grouping does not make two equal numbers differ",
          drc.same_value("45,936.820", 45936.82), "grouped")
    check("a clock stamp compares without its colons",
          drc.same_value("12:34:56", "123456"), "stamp")
    check("and a real difference is still seen",
          not drc.same_value("45,936.821", 45936.82), "0.001 apart")

    return cases.finish("test_doc_report_check")


if __name__ == "__main__":
    sys.exit(main())
