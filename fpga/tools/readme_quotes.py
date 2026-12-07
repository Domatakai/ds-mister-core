#!/usr/bin/env python3
"""The verdicts the README quotes under its commands.

The Simulation snippet is a transcript: every command is followed by the
lines it is documented to print, and that is where this tree writes down
how many cases each checker has. Nothing compared those numbers with a
run, so each one was edited by hand when a case was added -- and a stale
count is the one claim a reader has no way to check.

`quoted()` reads the block `run_benches.py` runs and returns, for each
command that quotes a verdict, that line. `missing()` asks whether a step
still prints it, which is the comparison preflight makes for every step it
runs at no extra cost: the step has just printed its own output.

`doubled()` names a command that quotes two verdicts. Only the last one is
what `quoted()` returns, so the other would be a transcript line nothing
ever compares with a run -- and a reader cannot tell which one is the
step's output. One command, one verdict.

  python fpga/tools/readme_quotes.py     # what the snippet quotes

Only a comment shaped like a verdict counts: `name: PASS` or `name: FAIL`
with an optional count after it, and the benches' banner form, `TB NAME
PASS`. Prose between commands is a comment too, so counting every comment
after a command would make the next paragraph that command's output.
"""

import os
import re
import sys

import run_benches

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

VERDICT = re.compile(r"^[A-Za-z0-9_.\-]+:\s*(?:PASS|FAIL)\b"
                     r"|^TB\s+\S.*\b(?:PASS|FAIL)\b")
RUNS = ("python ", "iverilog ", "vvp ", "cd ")


def snippet(root=ROOT):
    """The block of commands the suite runs, as the documentation has it."""
    with open(os.path.join(root, "README.md"), encoding="utf-8") as handle:
        return run_benches.snippet(handle.read().replace("\r\n", "\n"))


def reads(text):
    """command -> every verdict line the README quotes under it, in order.

    A command is a line that runs something; the verdict-shaped comments
    after it, before the next command, are what it is documented to print.
    The numbers a step prints above its verdict are comments too, but they
    are not verdict-shaped and so are not quotes.
    """
    out, command = {}, None
    for line in text.split("\n"):
        said = line.strip()
        if not said:
            continue
        if said.startswith("#"):
            quoted_line = said.lstrip("#").strip()
            if command and VERDICT.match(quoted_line):
                out.setdefault(command, []).append(quoted_line)
            continue
        if said.startswith(RUNS):
            # a `# cap N` comment belongs to the runner, not to the command
            command = re.sub(r"\s+#.*$", "", said).rstrip("\\").strip()
    return out


def quoted(text):
    """command -> the verdict line the README quotes under it.

    The last one wins, which is the verdict of a step that also quotes a
    line of numbers above it; `doubled()` reports a command where that
    rule dropped a second verdict.
    """
    return {command: lines[-1] for command, lines in reads(text).items()}


def doubled(text):
    """command -> its quotes when it quotes more than one verdict.

    Only the last is compared with the run, so the other is a transcript
    line nothing checks and a reader cannot attribute. It is reported
    rather than silently resolved, because the snippet is the record of
    what each step prints.
    """
    return {command: lines for command, lines in reads(text).items()
            if len(lines) > 1}


def missing(command, lines, quotes):
    """What to say when `lines` no longer prints README's quoted verdict.

    The step's own line for the same verdict is named beside it, so a count
    that moved is visible as a number rather than as a missing quote.
    """
    want = quotes.get(command)
    if want is None or want in lines:
        return ""
    head = re.match(r"^(.*?)\s+(?:PASS|FAIL)\b", want)
    name = head.group(1) if head else want
    said = next((line for line in lines if line.startswith(name)), "")
    if not said:
        return "README.md quotes %s, which this step no longer prints" % want
    return "README.md quotes %s, but this step printed %s" % (want, said)


def rewrite(text, fixes):
    """`text` with the quoted verdict under each command replaced.

    `fixes` maps a command to the line a run just printed. The line it
    replaces is the one `quoted()` reads, so a stale count is corrected
    in place and a step's line of numbers above its verdict is left
    alone. The document's line endings are kept as they arrive.
    """
    old = quoted(text)
    out, command = [], None
    for line in text.split("\n"):
        said = line.strip()
        if not said:
            out.append(line)
            continue
        if said.startswith("#"):
            if (command in fixes
                    and said.lstrip("#").strip() == old.get(command)):
                indent = line[:len(line) - len(line.lstrip())]
                end = "\r" if line.endswith("\r") else ""
                out.append("%s# %s%s" % (indent, fixes[command], end))
            else:
                out.append(line)
            continue
        if said.startswith(RUNS):
            command = re.sub(r"\s+#.*$", "", said).rstrip("\\").strip()
        out.append(line)
    return "\n".join(out)


def rewrite_file(fixes, path=None):
    """Rewrite README.md's quotes; how many lines changed."""
    path = path or os.path.join(ROOT, "README.md")
    with open(path, encoding="utf-8", newline="") as handle:
        text = handle.read()
    new = rewrite(text, fixes)
    if new == text:
        return 0
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(new)
    return sum(1 for a, b in zip(text.split("\n"), new.split("\n"))
               if a != b)


def main():
    text = snippet()
    quotes = quoted(text)
    doubles = doubled(text)
    for command in sorted(quotes):
        print("%-58s %s" % (command, quotes[command]))
    for command in sorted(doubles):
        print("%s quotes %d verdicts: %s"
              % (command, len(doubles[command]),
                 ", ".join(doubles[command])))
    print("\nreadme_quotes: %d verdict(s) quoted, %d command(s) doubled"
          % (len(quotes), len(doubles)))
    if doubles:
        print("readme_quotes: FAIL (a command quotes more than one verdict)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
