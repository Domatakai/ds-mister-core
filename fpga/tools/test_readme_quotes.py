#!/usr/bin/env python3
"""Self-test for the README-quote reader.

The cases are snippets rather than the real README: what matters is that a
verdict is read from the command above it, that prose is not mistaken for
output, and that a count that moved is reported.

  python fpga/tools/test_readme_quotes.py

One line per case; exits 1 if any of them fails.
"""

import sys

import readme_quotes
import selftest

cases = selftest.Cases()
check = cases.check


def main():
    got = readme_quotes.quoted(
        "python tools/test_x.py\n# test_x: PASS (3 cases)\n")
    check("a verdict is read under its command",
          got == {"python tools/test_x.py": "test_x: PASS (3 cases)"}, got)

    # the paragraph above a command is a comment too, and is not output
    got = readme_quotes.quoted(
        "# the guards test themselves\npython tools/check_x.py\n"
        "# check_x: PASS\n\n# 6. a bench\niverilog -o /tmp/tb a.sv\n"
        "vvp /tmp/tb\n# tb_a: PASS\n")
    check("prose is not mistaken for output",
          got == {"python tools/check_x.py": "check_x: PASS",
                  "vvp /tmp/tb": "tb_a: PASS"}, got)

    # a step that quotes numbers above its verdict is documented by its
    # verdict, which is the last line it prints
    got = readme_quotes.quoted(
        "vvp /tmp/tb_dma\n# 8 units: 112 cycles\n# tb_dma: PASS\n")
    check("the verdict under the numbers wins",
          got == {"vvp /tmp/tb_dma": "tb_dma: PASS"}, got)

    # a bench's banner is a verdict too, and carries the count of checks
    got = readme_quotes.quoted(
        "vvp /tmp/tb_sysio\n# TB SYS IO PASS (53 checks)\n")
    check("a bench banner is a verdict",
          got == {"vvp /tmp/tb_sysio": "TB SYS IO PASS (53 checks)"}, got)

    got = readme_quotes.quoted(
        "python tools/check_osd.py   # cap 600: rows\n# check_osd: PASS\n")
    check("a cap comment is not part of the command",
          got == {"python tools/check_osd.py": "check_osd: PASS"}, got)

    got = readme_quotes.quoted(
        "iverilog -o /tmp/tb a.sv \\\r\n  rtl/a.sv\r\nvvp /tmp/tb\r\n"
        "# tb_a: PASS\r\n")
    check("a continuation is not a command", list(got) == ["vvp /tmp/tb"],
          got)

    quotes = {"python tools/test_x.py": "test_x: PASS (3 cases)"}
    quiet = readme_quotes.missing("python tools/test_x.py",
                                  ["test_x: PASS (3 cases)"], quotes)
    check("a quote the step still prints is quiet", quiet == "", quiet)
    said = readme_quotes.missing("python tools/test_x.py",
                                 ["test_x: PASS (4 cases)"], quotes)
    check("a count that moved is reported",
          "test_x: PASS (3 cases)" in said and "(4 cases)" in said, said)
    unquoted = readme_quotes.missing("python tools/other.py", [], quotes)
    check("a command README does not quote is not compared", unquoted == "",
          unquoted)

    # a bench's banner is matched by its first words, so a stale count is
    # reported beside the line the bench actually prints
    banner = {"vvp /tmp/tb_sysio": "TB SYS IO PASS (53 checks)"}
    said = readme_quotes.missing("vvp /tmp/tb_sysio", ["TB SYS IO PASS"],
                                 banner)
    check("a stale banner count names the line printed",
          "(53 checks)" in said and "but this step printed TB SYS IO PASS"
          in said, said)

    # two verdict-shaped comments under one command: only the last is
    # compared with a run, so the other is a line nothing checks
    got = readme_quotes.doubled(
        "vvp /tmp/tb_dup\n# tb_dup: PASS\n# tb_dup: FAIL\n")
    check("a command quoting two verdicts is reported",
          got == {"vvp /tmp/tb_dup": ["tb_dup: PASS", "tb_dup: FAIL"]}, got)

    got = readme_quotes.doubled(
        "vvp /tmp/tb_one\n# 8 units: 112 cycles\n# tb_one: PASS\n")
    check("numbers above a verdict do not make it doubled", got == {}, got)

    # a count that moved is rewritten where it is written, and the line of
    # numbers above a verdict is not the quote
    text = ("python tools/test_x.py\n# test_x: PASS (3 cases)\n"
            "vvp /tmp/tb_dma\n# 8 units: 112 cycles\n# tb_dma: PASS\n")
    fixed = readme_quotes.rewrite(
        text, {"python tools/test_x.py": "test_x: PASS (4 cases)"})
    check("a stale count is rewritten in place",
          "# test_x: PASS (4 cases)" in fixed
          and "# test_x: PASS (3 cases)" not in fixed, fixed)
    check("and the numbers above a verdict are left alone",
          "# 8 units: 112 cycles" in fixed and "tb_dma: PASS" in fixed,
          fixed)
    check("a rewrite with nothing stale changes nothing",
          readme_quotes.rewrite(text, {}) == text, "")
    crlf = "python tools/test_x.py\r\n# test_x: PASS (3 cases)\r\n"
    fixed = readme_quotes.rewrite(
        crlf, {"python tools/test_x.py": "test_x: PASS (4 cases)"})
    check("a CRLF transcript keeps its endings",
          fixed == "python tools/test_x.py\r\n"
          "# test_x: PASS (4 cases)\r\n", repr(fixed))

    # and the real block the suite runs, which is what preflight compares
    real = readme_quotes.quoted(readme_quotes.snippet())
    check("the real README quotes the guards",
          "python tools/test_check_generated.py" in real,
          sorted(real)[:3])
    check("every quote has a verdict's shape",
          all(readme_quotes.VERDICT.match(v) for v in real.values()), real)
    check("the real README quotes one verdict per command",
          readme_quotes.doubled(readme_quotes.snippet()) == {}, real)

    return cases.finish("test_readme_quotes")


if __name__ == "__main__":
    sys.exit(main())
