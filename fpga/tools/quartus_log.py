#!/usr/bin/env python3
"""Read a Quartus log or report the way this folder's tools need it.

Quartus pads its logs with NUL bytes, so a pattern can be present in a file
and still not match until the padding is stripped. Two readers here had
their own idea of that: one stripped the NULs and one did not, and a padded
report then read as nothing at all. This is the one copy, so the two cannot
drift apart again.

  from quartus_log import read
  text, present = read(path)

`present` is False for a path that is empty or cannot be read, which is how
a caller tells "nothing written yet" from "everything read was blank".
"""


def read(path):
    """Whole file, NUL padding stripped. Returns (text, present)."""
    if not path:
        return "", False
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        return "", False
    return raw.replace(b"\x00", b"").decode("utf-8", "replace"), True
