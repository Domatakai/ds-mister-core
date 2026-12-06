#!/usr/bin/env python3
"""What the OSD bench prints and what the module says, without a run.

The constants a run is driven with, the parsing of `sys/osd.v` and of the
bench's own lines, and the claims made about them: the row model, the
picture under the overlay, and the record of the shipped design that
check_osd_align.py compares the module against before it builds. Nothing
here starts a simulator -- the runner imports this and adds the build,
the simulations and the prose that ties the two halves together.
"""

import functools
import io
import os
import re
import sys

FPGA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OSD = os.path.join(FPGA, "sys", "osd.v")
PATCH = os.path.join(FPGA, "docs", "osd-cut.patch")
TB = os.path.join(FPGA, "tb", "tb_osd_align.sv")

WIDTHS = [512, 640]
SHIFT = (WIDTHS[1] - WIDTHS[0]) // 2
LINES = 60            # the frame the bench runs unless a check needs taller
TALL = 260            # tall enough for one OSD row per line, 64 of them
WIDE = 480            # tall enough to take the multiscan 1 branch
ROWS_WIDTH = 320      # the rows do not depend on the line width, and 320
                      # wide is a third less simulation than 512
ROWS = (LINES, 128, 129, TALL, 319, 320, WIDE, 639, 640, 960, 1279, 1280)
QUICK_ROWS = (LINES, 319, 320)    # what --quick still asks of the rows: the
                                  # `half` branch and both sides of the
                                  # first threshold, for less than 960 alone
SETTLE = 1            # frames before the menu is enabled, in the bench
FRAMES = 4            # frames the menu registers run for, in the bench


VIDEO = 0xFFFFFF      # the bar the video runs drive into din
MARK_AT = 40          # where it starts in the line, left of the overlay
MARK_W = 32           # and how many pixels it is
EDGE_AT = 376         # a second bar, this one starting inside the overlay
BAND_AT = 200         # a bar wholly inside it: none of it survives as video
GROUND = 0x000000     # what the overlay is drawn over in the bar runs
DIM = 0x080808        # a dark level for the colour sweep: every OSD_COLOR
                      # value gives it a different composite

POWER_UP = [
    ("\treg  [1:0] osd_en;", "\treg  [1:0] osd_en = 2'b00;"),
    ("\treg        f1;", "\treg        f1 = 1'b0;"),
    ("\treg        osd_start;", "\treg        osd_start = 1'b0;"),
    ("reg  [2:0] osd_de;", "reg  [2:0] osd_de = 3'b000;"),
]

CONTROL = [
    ("one pixel late", ("- 1'd1;", "- 1'd0;")),
    ("one pixel early", ("- 1'd1;", "- 2'd2;")),
]

ROW = re.compile(r"^line (\d+) de (\d+) osd (\d+) first (-?\d+) last (-?\d+)$")
EDGE = re.compile(r"^left_edge (-?\d+) width (\d+) drawn (\d+)$")
VROW = re.compile(
    r"^video line (\d+) de (\d+) mk (\d+) bg (\d+) osd (\d+) mfirst"
    r" (-?\d+) mlast (-?\d+) first (-?\d+) last (-?\d+) oval ([0-9a-f]+)"
    r" vary (\d+)$")


def osd_colour():
    """The module's OSD_COLOR, as the number the mixing rule uses."""
    found = re.search(r"parameter\s+OSD_COLOR\s*=\s*3'd(\d+)",
                      osd_source())
    if not found:
        sys.exit("check_osd_align: no OSD_COLOR in %s" % OSD)
    return int(found.group(1))


@functools.lru_cache(maxsize=None)
def osd_source():
    """`sys/osd.v`, read once: it cannot change while a run is going."""
    return read(OSD)


def osd_height():
    """The module's OSD_HEIGHT, the number of rows the overlay has."""
    found = re.search(r"localparam\s+OSD_HEIGHT\s*=\s*12'd(\d+)",
                      osd_source())
    if not found:
        sys.exit("check_osd_align: no OSD_HEIGHT in %s" % OSD)
    return int(found.group(1))


def osd_width():
    """The module's OSD_WIDTH, the number of pixels the overlay covers."""
    found = re.search(r"localparam\s+OSD_WIDTH\s*=\s*12'd(\d+)",
                      osd_source())
    if not found:
        sys.exit("check_osd_align: no OSD_WIDTH in %s" % OSD)
    return int(found.group(1))


def osd_thresholds():
    """The module's `v_cnt` comparison points, which pick the multiscan."""
    return [int(x) for x in re.findall(r"\bv_cnt\s*<\s*(\d+)", osd_source())]


# The shipped design's own numbers: `OSD_HEIGHT`, `OSD_WIDTH`, `OSD_COLOR`
# and the four `v_cnt` comparisons in sys/osd.v. Every expectation these two
# halves are checked against is derived from them, so moving one moves the
# expectation with it and nothing would fail. They are recorded here as well:
# the shipped design is a claim, and a change to it has to be made twice, once
# in the module and once in this file.
HEIGHT = 64
WIDTH = 256
COLOUR = 4
LADDER = [320, 640, 960, 1280]


def check_shipped(problems):
    """The module is the shipped design: its overlay, colour and ladder.

    Called before the first build. Every expectation below comes out of the
    same four values, so a change to one would move them with it and pass;
    asking here means the run stops before it spends a minute simulating a
    design it already knows is not the shipped one.
    """
    got = (("rows", osd_height(), HEIGHT),
           ("pixels", osd_width(), WIDTH),
           ("OSD_COLOR", osd_colour(), COLOUR),
           ("ladder", osd_thresholds(), LADDER))
    moved = ["%s %r, shipped %r" % (name, now, was)
             for name, now, was in got if now != was]
    if moved:
        # only what moved: naming all four buries the one that changed
        problems.append("the module is not the shipped design: %s"
                        % "; ".join(moved))
        return False
    say("ok   the module is the shipped design: %d rows of %d pixels,"
        " OSD_COLOR %d, `v_cnt` at %s"
        % (got[0][1], got[1][1], got[2][1],
           "/".join(str(t) for t in got[3][1])))
    return True


def composite(video, colour):
    """What the module makes of a picture pixel under the overlay.

    `nrdout1` is `{osd_pixel, osd_pixel, OSD_COLOR[n], din[..]}` per channel:
    the overlay keeps the top five bits of the video, drops the low three and
    forces the two top bits. Keeping the low bits is not a detail -- it is
    what makes this a picture and not a fill.
    """
    out = 0
    for i in range(3):
        src = (video >> (16 - 8 * i)) & 0xFF
        bit = (colour >> (2 - i)) & 1
        out |= (0xC0 | (bit << 5) | (src >> 3)) << (16 - 8 * i)
    return out


def picture(trace):
    """The video run's lines, as dictionaries."""
    out = []
    for line in trace.splitlines():
        found = VROW.match(line.strip())
        if found:
            out.append({
                "de": int(found.group(2)), "mk": int(found.group(3)),
                "bg": int(found.group(4)), "osd": int(found.group(5)),
                "mfirst": int(found.group(6)), "mlast": int(found.group(7)),
                "first": int(found.group(8)), "last": int(found.group(9)),
                "oval": int(found.group(10), 16),
                "vary": int(found.group(11))})
    return out


def video_rows(result, what, problems):
    """The drawn lines of a video run, and the lag it reports.

    Both picture checks need the same two things and have the same two ways
    of being handed nothing, which is why they ask here instead: a run that
    drew no line, and a run whose trace carries no `lag`.
    """
    lag = result["lag"]
    rows = [r for r in picture(result["out"]) if r["osd"]]
    if not rows:
        problems.append("%s: no line drew the overlay" % what)
        say("FAIL %s: no line drew the overlay" % what)
        return None
    if lag is None:
        problems.append("%s: the run does not report the picture's lag" % what)
        say("FAIL %s: no lag in the trace" % what)
        return None
    return lag, rows


def picture_fill(result, expected, what, problems, level=VIDEO):
    """A line of one video value under the overlay: is the video kept?

    The picture trails the harness's window by the run's own lag, so the
    line's first columns still carry the blank's last `din` and the line's
    own last pixel lands past `de_out`. The lag is the bench's number,
    printed once per run; this is the only check that consumes it as a
    position rather than a distance.
    """
    got = video_rows(result, what, problems)
    if got is None:
        return
    lag, rows = got
    wide = osd_width()
    bad = [r for r in rows
           if r["osd"] != wide or r["vary"] or r["oval"] != expected
           or r["bg"] != lag or r["mk"] != r["de"] - r["osd"] - r["bg"]
           or r["mfirst"] != lag or r["mlast"] != r["de"] - 1]
    if bad:
        problems.append("%s: %d line(s) disagree with the composite"
                        % (what, len(bad)))
        say("FAIL %s: %r" % (what, bad[0]))
        return
    say("ok   %s: outside the overlay every pixel is still %06x -- but the"
        " %d column(s) before the line's first picture pixel -- inside it"
        " every pixel is %06x, so the low five bits of the picture survive"
        % (what, level, lag, expected))


def picture_bar(result, expected, what, problems, mark_at=MARK_AT, taps=0):
    """A bar of video under the overlay: the line's counts and the distance.

    The bar's output columns are `mark_at + lag + taps` for `MARK_W` columns,
    so a bar that starts left of the overlay and one that starts inside it
    are the same check. `overlap` is how much of the bar the overlay covers:
    that many of its pixels carry `expected` instead of the video, which is
    what the bench's `vary` counts, and the rest of the bar is still the bar.
    Returns overlay start minus bar start, or None if the line disagrees.
    """
    got = video_rows(result, what, problems)
    if got is None:
        return None
    lag, rows = got
    wide = osd_width()
    lo = mark_at + lag + taps
    hi = lo + MARK_W - 1

    def overlap(r):
        return max(0, min(hi, r["last"]) - max(lo, r["first"]) + 1)

    def first_mark(r):
        # the bar's start unless the overlay covers it, in which case the
        # first MARK pixel is the one past the overlay's right edge
        return lo if lo < r["first"] else r["last"] + 1

    def disagrees(r):
        over = overlap(r)
        if (r["osd"] != wide or r["mk"] != MARK_W - over
                or r["vary"] != over or r["oval"] != expected
                or r["bg"] != r["de"] - r["osd"] - r["mk"]):
            return True
        if over == MARK_W:
            # the whole bar is under the overlay: nothing survives as video
            return r["mfirst"] != -1 or r["mlast"] != -1
        return r["mfirst"] != first_mark(r) or r["mlast"] != hi

    bad = [r for r in rows if disagrees(r)]
    if bad:
        problems.append("%s: %d line(s) disagree with the composite"
                        % (what, len(bad)))
        say("FAIL %s: %r" % (what, bad[0]))
        return None
    gaps = sorted({r["first"] - r["mfirst"] for r in rows})
    if len(gaps) != 1:
        problems.append("%s: the overlay's distance from the picture moves"
                        % what)
        return None
    return gaps[0]


def rows_model(lines):
    """How many lines the overlay covers and where its run starts.

    `half` makes `osd_vcnt` step by two, so a frame no taller than twice
    `OSD_HEIGHT` carries half as many lines; above that, multiscan k repeats
    each OSD row over k+1 lines. The start is the module's own
    `(v_cnt - osd_h) >> 1` read as a line index. Both come from the module:
    `osd_height()` and `osd_thresholds()` parse it.
    """
    rows_h = osd_height()
    if lines <= 2 * rows_h:
        height = rows_h // 2
    else:
        step = len([t for t in osd_thresholds() if t <= lines])
        height = rows_h * (step + 1)
    return (lines - height) // 2, height


def osd_rows(result, lines, what, problems):
    """Which output lines the overlay covers: one centred contiguous run.

    The module doubles the OSD up when the frame is no taller than twice
    `OSD_HEIGHT` -- `half` makes `osd_vcnt` step by two -- so such a frame
    carries half as many rows at two OSD rows per line, and a taller one
    carries all of them one per line. In both cases the run starts at
    `(lines - height) >> 1`, which is the module's own `(v_cnt - osd_h) >> 1`
    read as a line index, and no line outside a run carries the overlay.
    """
    rows = row_list(result)
    drawn = [r for r in rows if r[1]]
    if not drawn:
        problems.append("%s: no line carried the overlay" % what)
        say("FAIL %s: no line carried the overlay" % what)
        return
    start, height = rows_model(lines)
    runs, begin, prev = [], drawn[0][0], drawn[0][0]
    for li, _, _, _ in drawn[1:]:
        if li != prev + 1:
            runs.append((begin, prev))
            begin = li
        prev = li
    runs.append((begin, prev))
    # row 0 is the single line the bench runs before the first frame, so a
    # frame's first active line is li = 1 + k * lines
    bad = [r for r in runs if r[1] - r[0] + 1 != height
           or (r[0] - 1) % lines != start]
    if bad:
        problems.append("%s: a run is not %d rows from line %d of the frame"
                        % (what, height, start))
        say("FAIL %s: runs %r" % (what, bad[:2]))
        return
    drawn_frames = frames_of(drawn, lines)
    # the bench enables the OSD one frame before its last FRAMES, so the
    # frames above are the bench's own arithmetic as well
    want = [SETTLE + FRAMES - 1, SETTLE + FRAMES]
    if drawn_frames != want:
        problems.append("%s: the bench's own last two frames are %r, the"
                        " overlay is drawn on %r" % (what, want, drawn_frames))
        say("FAIL %s: frames %r, the bench expects %r"
            % (what, drawn_frames, want))
        return
    shapes = {(r[1], r[2], r[3]) for r in drawn}
    wide = osd_width()
    if len(shapes) != 1 or list(shapes)[0][0] != wide:
        problems.append("%s: the drawn rows do not all cover %d pixels"
                        % (what, wide))
        say("FAIL %s: rows differ: %r" % (what, sorted(shapes)[:3]))
        return
    lit, first, last = list(shapes)[0]
    say("ok   %s: %d run(s) of %d rows from line %d, %d..%d on each, drawn"
        " on frames %r where the enable is high"
        % (what, len(runs), height, start, first, last, drawn_frames))


def bench_ok(result, what, problems):
    """The bench's own verdict: a run that fails itself is not evidence."""
    if result["pass"]:
        return
    problems.append("%s: the bench itself fails" % what)
    say("FAIL %s: the bench itself fails" % what)


def row_list(result):
    """The trace's rows as (line, osd, first, last) tuples."""
    out = []
    for line in result["rows"]:
        found = ROW.match(line.strip())
        if found:
            out.append((int(found.group(1)), int(found.group(3)),
                        int(found.group(4)), int(found.group(5))))
    return out


def frames_of(rows, lines):
    """The frame each row belongs to, in order and without repeats."""
    out = []
    for r in rows:
        f = ((r[0] - 1) // lines) + 1
        if not out or out[-1] != f:
            out.append(f)
    return out


def columns(trace):
    """What the overlay covered on each line: (osd, first, last).

    The `de` count is left out on purpose: where the overlay drew is the
    claim, and how many clocks the harness counted to say so is not.
    """
    out = []
    for line in trace:
        found = ROW.match(line)
        if found:
            out.append(tuple(int(found.group(i)) for i in (3, 4, 5)))
    return out


def read(path):
    with io.open(path, "r", newline="") as f:
        return f.read()


def write(path, text):
    with io.open(path, "w", newline="") as f:
        f.write(text)




def say(line):
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    sys.exit("osd_align_model: this file is imported by check_osd_align.py")