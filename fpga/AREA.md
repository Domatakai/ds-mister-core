# Area budget: fitting the NDS core on the DE10-Nano's A6

Measured from a full compile of the tree as it stood on 2026-10-31
(`quartus_sh --flow compile NDS`, Quartus 17.0.0, device `5CSEBA6U23I7`, run
from `/tmp/ndsfull` because the fitter needs a path outside OneDrive), from
the `quartus_map` pass that precedes it, and from standalone `quartus_map`
probes of the candidate rewrites. Device capacities were read from a trivial
fit on the same part, not from a datasheet.

## The budgets at the 2026-10-31 baseline

| resource | used | device | headroom |
|---|---|---|---|
| ALMs needed (mapper) | 57,207 | 41,910 | **−15,297 (137%)** |
| ALMs used (fitter, last fit) | 58,065 | 41,910 | **−16,155 (139%)** |
| combinational nodes (ALUTs) | 82,280 | 83,820 | 1,540 (98.2%) |
| registers | 53,431 | 83,820 | 30,389 (64%) |
| DSP blocks | 96 | 112 | 16 (86%) |
| M10K bits | 1,877,683 | 5,662,720 | 3,785,037 (33%) |
| I/O pins | 143 | 314 | 171 (46%) |

These rows are the baseline this file was started from, when the design did
not fit; they are not the current state. The area fits now -- the slot-2 pak
build at the end of this file reports 39,119 ALMs and 4,157 of 4,191 LABs at
`SEED 2`, stamp 261115 -- so read the table above as where the cut ladder
began and the rungs below as how far it has come. The 38,881 ALMs and 4,157
LABs quoted here earlier were the 2026-11-09 rebuild, three features back;
they are the figure that section records for that date, not for this tree.

41,910 ALMs each give two combinational nodes and two registers, so the LUT and
register limits are the same 83,820. The node count is now *under* that limit —
82,280, 1,540 spare — so the mapper's `170011` check passes and the fitter
reaches placement. What it runs out of there is LABs: 57,207 ALMs is 5,721
LABs' worth against the device's 4,191, and the last full compile of this
configuration, made before the ARM9 read-port and decode changes, had its
fitter count 5,883 after placement. A LAB holds ten ALMs, so those are the same
statement, and the gap at the mapper's count is 15,297 ALMs — 27% of the
design.

Those mapper rows were re-measured on 2026-11-07 with no macros: 57,207 ALMs,
82,280 ALUTs, 53,431 registers, 1,877,683 memory bits and 143 pins. The numbers
they replace -- 58,325 / 83,296 / 53,805 / 1,873,331 / 145 -- predate the ARM9
read-port and decode changes, and the fitter row above is the last full fit of
the default configuration, which was made before either change.

That last compile stops at the fitter, in its own words:

```
Error (170012): Fitter requires 5883 LABs to implement the design, but the device contains only 4191 LABs
Error (11802): Can't fit design in device.
```

That is 26:26 into the flow and it comes after placement, so the number in it
is the fitter's own post-placement count, not a pre-flight estimate. The timing
analyzer still never runs: there is no Fmax for this build, only the mapper's
numbers above.

Nothing else is close to its budget. Pins are *not* a constraint and never
were: 143 of the 314 I/O the part exposes, 46%, so the periphery has 171 spare
pins. PLLs are 3 of 6. DSPs are 96 of 112 — they were over at 124 until item 1
serialised the geometry engine's matrix multiply. The 33% memory figure is the
mapper's bit count against 5.66 Mbit; a failed fit allocates no blocks, so the
`0 / 553` in its summary is not a usage number. What does not fit is logic.

This file started from a pre-item baseline of 141,879 combinational ALUTs,
68,515 registers and 124 DSP blocks — 169% of the device's logic and 111% of
its DSPs. Every figure below is measured against that start, and the rows above
are where the items left it.

## The project was mapping itself for speed

`NDS.qsf` asked for `OPTIMIZATION_MODE "HIGH PERFORMANCE EFFORT"` and
`OPTIMIZATION_TECHNIQUE SPEED` while also setting
`PHYSICAL_SYNTHESIS_COMBO_LOGIC_FOR_AREA`. The design is area-starved, so those
worked against the third. Mapping the *same sources* twice, changing only the
optimisation assignments, measures what they were costing:

| | speed | area | change |
|---|---|---|---|
| combinational ALUTs | 84,130 | **83,245** | −885 |
| ALMs needed | 59,346 | **58,384** | −962 |
| registers | 54,092 | 53,704 | −388 |
| DSP blocks | 96 | 96 | — |
| block memory bits | 1,873,204 | 1,873,331 | +127 |

Those figures are the measurement that setting produced, not the design
today: the cart read cache since added +84 ALUTs, +90 registers and +5 ALMs.


The qsf now asks for area — `OPTIMIZATION_MODE "BALANCED"`,
`OPTIMIZATION_TECHNIQUE AREA`, `ALM_REGISTER_PACKING_EFFORT HIGH`,
`SYNTH_TIMING_DRIVEN_SYNTHESIS OFF` — with no RTL change, and
`tools/run_benches.py` is 33/33 either way. Those 885 nodes are what turns the
`170011` check from a wall into a pass: the fit now fails one stage later, on
LABs, which is the wall this file has been describing all along.

`QII_AUTO_PACKED_REGISTERS MINIMAL_AREA` is rejected as an illegal value by
Quartus 17.0, which is why the register packing comes from
`ALM_REGISTER_PACKING_EFFORT` alone.

Two further levers were measured and rejected.
`ALLOW_ANY_RAM_SIZE_FOR_RECOGNITION` and `ALLOW_ANY_ROM_SIZE_FOR_RECOGNITION`
both on map to **83,608 nodes and 58,539 ALMs** — worse than the area build by
363 nodes and 155 ALMs — so no small memory is hiding in this design. Switching
off the other two speed-only features,
`PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION` and
`ROUTER_LCELL_INSERTION_AND_LOGIC_DUPLICATION`, changes nothing that matters:
fitted on its own the design still needs **5,883 LABs**, exactly the count it
needs with them on, and placement preparation stretches from under 18 minutes
to 21:51. Neither setting is in the qsf.

A third lever was measured and rejected. The two engine-facing palette copies
are 16 bits wide, but an engine reads BGR555 and never looks at bit 15, so the
fitter was already deleting that bit from both RAMs (`14320` on `ram_block1a15`
of each). Declaring the copies 15 bits wide says the same thing in the source
and does clear those two notes plus the `14284` header that carried them,
taking the log from 53 warnings to 49 -- with registers (53,805) and block
memory (1,873,331 bits) exactly where they were. It also maps to **83,409
combinational ALUTs against 83,296**, +113, so the explicit width costs logic
that the optimiser's version did not. The palette stays 16 bits.

## What it would take to fit (measured)

The device needs 16,474 ALMs back. Rather than projecting the cuts, the design
now has switches for them: `NDS_NO_3D`, `NDS_NO_CHEAT` and `NDS_NO_SPU` compile
the 3D pipeline, the cheat engine and the SPU out of `NDS.sv` and tie their
ports off. Each row below is a real `quartus_map` on `5CSEBA6U23I7` with the
committed area settings, the macro passed on the command line:

| build | ALMs | ALUTs | registers | DSP | vs A6 |
|---|---|---|---|---|---|
| full (the committed default) | 58,325 | 83,296 | 53,805 | 96 | 139% |
| `NDS_NO_3D` | 54,220 | 78,095 | 46,448 | 74 | 129% |
| `NDS_NO_3D` + `NDS_NO_CHEAT` + `NDS_NO_SPU` | **48,427** | **70,198** | **38,751** | **66** | **116%** |

Those two reduced rows predate the cart read cache and the per-game overclock
lookup; the default row above is the current measurement of all of it.


### The 3D path, measured with the perspective divide (2026-12-13)

Two `quartus_map` runs on this tree, both with the other four switches as
`NDS.qsf` sets them, so the only difference between them is the 3D pipeline:

| build | ALMs | ALUTs | registers | DSP | memory bits |
|---|---|---|---|---|---|
| `NDS_NO_3D` (the release) | 37,931 | 55,070 | 34,814 | 66 | 2,644,299 |
| 3D in, frame clear | 48,146 | 72,393 | 43,496 | 106 | 3,432,971 |
| difference | **+10,215** | **+17,323** | **+8,682** | **+40** | **+788,672** |

The ALM column is the mapper's estimate of the ALMs needed, the figure a fit
inherits; the fitted release needs 40,283 ALMs for the same row. The second
row used to be a probe: with `NDS_NO_3D` absent, `quartus_map` stopped at the
depth buffer's 49,152-iteration reset loop
(`Error (10106): ... loop must terminate within 5000 iterations`) and the
probe deleted the loop. On 2026-12-13 the frame clear replaced it -- the
frame-start pulse starts a sweep that writes the far value into all 49,152
entries, one a cycle -- so the row above is a plain map of the tree.

**The full flow does not fit.** `build.bat` on a scratch `.qsf` with
`NDS_NO_3D` removed maps in 9 min 7 s, then the fitter stops after 11 min 45 s
of placement preparation:

```
Error (170012): Fitter requires 4925 LABs to implement the design,
but the device contains only 4191 LABs
Error (11802): Can't fit design in device.
```

The release uses 4,191 of 4,191 LABs, so keeping the path costs 734 LABs more
than the device has: it needs a larger part, or 734 LABs taken out of the
rest of the design first. Map to map, the +10,215 ALMs carry the perspective
divide's 33-step divider, the 16-product vertex transform and the
rasteriser's clip flag and depth DDA. The memory jump is the 96 KB depth
buffer, 49,152 halfwords, and the registers are the divider and the queue.

Six cuts are in the tree now, and each round was mapped and fitted:

* The matrix stack, 8 levels to 2 (4,096 flip-flops), and the rasteriser's
  vertex queue, 16 entries to 4 (1,728). Both are harmless until a game
  pushes the third matrix or queues a fifth vertex.
* The composite matrix, 64 bits to 40 (4.12, so ±2^27 units).
* The 1/w divider's remainder, 65 bits to 40; w is under 2^24 here.
* The depth accumulator, 64 bits to 40 (16.16, so ±2^23 depth units).
* The edge functions: doubled coordinates 32 bits to 16, the edge spans to
  15, and the three functions to 28. Twenty-four bits would overflow for a
  vertex at the ±2048 px input limit -- two products of 8192 x 4607 reach
  75 million, which needs 27 bits -- and the benches fail on the off-screen
  triangle at that width.

| | full 3D | after the six cuts | change |
|---|---|---|---|
| ALMs needed (map) | 48,146 | 45,482 | **-2,664** |
| combinational ALUTs | 72,393 | 68,143 | -4,250 |
| registers | 43,496 | 40,365 | -3,131 |
| DSP blocks | 106 | 116 | +10 |
| LABs the fitter needs | 4,925 | 4,634 | **-291** |

The cuts close 291 of the 734 LABs, 40%, at 9.2 ALMs to a LAB, and leave the
design 443 LABs over the device's 4,191. Ten more DSP blocks are used because
the narrower multipliers map into DSPs instead of LUTs. The remaining
candidates at the same rate need about 4,100 more ALMs: the rasteriser's
combinational 1/S divide in setup, which is the largest single piece left,
and then the multiplier sharing.

The cuts sit under `NDS_NO_3D` as well, so the release does not pay for them.
The tree that carries all six, `bb54f7e05b49`, fitted at both seeds
(`nds-div-s4` and `nds-div-s2b` in `fits.csv`): 4,191 LABs, 40,283 and 40,325
ALMs,
4,037,796 and 4,079,660 bytes, -5.300 and -4.969 ns of setup, +0.038 and
-0.526 ns of `pll_hdmi` -- the divide rows to the byte, because the release
compiles the path out. The +10,215 ALMs above are what the first release that
keeps the path will pay.

### The 1/S divide, measured (2026-12-13)

Setup divides once a triangle, `(1 << 32) / S` with 32 fraction bits, and that
divide was combinational: a 64-bit divider the fitter had to place. It now
takes the 33-step restoring divider the geometry engine already uses, in a new
`S_DIV` state, and `S_PLANE` latches the depth plane one clock later so the
multiplies see the fresh inverse. The cost is 33 clocks a triangle.

| | six cuts | serial 1/S | change |
|---|---|---|---|
| ALMs needed (map) | 45,482 | 43,246 | **-2,236** |
| combinational ALUTs | 68,143 | 63,376 | -4,767 |
| registers | 40,365 | 40,515 | +150 |
| DSP blocks | 116 | 124 | +8 |
| LABs the fitter needs | 4,634 | 4,429 | **-205** |

205 LABs, at 10.9 ALMs a LAB, so the divide closes more of the gap than the
four width cuts did (146) and leaves 238 LABs over at that point.
`tb_raster_engine` and `tb_3d_path` pass with it, and it is in the tree now:
`S_DIV` adds no output the benches can see, only the 33 setup clocks a
triangle.

What those clocks cost, case 22 of `tb_raster_engine`: 6,144 4x4 triangles
(3,072 quads, one a 4x4 cell) tile the whole screen, 61,440 pixels in
515,208 clocks from the first vertex to idle. That is 83 clocks a triangle,
33 of them in `S_DIV`, so the divide is 39.3% of the time a game spends on
small polygons. The count includes the vertex feed and the drain at both
ends, from the 4-deep queue's own back-pressure. Case 23 covers the same
screen with twelve 64x64 squares instead -- 24 triangles, 49,920 pixels in
152,329 clocks, 6,347 clocks a triangle and the divide 0.5% of it -- and
case 24 sits between them with 192 16x16 squares: 384 triangles, 52,224
pixels in 183,433 clocks, 477 clocks a triangle and the divide 6.9%. The
cost is per triangle, not per pixel: 83 clocks for ten pixels, 477 for 128
and 6,347 for 2,080, so the share falls 39.3%, 6.9%, 0.5% as the polygons
grow. That run also counts the clocks in each rasteriser state, so case
25 can price the fixed cost before a triangle's first pixel as one
figure: 46 of the 83, which is one clock of setup, 33 of divide, nine for
the edge sums and three to scale the depth plane. The other 37 are 35 of
fill and 2 of idle gaps.

The frame clear changed the same way and read the same. Tree `d745ade02436`
fitted at both seeds (`nds-fc-s4` and `nds-fc-s2` in `fits.csv`) gives 4,191
LABs, 40,283 and 40,325 ALMs, 4,037,796 and 4,079,660 bytes, -5.300 and -4.969
ns of setup, and +0.038 and -0.526 ns of `pll_hdmi`: the divide rows to the
byte, because the sweep sits in the rasteriser the release compiles out, and
the seed policy's red seed-2 exception stands as before.

### The depth plane's products, shared (2026-12-14)

Setup multiplies three 64x40 products by the same 1/S: the depth at the first
fill pixel, its step in x and its step in y. They stood side by side in
`S_PLANE`; they now share one multiplier, one a clock over three clocks. The
geometry engine already shares its one multiplier (item 1), so this is the
multiplier sharing the sections above name as the next candidate. Both rows
below are one `quartus_map` and the `quartus_fit` that follows it, on a
scratch copy with `NDS_NO_3D` removed and the other macros as `NDS.qsf` sets
them.

| | serial 1/S | shared plane | change |
|---|---|---|---|
| ALMs needed (map) | 43,246 | 42,757 | **-489** |
| combinational ALUTs | 63,376 | 62,430 | -946 |
| registers | 40,515 | 40,522 | +7 |
| DSP blocks | 124 | 126 | +2 |
| LABs the fitter needs | 4,429 | 4,374 | **-55** |

55 LABs at 8.9 ALMs a LAB, so the path is 183 LABs over the device's 4,191
rather than 238, and `tb_raster_engine` and `tb_3d_path` pass with it. The
DSP count rises by two, which is the wrong way: the cut trades LUTs for DSP
blocks on a part that has 112 of them, and the fit still stops in placement
preparation with `Error (170012)`.

The two extra clocks show on all three bench runs: 75 clocks a triangle on
the 4x4 screen against 73, 469 against 467 at 16x16 and 6,338 against 6,336
at 64x64. The divide's share of a small triangle falls to 43.5% without the
work shrinking, because the total it is measured against grew.

### The edge sums, shared too (2026-12-14)

The nine products behind the depth numerator and its two slopes shared
nothing: three 28x32 sums for N and six 64x32 for dN/dx and dN/dy, beside
the three 64x40 scalings the row above had already shared. One multiplier
now covers all twelve. A new `S_WSUM` state walks the nine, one a clock,
and keeps the three sums in registers; `S_PLANE` then walks the same unit
three more times. Both rows are one `quartus_map` and the `quartus_fit`
that follows it, on the same kind of scratch copy as the row above.

| | plane shared | nine sums shared | change |
|---|---|---|---|
| ALMs needed (map) | 42,757 | 42,605 | **-152** |
| combinational ALUTs | 62,430 | 62,281 | -149 |
| registers | 40,522 | 40,738 | +220 |
| DSP blocks | 126 | **103** | **-23** |
| LABs the fitter needs | 4,374 | 4,351 | **-23** |

23 LABs, so the path is 160 LABs over the device's 4,191 rather than 183.
The saving that matters is elsewhere: 23 DSP blocks go back, and the path
sits under the part's 112 for the first time. The price is 220 registers
for the three sums and eight clocks a triangle. The bench reads 83 clocks
a triangle on the 4x4 screen, 477 at 16x16 and 6,347 at 64x64, with setup
now 46 of the 83: one clock of setup, nine for the edge sums, 33 of divide
and three to scale the plane. `tb_raster_engine` and `tb_3d_path` pass,
and the bench counts eight rasteriser states now, not seven.

### The cut ladder, measured (2026-11-01)

Two more switches price the coarse cuts the ranked list could not deliver:
`NDS_ONE_SCREEN` compiles engine B out (one renderer answers both screens, the
bottom pixel coming back blank) and `NDS_NO_SWI_HLE` compiles the shared BIOS
SWI bank out (every BIOS call then vectors to the absent BIOS, so that rung is
a measurement only, never a product). Each row is one clean `quartus_map` on
`5CSEBA6U23I7` with the committed area settings and the macros in a scratch
`.qsf`; the first two rows re-measure the older table above on today's tree.

| build | ALMs | ALUTs | registers | vs A6 (41,910 ALMs) |
|---|---|---|---|---|
| full (committed default) | 58,325 | 83,296 | 53,805 | 139% |
| + `NDS_NO_3D` | 54,170 | 78,143 | 46,549 | 129% |
| + `NDS_NO_CHEAT` `NDS_NO_SPU` | 48,545 | 70,479 | 38,852 | 116% |
| + `NDS_ONE_SCREEN` | 42,061 | 60,838 | 31,058 | 100.4% |
| + `NDS_NO_SWI_HLE` | **40,905** | **58,975** | **30,248** | **97.6%** |

The second 2D engine is the largest single item left once the 3D pipeline is
gone: 6,484 ALMs and 9,641 ALUTs, an eighth of the design, which is why the
shared-renderer item was worth chasing. Taking it brings the mapper to 100.4%
and the last rung to 97.6% -- but the mapper's percentage is not the verdict.
Fitted for real, that deepest rung still does not go on the device:

```
Error (170012): Fitter requires 4245 LABs to implement the design, but the
                device contains only 4191 LABs
```

**4,245 LABs against 4,191: 54 over, 1.3%.** So no combination of the five
switches fits, and the configuration that comes closest is already a 2D,
single-screen, silent core without cheats or BIOS calls -- a different product,
not a trimmed one. The remaining 54 LABs (~540 ALMs of LAB capacity) would have
to come out of the framework -- one OSD, the scanline filter, the shadowmask,
the MIDI link -- rather than out of the core.

### The framework rung, measured (2026-11-01)

So the last 54 LABs were sought in the framework, using switches the framework
already carries in `sys/sys_top.v` rather than editing RTL: `MISTER_DISABLE_YC`
removes the YC/S-Video output path and `MISTER_DISABLE_ALSA` removes ALSA
audio. Neither is defined in the default build, so the default numbers in this
file are untouched. Stacked on the deepest core rung:

| rung | switches | ALMs | ALUTs | regs | DSP | of device |
|---|---|---|---|---|---|---|
| core deepest | five core switches | 40,905 | 58,975 | 30,248 | 65 | 97.6% |
| t5 | + `MISTER_DISABLE_YC` | 40,780 | 58,580 | 29,976 | 63 | 97.3% |
| t6 | + `MISTER_DISABLE_ALSA` | 40,500 | 58,146 | 29,287 | 63 | 96.6% |

Both cuts are real in the netlist and not just in the settings: `yc_out`
references in the map report fall from 154 to 2, `alsa` from 18 to 4, and the
register count drops 268 then 689. The extra `Warning (14320)` lines are the
synthesized-away nodes of the disabled paths, which is also why these rungs
report 124 warnings instead of the default 53 -- nothing was filtered to get
there.

Fitted for real, t6 still does not go on the device:

```
Error (170012): Fitter requires 4216 LABs to implement the design, but the
                device contains only 4191 LABs
```

**4,216 against 4,191: 25 over, down from 54.** So the two framework switches
are worth 405 ALMs and 29 LABs -- 29 of the 54 the core was short, and the
remaining 25 would have to come from removing an OSD, the scanline filter or
the shadowmask outright. The framework is not spare capacity: it is already
mostly floorplan and PLL, and the parts that do compress are the ones the
picture depends on. A bitstream for the A6 remains out of reach at this feature
set; a larger device or a cut in the core is the decision.

### The framework video rung, measured (2026-11-01)

Three more switches, all in `sys/sys_top.v` and all default-off, put the
framework's cosmetic and overlay blocks behind bypasses that carry the module's
own latency -- 5 clocks for the shadowmask, 3 for the scanline filter, 4 for
the VGA OSD -- so the picture keeps its alignment instead of shifting by a few
pixels:

| switch | what stops being built | entity cost in the t6 report (ALUTs / regs) |
|---|---|---|
| `MISTER_DISABLE_SHADOWMASK` | the mask multiply on the HDMI path | 254 / 248 |
| `MISTER_DISABLE_SCANLINES` | the scanline filter on the analog path | 39 / 6 |
| `MISTER_DISABLE_OSD_VGA` | the menu overlay on the analog output | 859 / 540 |

Those entity figures are in context, from the `sys_top` hierarchy of the t6 map
report. The same table says where the rest of the framework sits: `ascal` 2,826
ALUTs and 4,451 registers, the HDMI OSD 849 and 540, `audio_out` 1,599,
`pll_hdmi_adj` 732, `pll_cfg_hdmi` 284, `vga_out` plus `vga_scaler_out` 520.
Which is why the numbers below are 815 ALMs and not the ~1,000 the earlier
projection guessed: the two OSDs and the scaler are the only framework blocks
that are large, and two of the three cuts here are small blocks the picture
barely notices.

All three switches on top of t6:

| build | ALMs | ALUTs | regs | warnings | of device |
|---|---|---|---|---|---|
| t6 | 40,500 | 58,146 | 29,287 | 124 | 96.6% |
| t9, t6 plus the three bypasses | 39,685 | 56,717 | 28,422 | 126 | 94.7% |

The netlist says the 815 ALMs came from exactly those three modules and nothing
else: in the t9 report `shadowmask:HDMI_shadowmask` falls from 77 references to
0, `scanlines:VGA_scanlines` from 21 to 0 and `osd:vga_osd` from 179 to 0,
while `osd:hdmi_osd` stays at 159 and `ascal` keeps every one of its logic
blocks, with only its mention count in the report moving (800 to 863) as the
hierarchy around it shifts. The warning count is 126 against t6's 124, and not
because anything was suppressed: `Warning (10036)` appears three times for
`io_osd_vga`, `shadowmask_data` and `shadowmask_wr` (assigned, never read, now
that their consumers are gone), and one `Warning (276027)` inferred-RAM notice
drops out.

At default settings the fitter places but does not route: peak interconnect
93.1% overall and 99.0% on the horizontal channels, `Warning (16684)` then
`Warning (16618)` with the routing phase terminated and `Critical Warning
(188026)` after 3h13m, and no bitstream. Eighteen free LABs were enough to
place and not enough to route.

The fitter's own remedy fixes it. With
`FITTER_AGGRESSIVE_ROUTABILITY_OPTIMIZATION Always` and `SEED 2`, placement
still clears the gate at 4,173 LABs, routing then completes in 01:20:34 and the
fit succeeds in 01:50:47 at **4,177 of 4,191 LABs** with peak interconnect
88.8% overall / 87.6% horizontal / 93.1% vertical -- `Quartus Prime Fitter was
successful. 0 errors, 20 warnings`. The assembler produces a 3,813,556-byte
`NDS.rbf` with 0 errors and 0 warnings: the first bitstream this ladder has
produced.

It does not close timing at these constraints, and that is the honest state of
that build; the section below measures what fixing the clock groups does to
those numbers. Setup is short in five domains, worst the `emu` clock (67.03
MHz) at **-19.413 ns** with -96.4 us of TNS; `FPGA_CLK1_50` is -14.203,
`FPGA_CLK2_50` -11.573, `h2f_user0_clk` (100 MHz) -8.310 and the 148.54 MHz
HDMI clock -7.973, all short as well. Hold is reported at -53.667 ns on the
24.58 MHz audio clock, which is too large to be a real hold violation at that
period: that number means unrelated clocks are being analysed together, and it
needs its own investigation before it is trusted in either direction. Recovery
is -1.700 on `emu`; removal and minimum pulse width are clean.

No earlier rung produced a timing report, so none of this is a known regression
-- it is simply the first measurement of the design's timing at all, and it
says the next problem is closing timing on a 99.7%-full device, not finding
more LABs.

The guards are also inert where it counts. Mapped with no macro defined, the
design produces 83,296 ALUTs, 58,325 ALMs, 53,805 registers, 96 DSP blocks and
53 warnings -- identical to the baseline recorded before these switches
existed, so the three guards change nothing about the shipped build.

### Decoupling the core's clock, measured (2026-11-01)

The framework SDC already decouples each PLL's `divclk` from the 50/100 MHz
clocks with `set_clock_groups -exclusive`, but its glob expected an instance
named `pll`; this core's is `emu|u_pll`, so its 67.03 MHz clock was left out
and TimeQuest timed about 120k HPS-bridge paths as synchronous -- 101,956
emu-to-`FPGA_CLK1_50` paths alone, while the other PLLs sat on "false path"
rows. `hps_io` runs on `clk_sys` and the bridge it talks to runs on
`FPGA_CLK2_50`, so the crossing is asynchronous by construction, which is why
the framework cuts it on its own side. Widening the glob to `*|*pll|pll_inst|`
makes the existing intent cover this core. Nothing else changed: same macros,
same seed 2, same aggressive routability.

| build | setup worst | setup TNS | hold worst | LABs | interconnect | fit |
|---|---|---|---|---|---|---|
| before† | -19.413 (emu) | -96,426.996 | -53.667 (audio) | 4,177 | 88.8/87.6/93.1 | 01:50:47 |
| after (t11) | -8.339 (emu) | -45,936.820 | +0.203 (hdmi) | 4,160 | 84.2/83.1/91.3 | 00:45:25 |
| 2026-11-08 | -8.325 (emu) | -53,336.764 | +0.238 (hdmi) | 4,138 | 83.0/82.3/89.7 | 00:53:59 |

Routing fell from 01:20:34 to 00:21:25 because the router no longer tries to
make unrelated clocks meet, the assembler still reports 0 errors and 0 warnings
and wrote a 3,718,564-byte `NDS.rbf`, and the fitter's warning count drops from
20 to 18. The 2026-11-08 row is that build plus two measured changes: the save
file's load path, which costs 8 LABs and 0.816 ns on its own, and
`PLACEMENT_EFFORT_MULTIPLIER 4.0`, which gives back 9 LABs and 0.680 ns. That
build fitted at 4,159 of 4,191 LABs. The CRT video modes then cost 27 LABs and
0.039 ns -- four output timings in `video_timing` plus the 240p placements in
`screen_composer` -- so the tree now fits at **4,186 of 4,191 LABs**, 5 spare.
The Slot-2 RAM expansion pak built at **4,181 of 4,191 LABs**, 10 spare — five
fewer than the CRT tree, which is placement luck rather than a saving — with
setup at -8.354 ns (0.160 ns better), TNS -44,563.505, hold +0.226, peak
interconnect 86.8/85.9/91.6 and a 3,730,440-byte `NDS.rbf`.

Removing the adder from the pak address does not pay. The pak sits at
0xA00000, one 25-bit add above `{3'd0, a[22:1]}`; since 8 MB is exactly a
quarter of the chip's 16 MB, a base of 0xC00000 turns the address into the
concatenation `{1'b0, 2'b11, a[22:1]}`, ends the pak on the chip's last
halfword, 0xFFFFFF, and lets both SDRAM sequences share one high-halfword
mux. Three fitter seeds were tried against it and none placed tighter than
the adder. Seed 2 put it in 4,183 of 4,191 LABs and then abandoned routing on
congestion (`Error (16618)`, 02:22:07 of fitting, no successful final
attempt); seed 3 used 4,188 LABs and 31,789 registers, placed in 8:44 and
gave up routing in 8:28 (`Error (170143)`, 00:47:53 in total); seed 4 placed
in 17:24 and was still routing after 3 h 00, 928 CPU-minutes in, when the
sweep was stopped. At 99% LAB occupancy the adder costs less than the
placement noise -- the adder build was 4,181 -- so the adder stays and this
build is the one above.

### The firmware shadow's written flag fits in its own RAM (2026-11-06)

The SPI firmware shadow at 3FE00h/3FF00h kept the 512 bytes in one block RAM
and a separate `fw_written[511:0]` bitmap saying which of them had been
written since reset: 502 flip-flops in the netlist, plus the 512-way read mux
that selecting one bit of it needs. The flag is worth one bit -- the array is
9 bits wide, `{written, byte}`, so the bitmap rides in the block RAM the bytes
already occupy, and the mux goes with it.

| build | ALMs | registers | LABs | peak interconnect | setup worst | setup TNS | rbf | fit |
|---|---|---|---|---|---|---|---|---|
| pak tree† | 39,729 | 31,179 | 4,181 | 86.8/85.9/91.6 | -8.354 | -44,563.505 | 3,730,440 | 00:50:53 |
| flag in the shadow RAM | 39,083 | 30,691 | **4,154** | 79.8/78.8/83.8 | -8.376 | -41,728.820 | 3,764,604 | 00:46:36 |

The map says the flag landed where it was meant to: registers fall 502 while
block memory bits rise by exactly 512, so the bit went into the block instead
of being rebuilt in logic. The saving is larger than 502 flops are worth on
their own, because the array's read mux goes with them, and it is real: 27
LABs is three times the +-9 LAB spread placement alone produces here. That is
the difference from the register-duplication experiment above, where 1,637
registers vanished and no LAB did: those duplicates shared ALMs the logic
already occupied, while these sat in register-only ALMs and dragged a 512-way
mux behind them.

Setup is 0.022 ns worse and TNS 2,835 better, hold improves to +0.251 and peak
interconnect falls from 86.8% to 79.8%: the tree now has 37 spare LABs where it
had 10. `tb_spi` and `tb_main_bus` pass unchanged. The first attempt failed the
bench for a reason worth keeping: with the flag in the array, an unwritten
entry's flag is whatever the RAM holds, and being initialised in hardware is
not being initialised in simulation, so the bench read X where the device reads
0. The array is now explicitly initialised to zero.

### Spending the spare LABs on the emu path did nothing measurable (2026-11-06)

The LABs the flag change freed invited an attempt at the domain that still
misses: emu setup is -8.376 ns against a 14.917 ns period. The worst twenty
setup paths in the fresh report are all one shape -- they start at a bit of
`arm9_core|regs` and end at the operand mux, 13 logic levels and 22.420 ns of
data delay, of which 11.846 ns (53%) is interconnect and 10.574 ns is cell
delay. It is the register file's read, not the 64-bit multiply the section
above blames.

`PHYSICAL_SYNTHESIS_EFFORT EXTRA` is the assignment that spends area to
shorten exactly such a path, and it was the one physical-synthesis knob not
already in `NDS.qsf` (retiming, combinational logic and asynchronous
pipelining are all on). Measured against the shipping build it changes
nothing: the same LAB count, the same slack and TNS, and a bitstream of the
same size -- the signature of an inert setting rather than a small win. It is
reverted.

The reason no setting helps is in the source: `rread()` is a function over a
plain 16x32 flop array and the core calls it at 47 sites, so every `regs` bit
fans out into 47 separate 16-way mux trees. Only a structural change -- one
shared read port, or a copy of the array per port -- reduces that; the first
is a large refactor of the state machine and the second costs far more than
the 37 spare LABs. Neither is a knob.

### The register-file read ports (2026-11-06)

The obvious repair was one shared read port. The core has none to share:
three sites read two different registers in the same cycle -- the Thumb
load/store register offset, the long multiply-accumulate pair and MUL's two
operands -- and LDRD/STRD (`Rd`, `Rd+1`), SMLALxy and the long multiply each
need four distinct registers in one cycle, so the smallest set that keeps one
instruction per cycle is four ports, not one.

All 47 read sites now go through four ports (`rp_a`..`rp_d`) and `rread` is
gone. Each port's index is decoded from `state` and `insn` alone, which is the
part that makes it work: the machine assigns its temporaries with blocking
assignments inside the clocked block, so an index written there would be read
a delta too late. The ARM side needed almost no branch tests -- Rn 19:16, Rm
3:0, Rs 11:8 and Rd 15:12 are every field an ARM read comes from, so those are
the defaults and only the halfword group's Rd+1 is an override. Thumb reads
three-bit fields and does need a table.

Measured against the same ten-macro map: `arm9_core` falls from 18,126 to
17,522 ALUTs and the design from 56,441 to 55,403, with the register count
unchanged at 2,471 -- nothing went dead, which a pinned-index experiment
would have hidden. That is 604 ALUTs of the 3,875 a pinned index releases:
the four 32-bit 16:1 muxes and their decode cost 3,271, so most of the
theoretical prize is the price of having ports at all rather than of having
eleven mux trees.

`tb_arm9` (109 checks), `tb_main_bus` and `tb_spi` pass, but they do not
cover every branch: checking the 48 sites against the decode caught a Thumb
format-4 ALU operand that had been left reading `Rd` twice, which `tb_arm9`
passes because its Thumb program never uses that form with two different
registers. That gap wants a directed test before the next change here.

Fitted for real, the tree lands at **4,143 of 4,191 LABs**, 48 spare: setup
-8.313 ns on `emu` (0.063 ns better than before the change), hold +0.250, a
3,718,564-byte `NDS.rbf`, and the same 18 fitter warnings with 0 errors from
both the fitter and the assembler. The LAB count moves less than the ALUT count
suggests, and the reports say why: total registers rise from 30,691 to 31,996,
because the fitter duplicates register bits to keep the four shared muxes'
fanout down, and peak interconnect rises from 79.8/78.8/83.8 to 87.9/86.7/91.5.
So the ports do take the reads from eleven mux trees to four, but synthesis
spends most of the saved logic on that duplication and the router, and the net
is 11 LABs, 0.063 ns and a 46 KB smaller bitstream for a fit that takes 18
minutes longer.

Every domain passed except setup, and the failing set had shrunk to the core
itself: `pll_hdmi` was -0.061 ns with -0.061 of TNS and the emu domain at
-8.313 with -41,728.820, while `h2f_user0_clk` was +3.793, `FPGA_CLK1_50` at
+7.062, `FPGA_CLK2_50` at +9.728, `pll_audio` at +14.082 and `FPGA_CLK3_50` at
+18.801. Hold was positive in every domain (worst +0.251), recovery at +3.439,
removal at +0.917 and minimum pulse width at +1.065.

So the remaining deficit is inside the 67.03 MHz domain, which no constraint
can fix: it is design work in the core, and the -53.667 ns hold figure that
looked impossible was the same constraint mistake seen from the other side.

### The operand-form bench's decoder fixes (2026-11-07, rebuilt 2026-11-09)

`tb_arm9`'s program E drives every Thumb and ARM operand-encoding form with a
different register in every field, so a read port that decodes the wrong field
stores a value the bench can see. It failed five real decode gaps, fixed in the
RTL rather than worked around in the bench:

- the register-shift data-processing forms (`dp_rshift`, and the multiply group
  that shared its predicate) no longer take `UND`;
- the halfword/media gate is `insn[24] && !insn[23] && !insn[20]`, so the forms
  that had been falling into the single-transfer decode reach their own one;
- Thumb format 8 (immediate offset) scales imm5 by a word, not a byte;
- Thumb LDMIA decodes at `insn[15:12] == 4'b1100`, with bit 11 choosing load or
  store;
- single data transfer gained `sdt_sh`, so a shifted register offset
  (`ldr r12,[r8,r9,lsl #1]`) is no longer treated as an immediate offset.

The committed design makes this reproducible: the after row is `HEAD`, the
before row is `HEAD` with the same hunk from `arm9_core.sv` applied in
reverse (`git show 291b41f -- rtl/cpu/arm9_core.sv | git apply -R -p2`),
and both ran `quartus_map` with the pinned stamp 261108:

| build | ALMs needed | ALUTs | registers | DSP | M10K bits | warnings |
|---|---|---|---|---|---|---|
| before the fixes | 38,439 | 55,624 | 28,156 | 63 | 1,800,523 | 127 |
| after the fixes | 38,732 | 56,043 | 28,155 | 63 | 1,800,523 | 127 |
| delta | +293 | +419 | -1 | 0 | 0 | none new |

The `arm9_core` entity carries 18,001 ALUTs against 17,594, so the decoder
costs 407 of the 419 ALUTs the fixes add design-wide. The register count does
not move: 2,471 in the entity and 28,155 in the design against 28,156, which
is what a decode fix should look like -- no state was added, so the extra
logic is the terms the old predicates had folded away. The 127 mapper
warnings are 17 distinct message ids in the same counts on both sides, and
the map has 0 errors.

The surrounding sections still quote the working tree the fixes were first
measured on -- 56,002 ALUTs and 28,049 registers after them -- so their
deltas compare among themselves; the committed design measures 221 ALUTs
higher before the fixes and 41 higher after.

Fitted at `PLACEMENT_EFFORT_MULTIPLIER 4.0`, the same ten macros no longer
close. Two runs of `quartus_fit` on the same mapped database (38:47 and 46:19)
both place the design -- 4,040 of 4,191 LABs, 38,707 ALMs, 30,581 registers,
peak interconnect 80.1/82.5/89.2 -- and then abandon routing: `16684` reports
an exceedingly large amount of congestion, `16618` terminates the routing
phase, critical warning `188026` says the design did not route, and `11802`
ends the fit with 2 errors and 22 warnings. No `NDS.rbf` and no timing report
come out of that configuration.

The effort changes no mapped logic: `quartus_map` puts this database at
38,726 ALMs and 28,155 registers. At `PLACEMENT_EFFORT_MULTIPLIER 8.0` --
seed 2, the same ten macros and the same aggressive routability -- it fits.
Placement takes 13:54 and routing 08:33, the fit ends at 00:53:59 with 0
errors and 18 warnings, the assembler adds 0 errors and 0 warnings, TimeQuest
0 errors, and the build uses 4,138 of 4,191 LABs (53 spare), 38,654 ALMs,
32,510 registers, peak interconnect 83.0/82.3/89.7,
and writes a 3,783,032-byte `NDS.rbf`.

| ten-macro build | LABs | spare | setup (`emu`) | setup TNS | hold | rbf |
|---|---|---|---|---|---|---|
| 2026-11-06, effort 4.0 (the 2026-11-08 row above) | 4,143 | 48 | -8.313 | -47,647.790 | +0.250 | 3,718,564 |
| 2026-11-07, effort 8.0 | 4,126 | 65 | -8.403 | -46,613.591 | +0.256 | 3,761,748 |
| 2026-11-08, effort 8.0, rumble pak | 4,122 | 69 | -9.006 | -52,072.394 | +0.245 | 3,745,296 |
| 2026-11-08 later, effort 8.0, microphone ADC | 4,138 | 53 | -8.325 | -53,336.764 | +0.238 | 3,783,032 |

None of these four rows can be rebuilt to the numbers shown from the
committed tree: they all ran before the stamp was pinned (2026-11-09),
so the `BUILD_DATE` each carried is not in the repository -- and that
constant moves the fit, as the 261031-against-261108 difference above
shows. The 2026-11-06 row also needs `PLACEMENT_EFFORT_MULTIPLIER 4.0`,
which `NDS.qsf` no longer sets (`2f75cc4` moved it to 8.0). The two
2026-11-08 rows' features are still in the tree (`rumble` in
`main_bus.sv`, `mic_adc` in `rtl/input/`), so their logic rebuilds; only
their fit figures do not.

The microphone row was rebuilt to check that reading: `6f925da`'s tree,
the same RTL with the ten macros committed, staged with the later pin
mechanism and 261108 substituted for its clock date, fits at 4,157 of
4,191 LABs with setup -8.210 and TNS -49,244.967, hold +0.250, and
writes a 3,764,100-byte `NDS.rbf` with sha256 `a4adcf37...`. Every
figure is the committed design's and none is the row's -- 19 more LABs
than the 4,138 recorded, 1,597 more fitted registers (34,107 against
32,510), 0.115 ns better setup, 4,091.797 of TNS, and 18,932 bytes
smaller -- the same 19 LABs and 1,597 registers this file prices as the
cost of one build stamp, measured here on a tree that predates the pin.

The rumble row was rebuilt the same way: `17492a1` with the ten macros
appended as `6f925da` commits them, the later pin mechanism and 261108.
It fits at 4,118 of 4,191 LABs (73 spare) with setup -8.752, TNS
-58,562.464, hold +0.250, and a 3,735,040-byte `NDS.rbf` (sha256
`f747b986...`). The row's 4,122 LABs, -9.006, -52,072.394, +0.245 and
3,745,296 bytes are not reproduced: 4 LABs fewer, 0.254 ns better setup,
6,490.070 more TNS, 0.005 better hold and 10,256 bytes smaller. This
tree is not the committed design -- 143 pins against 144, the microphone
ADC's line absent -- so unlike the microphone row it lands somewhere of
its own, and its fit takes 01:25:59.

### Timing-driven synthesis scoped to the ARM9 core (2026-11-11)

The area profile switches timing-driven synthesis off for the whole
design: `NDS.qsf` line 29 has carried
`set_global_assignment -name SYNTH_TIMING_DRIVEN_SYNTHESIS OFF` since
`469b4ae` (2026-10-31), and this file prices that area profile as
deliberate. The one untried fitter lever was to turn it back on for the
single entity that owns the worst cone:

```
set_instance_assignment -name SYNTH_TIMING_DRIVEN_SYNTHESIS ON \
    -to "emu:emu|arm9_core:arm9"
```

Mapping the committed tree with and without that line moves the estimate
by six ALMs and 125 combinational ALUTs out of about 38,700 and 56,000:
38,732 ALMs, 56,043 combinational ALUTs and 28,151 registers without it,
38,726, 56,168 and 28,151 with. The setting reaches the netlist, which
`PHYSICAL_SYNTHESIS_EFFORT EXTRA` did not.

Two full flows of one tree -- `d720637`, stamp 261108, the ten macros,
`PLACEMENT_EFFORT_MULTIPLIER 8.0`, nothing else differing -- price it:

| scoped timing-driven synthesis | LABs | fitted regs | setup (`emu`) | setup TNS | hold | rbf |
|---|---|---|---|---|---|---|
| off, the committed setting | 4,157 | 34,107 | -8.210 | -49,244.967 | +0.250 | 3,764,100 |
| on for `arm9_core` | 4,138 | 32,612 | -8.325 | -53,336.764 | +0.238 | 3,783,032 |

It saves 19 LABs and 1,495 fitted registers, and lowers peak
interconnect from 87.2/85.9/91.1 to 83.0/82.3/89.7. It costs 0.115 ns of
worst setup slack, 4,091.797 of TNS, 0.012 ns of hold and 18,932 bytes
of bitstream, and does not shorten the cone: the path this file traced,
`insn[1]` through the read port, shifter and ALU into `regs[11][11]`,
moves the wrong way. Scoped to `arm9_core` the setting is a loss, so
`NDS.qsf` is unchanged and still maps the design with timing-driven
synthesis off.

The off row is the committed design figure for figure: 4,157 LABs,
-8.210, -49,244.967 and a 3,764,100-byte `NDS.rbf` with sha256
`a4adcf37...`, as the 261108 rebuild recorded above.

The on row lands on the 2026-11-08 microphone row's 4,138 LABs, -8.325,
-53,336.764 and 3,783,032 bytes, at stamp 261108 -- which that row did
not carry -- and with 32,612 fitted registers against the row's 32,510.
Two different inputs reaching the same four figures is not explained
here. Nor does this pair show what the row held: its tree was never
committed, and the stamp attribution above is an inference from a
difference, not a controlled pair. What the pair does show is that 19
LABs, 0.115 ns and 4,091.797 of TNS can move at a fixed stamp from a
synthesis setting, so a fitted figure alone does not identify its cause.

### A three-bit shift-amount class in the ARM9 shifter (2026-11-11)

The traced cone runs through the shifter's amount comparison: `rp_c` (Rs)
reaches `rs_amt`, then the 8-bit tests that pick the shift case, then
`op2`, `dp_b`, the ALU and the write mux. Each case branches on only three
classes of that amount, and the classes are the bits above the barrel
shifter's select, so the tests were rewritten as such -- `sh_in` and
`sh_amt` became continuous wires, and

```
sh_zero = !(|sh_amt);                    // amount == 0
sh_hi   = |sh_amt[7:5];                  // amount >= 32
sh_32   = (sh_amt[7:5] == 3'd1) && !(|sh_amt[4:0]);
```

replace the comparisons against 0, 32 and 32-or-more. The rewrite is
bit-exact -- for an 8-bit amount `< 32` is `sh_amt[7:5] == 0`, and `== 32`
is the three-bit class with a zero low half -- but no simulator is
installed on this host (`run_benches.py` shells out to `iverilog`), so it
was not simulated, only elaborated and fitted.

Mapping shows Quartus had already shared those comparisons: 38,760 ALMs
and 56,187 combinational ALUTs against the committed 38,732 and 56,043,
so naming the classes cost 28 ALMs rather than saving any.

| shifter amount tests | LABs | fitted regs | setup (`emu`) | setup TNS | hold (worst) | rbf |
|---|---|---|---|---|---|---|
| as committed | 4,157 | 34,107 | -8.210 | -49,244.967 | +0.250 | 3,764,100 |
| three-bit classes | 4,120 | 32,807 | -9.091 | -56,345.624 | +0.192 | 3,725,640 |

The fit got worse on both headline numbers, by 0.881 ns of worst setup
slack and 7,100.657 of TNS, while using 37 fewer LABs and 1,300 fewer
fitted registers and writing a 38,460-byte smaller bitstream. A logic
edit that small moving retiming by 1,300 registers is the finding: at
98% LAB occupancy, with retiming and physical synthesis on, the fit is
the dominant term, and a single pair cannot attribute the difference to
the three-bit tests. The change is reverted; this record is the only
thing kept.

### Fitter sensitivity, and one shared barrel shifter (2026-11-12)

The pairs above are single flows, so the first question is what the fitter
itself contributes. The committed tree at stamp 261108 was fitted at three
seeds with no other input changed:

| SEED | bitstream | LABs | setup (`emu`) | TNS | fit time |
|---|---|---|---|---|---|
| 1 | none: "Fitter failed to successfully route the design", 188026/11802 | - | - | - | 00:43:27 |
| 2 | yes | 4,157 | -8.210 | -49,244.967 | 00:45 |
| 3 | none, the same 188026/11802 | - | - | - | 00:42:26 |

Two of the three seeds produce no bitstream at all. The design uses 4,157
of 4,191 LABs, so this is not a placement preference but the edge of
fittability: the same netlist either fits exactly or does not fit. Every
slack difference measured on this tree is a difference between fits that
are themselves marginal, and any change that alters the netlist size also
alters whether the part fits.

That makes area the one lever with a predictable direction, and the ARM9
core carried two 32-bit barrel shifters: the data-processing one behind
`op2`, and `sdt_sh` for a single data transfer's register offset. Both are
selected by `insn[6:5]`, so they were merged into one shifter whose input
and amount are muxed by `sdt_reg` (`insn[27:26] == 2'b01 && insn[25]`, and
not Thumb). The merge is bit-exact: `sdt_sh` is the same shifter with
`rm_val` as input and `insn[11:7]` as amount, and a model of both forms
agrees on 384,896 cases -- all 32 amounts, all four shift types, 3,007
register values. The one special case, ROR by zero being RRX for data
processing but a plain ROR for a transfer, is taken from `sdt_reg`.

It maps 217 ALMs and 252 combinational ALUTs smaller: 38,515 ALMs, 55,791
combinational ALUTs and 28,152 registers against 38,732, 56,043 and
28,151, which is the direction the fitting margin needs.

| build | LABs | regs | setup (`emu`) | TNS | hold (worst) | rbf | fit time |
|---|---|---|---|---|---|---|---|
| committed | 4,157 | 34,107 | -8.210 | -49,244.967 | +0.250 | 3,764,100 | 00:45 |
| shared shifter | 4,138 | 32,805 | -14.165 | -52,338.245 | +0.158 | 3,748,048 | 03:06 |

The fit is far worse, not better: 5.955 ns on the worst path, 3,093.278 of
TNS, 0.092 ns of hold, `pll_hdmi` from -0.515 to -1.121, peak interconnect
from 87.2/85.9/91.1 to 90.5/90.0/94.4, and a fit that takes four times as
long. Removing the second shifter lowered the mapped area and left the
fitted design worse on every timing figure. The change is reverted.

On the rumble tree the same merge does not fit at all. `17492a1` with the
ten macros, the later pin and 261108 fits at 4,118 of 4,191 LABs with setup
-8.752, TNS -58,562.464 and a 3,735,040-byte bitstream. Mapped with the
merge it is 267 ALMs smaller -- 38,426 ALMs and 55,731 combinational ALUTs
against 38,693 and 56,108 -- and the fit ends after 02:06 with 188026 and
11802, "Fitter failed to successfully route the design", and no bitstream.

| rumble tree | map ALMs | LABs | setup (`emu`) | TNS | bitstream | fit |
|---|---|---|---|---|---|---|
| committed† | 38,693 | 4,118 | -8.752 | -58,562.464 | 3,735,040 | 01:25:59 |
| shared shifter | 38,426 | none | - | - | none | 02:06, failed |

So the one change that reduced mapped area helped neither tree: it cost
5.955 ns of worst setup slack on the committed tree and made the rumble
tree unfittable. Area is not what this cone needs, and on this design the
fit does not follow the map.

The TNS this row reports measures something the worst slack cannot.
All of it sits in the emu domain: -58,562.464, against -1.239 for
pll_hdmi and 0 for every other clock. TNS sums the failing endpoints;
-8.752 is one endpoint's minimum. Enumerating the 43,897 register nodes
that carry a setup path and taking each one's worst path counts 14,214
failing endpoints -- one endpoint in three -- whose slacks sum to
-58,564.977, the summary's -58,563.703 to within 1.274 ns, the
three-decimal rounding of the individual values. The rebuild's 10,000
worst paths, all between -8.752 and -7.935, end at only 56 of those
endpoints and contribute 0.8% of the sum, so the deepest failures are a
sliver. Setup slack can improve 0.254 ns while TNS grows 6,490.070 more
negative because the two numbers read different populations: one
minimum against fourteen thousand accumulated deficits. The row's own
report is gone, so how its population of endpoints compared cannot be
recovered; only its TNS total survives. TimeQuest 17.0 has no
unique-per-endpoint path option, so the count came from one worst-path
query per register node.

The endpoints that fail fall into two populations. By count the
renderer leads: 5,120 of the 14,214 failing endpoints sit in its
write bank, -21,601.065 ns in total, an average of -4.2 ns each.
The ARM9 register file holds the deepest: 6,017 arm9_core
endpoints carry -26,745.280 ns, with regs[11][11] at -8.752,
regs[9][11] at -8.694 and regs[3][20] at -8.448; arm7 adds 609
register and 388 r13/r14 endpoints. The spread is a bulge, not a
spike: 1,223 endpoints fail by under a nanosecond, 1,997 by one
to three, 8,555 by three to six, and 2,439 by six or more. The
worst path runs insn[1] through rp_ic, rs_amt and LessThan1 into
dp_b, two adders and Mux56, then Selector637 into regs[11][11]:
16 logic levels, 22.841 ns of data delay against a 14.917 ns
period, 62% of it interconnect with one 3.234 ns hop, behind
8.550 ns of clock network. At 67 MHz no such cone closes, and the
renderer write bank supplies the bulk of the rest at 4.2 ns over
budget on average.

That is 0.090 ns of setup for a build that exists, and it is the only change:
`NDS.qsf` asks for 8.0 with the reason beside it. The margin it buys is 65
LABs, the same order as the 48 the previous build had, so the next feature
still has to find its own area. A different seed was not tried -- the fitter
suggests one, but the effort alone was enough.

The rumble pak lands without growing the netlist: `quartus_map` gives 55,919
ALUTs against 56,002 and 28,056 registers against 28,049. The fit still pays
0.603 ns of setup and 5,459 of TNS for it, at 94.2 against 89.9 on the H
channel, and it uses 4 LABs fewer: at 98% full it is repacking, not size, that
moves the margin.

The microphone ADC trades the other way: 16 more LABs (4,138, 53 spare) and
44 more ALMs, 82 fewer registers, setup better by 0.681 ns, and routing down
from 41:21 to 08:33 with interconnect 89.7 against 94.2 on the H channel. TNS
is 1,264 worse, so the domain that already failed still does; nothing new
fails, and `pll_hdmi` now closes at 0.022 ns.

### Reproducing these figures (2026-11-09, rehearsed 2026-11-10)

The configuration is in the project: seed 2,
`PLACEMENT_EFFORT_MULTIPLIER 8.0` and the ten macros, so a clean checkout
builds the design this document describes. It reproduces the mapped design --
28,155 registers and the mapper's own `0 errors, 127 warnings`, as
above -- and the fit too, once the build stamp is pinned. `git archive
HEAD` into an empty directory followed by
`quartus_sh --flow compile NDS` fits at 4,157 of 4,191 LABs with setup -8.210
ns and TNS -49,244.967, leaves `pll_hdmi` short by 0.515 ns and writes a
3,764,100-byte `NDS.rbf`. A second flow on that same tree reproduced every
figure: 4,157 LABs, 38,881 ALMs, 34,107 fitted registers, interconnect
87.2/85.9/91.1, 18 warnings, the same bitstream size and the same setup, TNS
and hold slacks. The fitter is deterministic given the same inputs.

The inputs used to differ. `sys/build_id.tcl` wrote `BUILD_DATE` from the
clock, so each day's build carried a different constant into the netlist: the
2026-11-08 run held `"261031"`, this one `"261108"`. Mapped registers, settings
and duplication are the same either way -- both runs log `Created 222 register
duplicates`, not the thousand that comparing fitted register counts suggests.
What changes is the fit: 4,138 LABs and 32,510 fitted registers in the older
run, 4,157 and 34,107 here, setup -8.325 against -8.210 and TNS -53,336.764
against -49,244.967. The extra registers are retiming done differently on a
different netlist, priced by the logs at 2,859 ps there against 1,770 ps here:
one constant is worth 19 LABs and 1,597 fitted registers.

`sys/build_id.txt` now pins the stamp the flow writes -- 261108, the build
recorded above -- so a rebuild of this tree reproduces its own fit;
`tools/bump_build_id.py` moves it for a release, and a clean checkout confirms
it: `git archive HEAD` into an empty directory wrote that stamp, fitted at
4,157 LABs with setup -8.210 ns, and produced a bitstream byte-identical to the
one above (sha256 `a4adcf373ee886867621bf9a...`).

The release run of 2026-11-09 came through `build.bat --record --verify
--strict --max-age 30` instead: the stamp and document self-tests
passed, and the flow took 01:14:57 (13:59 analysis, 58:39 fit, 1:18
assembly and 1:01 timing) with 03:52:27 of CPU on all processors. It
fitted at the same 4,157 LABs, 38,881 ALMs and 34,107 registers, with
setup -8.210 ns and TNS -49,244.967 on the core domain, 18 fitter
warnings and none from the assembler, and it recorded stamp 261108
against the bitstream and verified it. That bitstream is the same
3,764,100 bytes with the same sha256, so the gate costs its own run
time and changes nothing in the fit.
Rehearsed again on 2026-11-10 from a tree staged at `4c9e3eb`, the
checklist ran end to end: `bump_build_id.py` moved the pin 261108 to
261110, `build.bat --record` passed its 73 stamp cases and the document
check, and `--verify --max-age 30` matched the new record. The stamp
reached the design -- `build_id.v` holds `"261110"` -- and the
bitstream is 3,764,100 bytes with sha256 `e4508adc...f44b`, a different
hash from the 261108 build at the same size. The flow took 01:00:44,
and the fit still reports 38,881 ALMs, 34,107 registers and 127/18/0
warnings, so a stamp-only change moved the bitstream and left the
counts alone.

In that microphone build only the 67.03 MHz core fails: the emu domain -8.325
with -53,336.764, and every other domain closes. `pll_hdmi` is 0.022 ns with
0.000 of TNS. `h2f_user0_clk` is +3.400, `FPGA_CLK1_50` +7.205, `FPGA_CLK2_50`
+9.791, `pll_audio` +14.324 and `FPGA_CLK3_50` +18.641. Hold is positive in
every domain (worst +0.238), recovery +3.373, removal +1.019 and minimum pulse
width +1.065.

`tb_arm9` reports 161 checks with 0 failures and `tb_cpu_clk` 23 with 0. The
bench is directed, not merely passing: pointing Thumb format 4's `t32b` at
`rp_a` instead of `rp_b` fails 11 checks on the same build (AND, EOR, LSL, LSR,
ASR, ORR, MUL, BIC, TST, CMP and the ASR immediate).

The microphone ADC (`mic_adc`, one LTC2308 channel at 48 kHz) is in that
2026-11-08 later build: `tb_mic_adc` measures the sample path and the
conversion rate, and the fit puts it at 4,138 LABs with setup -8.325 ns.

`tools/area_audit.py` is how a row gets re-checked rather than believed: it
takes each finished fit's LAB, ALM and register counts, `emu` setup, TNS,
hold, worst hold, `pll_hdmi` slack and bitstream size from the directories
under `--builds` and from the ledger in `reports/fits.csv`, and matches every
table row in this file to one. `--record` appends a finished fit to that
ledger, and `build.bat` calls it after a successful flow, so a figure
survives the report directory being reused by the next fit. Each line also
carries `PHYSICAL_SYNTHESIS_REGISTER_RETIMING`, because a fit of a design at
one setting is not evidence for it at the other, and `--check-shipped`
requires the shipped row's tree to match it along with the seed, the
timing-driven synthesis and the effort. The rows recorded before the column
existed were filled with the setting `NDS.qsf` has carried since the first
commit, `on`, except the two that exist to price the knob turned off.
`NUM_PARALLEL_PROCESSORS` is a column for the same reason and one more:
it stays inside the tree fingerprint, because a fit made at a count its
row does not name cannot be told from one made at any other. A pair at
four processors and the release at `ALL` are therefore two trees, and
`--check-shipped` requires the column, so neither stands in for the
other. Rows written before the column existed carry `ALL`: `NDS.qsf` has
set that since the first commit (`57c0d2c`), and only `docs/ladder.patch`
changes it. Against this host it checks 179 rows, matches 162 and contradicts
none. Ten rows
carry a dagger: those ran before the ledger existed, in directories a later
fit reused, so their figures survive only in this document and the pre-stamp
ones would not rebuild to them anyway. The dagger is the document saying a
row cannot be checked, as against one nobody has checked -- an unmarked
row with no report is still counted as a gap.

### Sharing the ARM9 barrel shifter (2026-11-08)

The single-transfer fix added `sdt_sh`, a second 32-bit barrel shifter with all
four shift types, and by size it was the largest thing the fixes bought. It
does not have to exist. In mode 2 the shift field sits on Rm exactly where data
processing keeps it; only bit 25 (register offset rather than immediate
operand) and bit 4 (the low bit of the shift amount, not a shift-by-register
flag) mean something else. Steering the one shifter into its immediate form for
that case and reading `op2`, with `ROR #0` held at Rm -- which is how this core
has always read it, unlike the architectural RRX -- is behaviour-identical:
`tb_arm9` stays at 161 checks with 0 failures.

Measured, the sharing is real but small: `quartus_map` on the same ten macros
gives 38,416 ALMs and 55,637 ALUTs against 38,680 and 56,002, so 365 of the 599
come back, with 28,049 registers (still unchanged) and `arm9_core` at 17,795
against 18,012.

Fitted at seed 2 and effort 8.0 it routes with 0 errors, and against the
2026-11-07 build it was a worse one: 4,158 of 4,191 LABs (33 spare, against
65), 38,520 ALMs, 33,548 registers (up 1,258 from 32,290), peak interconnect
89.1/87.8/93.2 (against 81.7/79.1/89.9), and setup short by 8.574 ns with
-49,692.260 of TNS (against 8.403 and -46,613.591). Routing alone took 52:29 of
the 01:40:26 fit -- the router logged `16684` on the way -- and the fitter
ended with 19 warnings rather than 18.

Seed 3 was tried next, at the same effort, in case the spare LABs were the
seed's fault: it places in 13:17 and routes in 29:08, uses 4,144 of 4,191 LABs
(47 spare), 38,393 ALMs and 33,582 registers, and finishes with 0 errors and 18
warnings. The margin does not come back with it -- emu slack is short by 9.559
ns, TNS -56,577.958, and `pll_hdmi` misses by 0.224 ns (-0.443 of TNS), both
worse than seed 2.

So the 365 ALUTs of mapped logic do not survive packing at either seed: seed 2
spends 32 more LABs than the 2026-11-07 build and 3,079 ns of TNS, seed 3
spends 18 more LABs and 9,964 ns of TNS. The change is reverted and the
shipped build stays the one to quote; the measurement is kept because it says
where the decode cost lives.

Against the rumble build the comparison is no longer one-sided: 4,158 LABs
against 4,122 and 33,548 registers against 32,592, but setup -8.574 against
-9.006 and TNS -49,692.260 against -52,072.394. The revert rests on area.

### Why micro-optimising one path does not close it (2026-11-01)

The worst t11 path is the ARM9's 64-bit multiply-accumulate, built in LUTs
(`Mult3` -> `Add54`, 32.6 ns of logic against a 14.92 ns cycle). The device has
49 free DSP blocks, so the obvious repair is `(* multstyle = "dsp" *)` on the
result register `t64`. Measured, it is a loss:

| build | ALMs | DSP | LABs | interconnect | setup worst | setup TNS | rbf |
|---|---|---|---|---|---|---|---|
| t11† | 39,685 | 63 | 4,160 | 84.2/83.1/91.3 | -8.339 | -45,936.820 | 3,749,124 |
| t12, `t64` on DSP† | 39,884 | 67 | 4,186 | 87.7/85.8/93.8 | -8.618 | -39,865.075 | 3,780,460 |

The attribute did what it advertises: `arm9_core` goes from 11 to 15 DSP blocks
and the multiply leaves the failing set -- the worst t12 path is no longer the
multiplier but `insn[10]` into the register-read mux. But the extra ALMs cost
23 of the 31 free LABs, interconnect rises to 87.7%, and the worst slack is
marginally worse. The change is reverted; t11 remains the build to quote.

That is the useful measurement. Those paths spend 1-2 ns per hop in
interconnect, and at 99.3% LAB occupancy (99.8% in t12) the router has no room
to shorten them. The remaining gap is an occupancy problem: it needs more logic
gone, which from here means real features, or a slower core clock -- not
another micro-optimisation of a single path.

### Verified from the repository state (2026-11-01)

The fitter settings that make this build possible used to live only in a
scratch copy of the project. They are now in `NDS.qsf` -- `SEED 2` and
`FITTER_AGGRESSIVE_ROUTABILITY_OPTIMIZATION Always`, with the reason written
beside them -- and a build made from a **fresh copy of the repository**, with
no hand edits and only the ten macros added, reproduces the earlier result in
every figure:

| metric | fresh tree from the repo | earlier t11 build |
|---|---|---|
| ALMs / ALUTs / registers / DSP | 39,685 / 56,717 / 28,426 / 63 | same |
| LABs | 4,160 / 4,191 | same |
| peak interconnect | 84.2% / 83.1% / 91.3% | same |
| setup worst / hold worst | -8.339 ns / +0.203 ns | same |
| `NDS.rbf` | 3,749,124 bytes | same |

The two `.rbf` files are **bit-identical** (sha256 `fa4ee336f277009a...`), so
the written figures and the bitstream both come out of the committed tree
exactly.

One trap, because it cost two runs here: several macros in a single
`--verilog_macro` value, or in one `set_global_assignment -name VERILOG_MACRO`
line, apply only the **first** one and silently drop the rest. The build then
looks untouched and the rung measures nothing. One assignment per macro.

So the 3D pipeline is worth **4,164 ALMs, 5,150 ALUTs, 7,256 registers and 22
DSP blocks**, and the cheat engine plus the SPU together are worth **5,793
ALMs, 7,897 ALUTs and 7,697 registers**. Both are less than the standalone-ALUT
projections this file carried before, because mapping the whole design shares
logic that mapping a block alone counts twice: the real conversion is 1.24
nodes per ALM for the 3D cut and 1.36 for cheat plus SPU, not the 1.42 the
renderer probe suggested. Item-level numbers in the ranked list are therefore
upper bounds, useful for ordering work and not for promising savings.

That leaves the merged renderer as the last lossless lever, ~8,550 ALUTs
(~6,030 ALMs by the probe's ratio). On top of the lean build that is **~42,400
ALMs, 101%** — about 500 ALMs over. Measured, no combination of the four cuts
fits: a fit also needs one more item of roughly 1,000 ALMs (an OSD, the
scanline filter or the shadowmask) *and* the merged renderer, which is the one
item that currently fails the line budget at 109%.

So a fit remains a scope decision, not a setting. 3D, cheats and sound are each
worth having, and all three together are still not enough on their own.

## Where the 141,879 ALUTs were

Core (`emu`, 124,519) and framework (17,360):

| block | ALUTs | of which / notes | DSP |
|---|---|---|---|
| geometry_engine | 22,433 | 15,577 in 92 LUT multiplier leaves, 6,856 in logic | 106 |
| arm9_core | 20,154 | 18,012 self | 3 |
| main_bus | 16,167 | sys_io 14,862 → math_unit 12,257, spi 1,215, rtc 482, timers 553 | — |
| engine_a (renderer_2d) | 13,520 | 3,342 is the line-buffer read mux | — |
| arm7_core | 11,307 | 10,192 self | 3 |
| engine_b (renderer_2d) | 10,076 | 3,342 is the line-buffer read mux | — |
| cheat_engine | 8,721 | 4,813 is the 32-entry walk | — |
| screen_composer | 5,309 | | — |
| spu | 5,157 | ~1.1k in LUT multiplier leaves | 8 |
| cart_slot | 3,605 | save_spi 296, save_probe 183 | — |
| raster_engine | 3,021 | | 8 |
| dma / hps_io / rest | ~4,700 | 32 blocks under 400 each | — |
| *framework* ascal | 2,826 | in context, t6 report (8,344 was a standalone estimate) | — |
| *framework* audio_out + alsa | 2,855 | | — |
| *framework* osd ×2, yc, vga, pll, shadowmask, misc | ~6,160 | | — |

Two thirds of the core is five blocks: geometry, the two CPUs, the bus/IO and
the two renderers.

## Measured cost of each candidate rewrite

Each number comes from mapping the primitive alone as the top level on the same
device, so it is an ALUT count, not an estimate:

| probe | ALUTs | regs | BRAM | DSP |
|---|---|---|---|---|
| 64-bit iterative divider (one 65-bit subtractor) | **149** | 328 | 0 | 0 |
| one 32×32→64 multiply, DSPs available | **46** | 0 | 0 | 3 |
| the same multiply in LUTs (as built, DSPs exhausted) | 271 | 0 | 0 | 0 |
| renderer line buffer as built (2×128×42 flops + bank mux) | **3,342** | 10,752 | 0 | 0 |
| the same buffer as one 256×42 dual-port M10K | **0** | 0 | 10,752 | 0 |
| cheat walk, 32 entries in one cycle | **4,813** | — | — | — |
| cheat walk, 8 entries per cycle | **1,188** | — | — | — |
| `geometry_engine` before item 1 (whole module) | 22,433 | — | 0 | 106 |
| `geometry_engine` after item 1 (whole module) | **4,319** | 6,980 | 1,024 | 6 |
| the same module with its MTX_SCALE/MTX_TRANS adds widened | 5,732 | 6,590 | 1,024 | 6 |

## Ranked trims

**1. Serialise the geometry engine's composite matrix — done: 18,114 ALUTs, 100
DSP measured.** (15,577 sat in the multiplier leaves; the replacement
multiplier and its FSM take about 180 back.) `comp[0:15]` is 16 outputs × 4
products, evaluated combinationally, and the viewport transform adds 8 more: 72
multiplies of 32×32 in one clock. Each costs 3 DSPs (216 for all of them)
against 112 available, so 37 of them landed in LUTs at 271 ALUTs each. One
time-multiplexed multiplier is 46 ALUTs and 3 DSPs, and the 16 accumulators go
to a 16×64-bit BRAM. *Accuracy: none lost* — same integer widths, same 4.12
truncation, same results. Throughput falls from 1 vertex/clock to 10 clocks:
6.7 M vertices/s against the 369 k/s that 6144 vertices at 60 Hz needs.

Measured after the rewrite, mapped alone on the same device: `geometry_engine`
**22,433 → 4,319 ALUTs and 106 → 6 DSP**. The 24 combinational 32×32 multiplies
of MTX_SCALE and MTX_TRANS were another 48 DSPs — they were only free in ALUTs
because the DSPs they sat in were already spoken for — so they went through the
same multiplier too rather than being left as the last over-budget block. The
units are now: one 64×32 multiplier (6 DSP blocks, wide enough to keep the
composite's 64-bit 4.12 values exact), a 64-clock composite rebuild, 10 clocks
per vertex, 12 for MTX_SCALE and 9 for MTX_TRANS. The matrix registers are
written in exactly one place, which is why the two matrix commands stage their
results in `mres[]` and the command FSM commits them.

At design level that is **126,275 → 110,011 combinational ALUTs (−16,264) and
124 → 96 DSP blocks** — the first build where the DSP budget is met, with 16
blocks spare.

**2. One iterative divider in the maths unit — ≈11,200 ALUTs.**
`math_unit` relies on `/` and `%` over 64-bit and 32-bit signed operands, which
infers four combinational dividers: Div0 4,485, Mod0 4,570, Div1 1,220,
Mod1 1,257. A single restoring divider of 64 steps costs 149 ALUTs (the
unsigned core; the sign handling the unit needs adds roughly 150 more) and
produces both quotient and remainder from the same loop, so the modulo
instances are not needed at all. *Accuracy: none lost*, and the visible timing
does not change —
the module already gates the result behind a 34/66-cycle busy window, which a
32/64-step divider fits inside.

**3. Line buffers into block RAM — done: 3,218 ALUTs and 8,738 registers per
renderer, measured.** Both renderers used to hold `buf_a`/`buf_b` as 2×128×42
flops with a bank mux on the read path: 3,342 ALUTs each, measured. A 256×42
dual-port M10K is 0 ALUTs and 0 registers, and only ~4 of the 372 spare M10Ks.
*Accuracy: none lost*; the read becomes registered, which costs one pixel-CE of
latency on the composer contract. This also matters because registers are at
82%: it takes the design to 56%. As built the word is 68 bits rather than 84
(the display only reads `{opaque, rgb}` of each pixel), so the array is 128 x
68 = 8,704 bits -- exactly what the pair form held as 256 x 34; the working
bank stays in registers because its read-modify-write must land in the write
cycle.

**4. Cheat walk, 32 entries → 8 per cycle — 3,625 ALUTs.**
The walk is a 32-deep combinational chain (entry j's guard update feeds entry
j+1), which is 4,813 ALUTs and probably also the worst timing path in the
design. Walking 8 entries per clock over four clocks is 1,188. *Accuracy:
capacity unchanged* — still 32 codes, still evaluated in list order, guards
still persist. Cost: the check must start ~3 cycles before `S_CPATCH`; the bus
already knows the address at `S_REQ`, so this is a scheduling change, not a
protocol change.

Subtotal of the four above: **≈36,900 ALUTs measured, no accuracy loss.**
141,879 → 105,000. Still 21,180 over the limit.

**5. Serialise the SPU mixer — done: 90 ALUTs measured, and the 1,176 the
earlier estimate rested on was an artefact.** The mixer summed sixteen channels
in one tree, costed at "1,176 ALUTs (4,188 → 3,012 with the tree stubbed out)".
Stubbing the sum to zero constant-folds everything downstream of it — master
volume, OSD volume, the clamp — so that 1,176 measured the whole mix path, not
the tree. Mapping the same source twice, once with the tree and once with one
channel per clock, gives **4,188 → 4,098 ALUTs and 4,717 → 4,767 registers, 8
DSP either way**: the tree's fifteen 22-bit adds are worth ~90, because the
serial version pays most of it back in the 16:1 mux on `c_l`/`c_r`.

The pass is still the right shape: sixteen of the ~1,396 clocks between two
48 kHz samples, and it takes the sixteen-way fanout off the master-volume
multiply's input. *Accuracy: none* — same accumulation order (channel 0 first),
same 22-bit width, same sign extension, so `tb_spu` is bit-identical. The one
thing it needs is the service engine holding a channel's new sample while
`mx_st == MX_SCAN`, or a value written mid-pass would be summed at a different
instant from its neighbours.

*Lesson, same as item 6:* a "stub it out" measurement includes everything the
stub lets the tools constant-fold away.

**6. Per-row rotation/layout remap in the composer — measured: nothing to
gain.** The estimate here said ~2,000 ALUTs. Mapping `screen_composer` alone on
the same device gives **73 ALUTs, 0 registers, 3 DSP** (97 ALUTs in context,
the 3 DSP being the brightness multiplies), so there is no 2,000 to find: the
layout case is one 8-bit subtract plus two range compares, `sy`/`box_hit`/the
`use_top` base are already shared by the whole pixel datapath, and the rotation
remap is two subtracts and two 4:1 byte muxes. Registering the row terms would
also put the first pixel of every line one cycle behind the engines, because
the engines sample `na_x`/`na_y` combinationally through their line-buffer RAM.

*Lesson for the rest of this list:* every remaining number in it is an
estimate, and this one was 25× high. Measure a block before planning work on
it.

**7. One 2D renderer shared by both engines — measured: does not fit the line
budget, so not landed.** The saving is real: the two instances are 9,255 and
9,211 ALUTs, so one copy plus the second register bank and the port steering
(the palette, OAM and VRAM ports have to be pointed at the engine that owns
the renderer, and both front line-buffer banks must stay readable at once)
comes to ~9,900 — about **8,550 ALUTs, 6,030 ALMs**, taking the design to
~52,760 ALMs, still **126%** of the A6's 41,910. What rules it out is the
line budget, not the area.

The budget arithmetic, all measured rather than estimated:

| | clocks |
|---|---|
| line period, native refresh (330 x 5 pixel CEs, 679 lines, 67.027964 MHz) | **1,650** |
| engine A's line: BG 425 + OBJ 330 + 3D merge 284 (`tb_renderer_2d`) | **1,039** (63%) |
| engine B's line: the same minus the merge | **755** (46%) |
| both lines through one renderer | **1,794 = 109%** |

Serialising the two engines pools 1,794 clocks of work into a 1,650-clock
period, so the fetcher misses its swap on every line that has a sprite on it
and each screen keeps showing the previous line. The renderer's own design
budget is 1,280 (the figure its benches check against), which the pool
overruns by 140%. The old note here said "~644 clocks against 1,280 ... it
fits but the margin is gone": 644 was the pre-burst cost of a BG phase alone,
not a line, and it is 1,039 once the OBJ pass and the merge are counted.

Nothing cheap closes the 144-clock gap. The OAM walk is 258 of everything,
per engine: it is already one OAM address per clock over a two-clock
pipeline, and interleaving A and B entries through one walk still costs 512
for both (the ports are separate BRAMs but the walk is serial), so pooling
buys nothing there. The BG phase is 34 grants a line and is dominated by the
grant latency, not the beats. What would pay is fetching a tile row once per
8-line tile-row band and compositing 8 lines from a cache — a BG fetch
redesign, and 16 KB of tile cache per engine at 4 bpp — i.e. a project of its
own, and worth more to the *current* two-renderer design than to a merged one.

So item 7 stays unimplemented on purpose: it costs 109% line occupancy for
8,550 ALUTs that still do not produce a fit. `tb_renderer_2d` (1,039 clocks),
`tb_composer` and `tb_3d_path` are green on the two-renderer design as it
stands.

### The tile-row cache, built and measured (reverted)

The obvious way to buy the line budget back is to stop fetching a tile row per
column per line. A 4bpp tile is eight halfwords of contiguous VRAM (four tile
rows) and an 8bpp tile is 16 (two rows, and eight halfwords is half a tile), so
the fetch can ask for eight halfwords once and serve the next three lines
(4bpp) or the next line (8bpp) out of block RAM. That was built: a per-column
entry of eight halfwords keyed by tile-row group and band, refilled by the
existing per-column burst (widened to eight), read out one clock behind its
address so Quartus sees a block RAM, staged into the tile buffer beside the
composite, and dropped whenever a BGxCNT/HOFS/VOFS write moves the tiles.

It works, and it is not worth having. Measured in `tb_renderer_2d`, 4bpp with
one BG layer, two sprites and the 3D merge. The `before` rows are the design as
it stands; the refill and cached rows were measured before the state fold and
the quad fill landed, so they are a snapshot from that tree rather than a
re-run against it:

| line | clocks | BG | grants | beats |
|---|---|---|---|---|
| before (a row burst per column) | 1,039 | 425 | 35 | 100 |
| band refill (first line of the group) | **1,388** | 759 | 35 | 292 |
| cached (rest of the group) | **1,191** | 562 | **3** | **36** |
| 8bpp 64-wide, before | 512 | 512 | 34 | 192 |
| 8bpp 64-wide, refill | 767 | 767 | 34 | 320 |
| 8bpp 64-wide, cached | 574 | 574 | 2 | 64 |

Grants fall by an order of magnitude and beats by two thirds, and the line is
still not faster: 1,191 against 1,039. The reason is that the fetch was never
the cost. A column's row burst is a grant latency plus two beats, about twelve
clocks, and it streams *while* the column's eight pixels composite — the
prefetch hides all of it. What bounds the BG phase is the composite itself
(eight clocks) plus roughly six clocks of per-column state overhead, so a
column costs 17 clocks whatever the data comes from. The cache cannot shorten
the composite, and its refill — 18 clocks a column, eight beats against eight
pixels — is the one thing that no longer fits behind it.

Averaged over a group the change is a small loss, and it puts the worst line
over the 1,280 budget rather than under it: 4bpp is (1,388 + 3 x 1,191) / 4 =
**1,240** against 1,039, 8bpp is (767 + 574) / 2 = **670** against 512. So it
was reverted; `renderer_2d` and `tb_renderer_2d` are back at the committed
state (1,039 clocks, 35 grants, 100 beats; 8bpp 512).

What the measurement changes: the fetch is not the lever, the composite and its
per-column overhead are. 33 columns x ~6 overhead clocks is ~200 clocks a line
of pure state transitions (S_PF_WAIT, S_COL_CHK, S_PXC_GO), which is worth more
than any fetch rework and is lossless. That is now done: `S_COL_CHK` and
`S_PXC_GO` are gone, both jobs riding on the cycle that already advances the
column -- the bank check there, and the next column's fetch too, a clock
earlier than the state it replaced -- and the wait is skipped when the burst
has landed. It measures one clock a column, not three: 63 clocks off the BG
walk (567 -> 504, the line 1,196 -> 1,133). The backdrop fill then went from a
pair a clock to a quad a clock, another 64: BG 504 -> 440, the line
1,133 -> 1,069. Both palette-bank fills then stopped paying a handshake per
entry -- one address a clock, data two clocks behind, 17 clocks a fill instead
of 32 -- for another 30: BG 440 -> 425, the OBJ pass 345 -> 330, the line
1,069 -> 1,039. And it sets the floor for item 7: even a
free BG fetch leaves ~375 clocks of BG phase, so two engines still need ~1,700
clocks of the 1,650-clock line.

**8. Single-pass scaler in the framework — ~4,000 ALUTs** (estimate).
`ascal` is 2,826 in context, from the t6 report; the 8,344 standalone
estimate is stale. Nearest/integer scaling instead of the polyphase path is
a visible quality loss on HDMI. *Accuracy: softens or blocks the upscale.*

**9. CPU datapath sharing — ~2,000 ALUTs** (estimate, high risk). 18,012 +
10,192 ALUTs of decode, shifter and ALU. Sharing the barrel shifter and address
adder across states is the only real saving and it must keep `tb_arm7` and
`tb_arm9` green. Not worth doing before the items above.

**10. Registers → BRAM in cart_slot — done: 2,452 ALUTs and 6,150
registers,\nmeasured.** (The estimate was ~1,500 ALUTs; it was low.)
`cart_slot`'s download FIFO was three register arrays — 64 x 64-bit data, 64 x
29-bit line, 64 x 8-bit byte enables, 6,464 flops — written once and read once
in order, which is exactly a simple dual-port RAM. They are now one 64 x
101-bit array (`{be, line, data}`) in one M10K, with the drain fetching the
head entry and issuing it on the next cycle to absorb the registered read.
Measured at design level: `cart_slot` **3,590 → 1,138 ALUTs, 7,640 → 1,490
registers**, block RAM +7,488 bits, and the design **85,696 → 83,303 ALUTs,
60,181 → 54,032 registers, 62,271 → 58,791 ALMs**. `tb_cart_slot` 62/62 (tail
flush, byte enables, hold-across-BUSY), `tb_ddr_bridge` and `tb_main_bus`
green.

This is the first time the design has been *under* the 83,820-node limit at the
mapper (83,303), so the fitter got past the `170011` check that killed every
earlier build and ran placement for 26:46. It then failed on the wall that
matters, in its own words:

```
Error (170012): Fitter requires 5877 LABs to implement the design, but the
                device contains only 4191 LABs
Error (11802):  Can't fit design in device.
```

A LAB is ten ALMs, so that is 58,770 against 41,910 (140%), matching the
mapper. The gap is **1,686 LABs**, about **24,000 combinational ALUTs** — not
the 2,002 nodes the node check used to complain about. Placement cannot close
it, which is why the error now names the LAB count instead.

### The save file's second read port does not fit (2026-11-02)

Loading a `.sav` needs only a write port on the cart's save memory, and that
fits. Writing the save back out needs to read it as well, and the second read
port is what the device cannot pay for. Measured, in this order:

| build | block memory bits | registers | result |
|---|---|---|---|
| save chip as committed | 1,873,204 | 53,269 | fits at 4,160 LABs |
| load + upload read port | 2,397,619 | 54,093 | `170011`: 83,984 combinational nodes against 83,820 — 164 over |
| read port shared, address muxed | — | — | `276007` / `276003`: the RAM is uninferred, map fails |
| reads and writes in separate clocked blocks | 2,397,619 | 54,093 | identical: `276020` pass-through on both nodes |
| `(* no_rw_check *)`, then `ramstyle = "no_rw_check"` | 2,397,619 | 54,093 | attribute ignored; pass-through stays |

The extra 524,415 block-memory bits are the duplicated 64 KB array a second
read port infers, and the pass-through logic Quartus adds to each copy is what
puts the design 164 nodes over. Sharing the one port instead makes the mapper
treat the read address as asynchronous and leave part of the array in
registers, which fails the map outright. So the build loads saves and does not
write them back: `rtl/cart/save_file.sv` says so in its own header, and
`tb_save_file` covers what is built.

### Where items 5-10 actually stand (measured, not estimated)

| item | state | measured effect |
|---|---|---|
| 5. serialise the SPU mixer | **in** | 4,188 → 4,098 ALUTs, `tb_spu` bit-identical |
| 6. per-row composer remap | **measured: nothing to gain** | the module is 73 ALUTs standalone |
| 7. one 2D renderer for both engines | **rejected on measurement** | worth ~8,550 ALUTs (~6,030 ALMs), but the two lines need 1,794 clocks in a 1,650-clock period (109%) — the picture, not the area, is what fails |
| 8. single-pass framework scaler | **not done** | `ascal` is **2,826** ALUTs in context (the 8,344 standalone estimate is stale), so the ceiling is ~2,800 and it costs upscale quality |
| 9. CPU datapath sharing | **not done** | arm9 18,732 + arm7 10,448 ALUTs; only the shifter/adder can be shared, ~2,000 at high risk to two green benches |
| 10. cart FIFO into block RAM | **in** | 2,452 ALUTs and 6,150 registers |

The arithmetic after 5, 6 and 10: at 57,993 ALMs the design needs **16,083
ALMs (about 23,000 ALUTs) removed** to fit. Items 7, 8 and 9 together are worth
at most ~14,000 ALUTs (~9,700 ALMs) on these measured numbers, and 8 and 9 buy
that with visible quality loss and heavy surgery. Even all three leave the
design around 48,000 ALMs — 115% — so **items 5-10 cannot deliver a fit**. What
can is dropping the 3D pipeline (geometry 4,147 + rasteriser + the merge pass)
together with item 7, or a larger device.

## What the arithmetic says

| set | saving | ALUTs | vs limit |
|---|---|---|---|
| original | — | 141,879 | 1.69× |
| after 2 and 4 (measured) | 14,825 | 127,000 | 1.51× |
| after 1 too (measured: 126,275 → 110,011) | 31,900 | 110,011 | 1.31× |
| 1–4 (measured, no accuracy loss) | 36,900 | 105,000 | 1.25× |
| + 5–7 | 45,400 | 96,500 | 1.15× |
| + 8–10 | 52,900 | 89,000 | 1.06× |
| + capability cuts (~4,850: 3D merge pass, one OSD, scanlines, shadowmask, cheat entries 32→8) | 57,750 | 84,120 | 1.004× |

So taking *every* item, including the ones that cost accuracy, still leaves the
design about 300 ALUTs over. That is not a fit: the fitter duplicates logic,
inserts buffers and needs room to route, and every later fix spends pipeline
registers out of the same 83,820. A build with a sane 10% margin has a ceiling
of ~75,000, and table stakes for the lossless items alone is ~105,000.

The honest conclusion: **the A6 cannot host this core at full feature set.**
The gap is structural, not a matter of tightening a few blocks. After item 1
the 3D path is no longer the largest thing in the design — 4,025 ALUTs of
geometry (4,319 standalone) plus 948 of rasteriser — and what remains around
it, the two CPUs, the bus and the two renderers, is still over the limit on its
own.

The "what does fit" rows below are from the pre-item-1 baseline; item 1 moved
every one of them down by about 18,000.

What does fit, with margin:

| build | how | ALUTs | margin |
|---|---|---|---|
| 2D DS core | drop geometry + raster, then items 2,3,4,5,6,9,10 and 7 | 82,900 | 1.1% |
| 2D DS core, lean | the same without the shared renderer | 88,400 | does not fit |

Item 7 is out (see above: the shared renderer needs 128% of the line period),
so the *only* projected build that fit — the 2D core with the merge — is not
buildable. The same build with two renderers is the 88,400 row: no fit, and the
measured design is **82,280 ALUTs / 57,207 ALMs** today (the table at the top),
so what the A6 actually needs before any of this is about 24,000 ALUTs of
things this list does not contain.

That is: a DS core with the two ARM cores, both 2D engines, sound, cart and
save support would fit the A6 once the four lossless items are taken *and* the
3D pipeline is gone *and* the renderers could be merged — and the last of those
is measurably not possible at 59.83 Hz. Keeping 3D needs either a bigger device
(the DE10-Nano's A6 is the top of that part) or a much slower 3D implementation
that shares the rasteriser's datapath with the 2D engine.

Items 1–4 are worth doing regardless of that decision: 36.9k of measured,
lossless saving, and item 1 clears the DSP overrun that makes the fit fail a
second time — measured, that overrun is gone (96 of 112 blocks used), because
the engine's last 24 combinational multiplies went through the same unit.

Reproduce the probes with `quartus_map` on `5CSEBA6U23I7`, one module as top
level at a time; the design itself must be mapped from a path outside OneDrive
(`/tmp/ndsfull`) because the fitter cannot create `incremental_db` there.

## What is actually in the tree

| item | state | measured |
|---|---|---|
| 2. iterative divider | **in**, `tb_sys_io` 53/53 and `tb_main_bus` green | `math_unit` 12,257 → 1,388 ALUTs standalone |
| 4. cheat walk 32 → 8 per clock | **in**, `tb_cheat_engine` and `tb_main_bus` green | `cheat_engine` 8,721 → 2,098 ALUTs standalone |
| 3. line buffers into block RAM | **in**, `tb_renderer_2d`, `tb_composer` and `tb_3d_path` green | `renderer_2d` 3,218 ALUTs and 8,738 registers less than the same source with the array in logic, 8,704 BRAM bits |
| 1. serialised matrix multiply | **in**, `tb_geometry_engine` and `tb_3d_path` green | `geometry_engine` 22,433 → 4,319 ALUTs (4,025 in context), 106 → 6 DSP |
| 5. SPU mixer serialised | **in**, `tb_spu` green, bit-identical samples | `spu` 4,188 → 4,098 ALUTs standalone (90, not the ~1,000 estimated); 16 of ~1,396 clocks per 48 kHz sample |
| 10. cart FIFO into block RAM | **in**, `tb_cart_slot` 62/62, `tb_ddr_bridge` and `tb_main_bus` green | `cart_slot` 3,590 → 1,138 ALUTs and 7,640 → 1,490 registers; design −2,393 ALUTs, −6,149 registers |

## Measured on a full compile

`quartus_sh --flow compile NDS` on `5CSEBA6U23I7`, after the divider and cheat
walk landed (`output_files/NDS.map.rpt`, `NDS.fit.rpt`):

| | result | device | use |
|---|---|---|---|
| Analysis & synthesis | 0 errors, 80 warnings | | |
| Combinational ALUTs for logic | 126,448 | 83,820 | **151%** |
| ALMs needed | 88,973 | 41,910 | **212%** |
| Dedicated logic registers | 68,682 | 83,820 | 82% |
| Block memory bits (M10K) | 1,849,332 (246 of 553) | 5,662,720 | 33% |
| DSP blocks | 112 | 112 | **100%** |

The two trims that landed took combinational ALUTs from 141,879 to 126,448 —
15,431 saved, which matches the 11,200 + 3,625 the probes predicted. The fitter
then rejects the device outright:

```
Error (170011): Design contains 126448 blocks of type combinational node.
                However, the device contains only 83820 blocks.
Error (11802):  Can't fit design in device.
```

The A6 has 41,910 ALMs (83,820 combinational nodes, not 83,820 ALMs — that is
where the "2.1x over" and "1.5x over" differ). DSPs are already saturated at
112/112, so item 1 is not just an area trim: every further multiply that lands
in LUTs costs 271 ALUTs. Timing analysis never runs, because placement aborts
before the timing analyzer, so there is no Fmax to report from this build.

## After item 1 (mapped, `quartus_map`, same device and settings)

| | before | after | device | use |
|---|---|---|---|---|
| Combinational ALUTs for logic | 126,275 | **110,011** | 83,820 | **131%** |
| DSP blocks | 124 | **96** | 112 | **86%** |
| Dedicated logic registers | 68,809 | 69,183 | 83,820 | 83% |
| Block memory bits (M10K) | 1,849,281 | 1,850,305 | 5,662,720 | 33% |
| Analysis & synthesis | 0 errors, 80 warnings | 0 errors, 81 design warnings | | |

The extra warning is the one the new inferred RAM earns: `comp[]` is now a
16×64 block RAM rather than 1,024 combinational nodes, so it carries the same
`WINFER_RAM_PASS_THROUGH_LOGIC_INSERTED` note as the other nine inferred RAMs.
No new width, index or multiple-driver warnings: the design maps clean.

The 3D engine's throughput after serialisation: a vertex is 10 clocks (6.7 M/s
against 369 k/s needed), a composite rebuild 64 clocks whenever a matrix
command changed either matrix (measured on the next vertex, not on the
command), MTX_SCALE 12 clocks and MTX_TRANS 9. All of that sits inside GXSTAT's
busy window, which now covers the pipeline, so a game polling `GXSTAT.27`/bit 0
sees the engine busy exactly as long as it is.

## Full compile after item 3

`quartus_sh --flow compile NDS` on `5CSEBA6U23I7`, run from `/tmp/ndsfull` (the
fitter cannot create `incremental_db` under OneDrive), 43:30 wall time, peak
virtual memory 4.6 GB:

| | result | device | use |
|---|---|---|---|
| Analysis & synthesis | 0 errors, 100 warnings | | |
| Combinational ALUTs for logic | **83,997** | 83,820 | **100.2%** |
| Dedicated logic registers (synth) | 59,318 | 83,820 | 71% |
| Block memory bits (M10K) | 1,866,740 | 5,662,720 | 33% |
| DSP blocks | 96 | 112 | 86% |
| Fitter | failed: 84,123 combinational nodes | 83,820 | **100.4%** |
| Fitter ALM estimate | 58,131 | 41,910 | 139% |

That is **303 combinational nodes** from fitting, against 58,059 over for the
first full compile, 42,628 after items 2 and 4, and 26,191 after item 1 alone.
The fitter still stops before placement (`Error 170011`, then `11802`), and its
own ALM count is the pessimistic reading of the same design: an ALM holds two
4-input LUTs only when they share inputs, so 84,123 nodes that pack badly look
like 58,131 ALMs. No placement means no routing, no timing analysis and no Fmax
report from this build.

### Why 303 nodes is not the gap

The node count and the ALM count are not the same wall, and the fitter quotes
both: `84,123` combinational nodes against `83,820`, and **58,131 ALMs against
41,910 (139%)**. The second number is the one that decides it.

An ALM holds two 4-input LUTs and reports two dedicated registers, so the
capacity is 41,910 ALMs = 83,820 nodes = 83,820 registers. The design uses
83,997 nodes and 59,318 registers. With *perfect* co-location — every register
in the same ALM as the LUT that drives it — that needs `max(83,997/2, 59,318/2)
= 41,999` ALMs, which is 89 ALMs (0.2%) over. So 303 nodes is the gap only in
the best case, and the fitter's 139% says the placer is not going to reach it:
at the packing ratio it quotes (1.45 nodes/ALM against 1.5 for a perfectly
packed ALM) the design needs roughly 60,000-65,000 nodes to fit, i.e. **20,000
nodes / about a quarter of the logic**, not 0.4%.

That is the sum the ranked list below adds up to, and it is why the next step
is items 5-10 rather than another few hundred nodes: registers already occupy
71% of the device on their own, so there is no LUT headroom left to spend.

Most of the 110,011 → 83,997 drop is not item 3: the line-buffer trim measures
6,436 ALUTs across the two renderers (3,218 each, A/B above). The rest came
from the burst-fetch and OAM-scan work that landed between the two builds.
Registers fell 69,183 → 59,318, of which 2 × 8,738 belongs to item 3.

There are no warnings on `lbuf`: the RAM infers cleanly, 8,704 bits per
renderer (128 words x 68 bits, four pixels of `{opaque, rgb}` each). Quartus
17.0 maps it as a Simple Dual Port RAM, 128 x 68, with no Info 276009, and the
fitter spends **two M10K blocks** on it (20,480 implementation bits). The pair
form of the same buffer (256 x 34) took **one** (10,240 bits), so the quad word
that halved the backdrop fill costs one extra M10K per renderer -- four of the
553 for both. The lane select on the read path is all the logic it adds. The
`Total RAM Blocks 0 / 553` row in `NDS.fit.summary` is an artefact of the
aborted placement, not a memory total; the bit count above is the reliable
figure (33%, ~183 block-equivalents of the 553). There are no critical warnings
any more: the two `Critical Warning (127005)` lines that used to appear here
were the SPU MIF depth notes, fixed by padding those tables to the depth the
synthesiser builds.

Item 3 first went in as a *single* write-through shadow and came back out: the
shadow only answers a completed line, while the composite pass for line y+1
runs across the whole of line y, so every line after the first came out as
backdrop. The fix is the second display bank the estimate above called for —
the display reads the finished line from one bank while the composite builds
the next in the other — and it is now in:

| | `ramstyle = "logic"` | in block RAM |
|---|---|---|
| `renderer_2d` combinational ALUTs | 12,820 | **9,602** |
| `renderer_2d` dedicated registers | 16,811 | **8,073** |
| `renderer_2d` block memory bits | 0 | **8,704** (128 × 68 = 256 × 34), 2 M10K |
| `tb_renderer_2d` | PASS | PASS (line fetch 1,039 clocks) |
| `tb_composer`, `tb_3d_path` | PASS | PASS |

Both columns are the same source mapped twice (the second with `ramstyle =
"logic"` on `lbuf`), so the difference is the trim itself: **3,218 ALUTs and
8,738 registers for one renderer**, against the 3,342 / 10,752 the probe
predicted for the buffer plus its bank mux. Two renderers is ~6,400 ALUTs.

Three things had to be got right beyond deciding where the array lives:

* The composite writes into `~front_is_a` and that alone — not into
  `~(front_is_a ^ swap)`. The swap pulse lasts the single cycle before the
  front flop moves, which is fine for the read address but pointed the *write*
  at the bank about to be displayed and split a fill across both banks.
* The mirror address is `{bank, x[7:1]}`, seven bits of pair. An eight-bit
  slice (`x[8:1]`) concatenates to 256 + pair, past the end of a 256-entry
  array; every back-bank write was dropped and only the front bank ever got
  pixels.
* Inference needs the whole memory in one process: the display read first and
  a *single* write statement last, fed by enable/address/data registers that
  the fill and the composite both set. Split across two processes, or with two
  write sites in one process, Quartus reports Info 276009 ("unsupported
read-during-write behavior") and builds 10,752 registers instead. The word
is 68 bits wide, not 84: only `{opaque, rgb}` of each pixel is ever read back,
so the kind/priority bits are dropped rather than stored.

The working bank (`wbank`) stays in registers: its read-modify-write must land
in the same cycle as the write, which a simple dual-port cannot do. That is the
5,376 registers still there.

## The BIOS SWI bank (`swi_hle`)

`swi_hle` is new logic, not a trim, so it is worth pricing: mapped alone as
top level (`quartus_map`, `5CSEBA6U23I7`, family defaults), it is **1,214
combinational ALUTs and 788 registers**, no memory bits and no DSP. In the
design there are two of them, one per core, and they cost more there than
alone because of the muxing onto each core's own master: **1,397 + 1,387 =
2,784 combinational ALUTs and 1,574 registers** (the per-entity table in
`NDS.map.rpt`). Neither instance raises a synthesis warning.

Where it goes: the byte-lane generator and the variable shift in BIT_UNPACK and
RL are one 32-bit shifter; Div/Sqrt share a 32-bit subtract-compare adder and
the 22-bit count; CpuSet/CpuFastSet reuse the same address incrementer as the
LZ77/RL copy loops. Nothing here is a table — the LZ77/RL windows live in
memory, not in flops — so there is no cheap second trim: the shifter is the
only candidate (it is the largest single piece, shared by three calls), and
removing it would cost bit-packed BIOS formats that games do use. If the fit
margin disappears, this module is the first thing to look at with `quartus_map`
before touching the renderers again.

## Full compile with the BIOS SWI bank

`quartus_sh --flow compile NDS` on `5CSEBA6U23I7`, run from `/tmp/ndsfull` as
a clean build (no `db/`, no `incremental_db/`), 34:44 wall time, peak 3.3 GB
resident:

| | result | device | use |
|---|---|---|---|
| Analysis & synthesis | 0 errors, 150 warnings | | |
| Combinational ALUTs for logic | 87,111 | 83,820 | **104.0%** |
| ALMs needed (mapper) | 62,881 | 41,910 | **150%** |
| Dedicated logic registers (synth) | 60,816 | 83,820 | 73% |
| Block memory bits (M10K) | 1,865,716 | 5,662,720 | 33% |
| DSP blocks | 96 | 112 | 86% |
| Fitter | failed: **87,237** combinational nodes | 83,820 | **104.1%** |
| Fitter ALM count | 59,843 | 41,910 | **143%** |

The fitter stops at node-count legality, before placement:

```
Error (170011): Design contains 87237 blocks of type combinational node.
                However, the device contains only 83820 blocks.
Error (11802):  Can't fit design in device.
```

So the answer to "does the A6 still fit" is **no**, and it did not fit before
this change either — the previous recorded build was 84,123 nodes (303 over),
this one is 87,237 (3,417 over). The bank accounts for 2,784 of those nodes
(1,397 in `arm7_core`, 1,387 in `arm9_core`); the other ~630 come from the
muxes that put the engine's requests onto each core's bus master.

There is no timing report from this build, and no `NDS.rbf`: placement never
runs, so TimeQuest never runs. Any Fmax claim about this tree (including the
67.03 MHz core domain) is from an earlier, smaller design and does not cover
the added logic.

### Sharing the engine (landed)

`swi_share` now arbitrates one `swi_hle` between the two cores, and the two
per-core instances are gone. Mapped again with `quartus_map` (same device and
settings):

| | before | after | device | use |
|---|---|---|---|---|
| Combinational ALUTs for logic | 87,111 | **85,696** | 83,820 | **102.2%** |
| ALMs needed (mapper) | 62,881 | **62,271** | 41,910 | **149%** |
| Dedicated logic registers | 60,816 | **60,181** | 83,820 | 72% |
| Analysis & synthesis | 0 errors, 150 warnings | 0 errors, 86 warnings | | |
| Fitter (full `quartus_fit`, 21:40) | failed: 87,237 nodes | failed: **85,822** | 83,820 | **102.4%** |
| Fitter ALM count | 59,843 | **59,072** | 41,910 | **141%** |
| Fitter registers | 59,993 | **59,358** | 83,820 | 71% |

The two engines were 1,397 + 1,387 ALUTs and 1,574 registers; the shared bank
is 1,550 ALUTs (1,448 of them the engine, 102 the arbiter) and 793 registers.
Net: **1,415 ALUTs and 635 registers saved**, which is what the 2,784 → 1,550
per-entity diff predicts.

Still not a fit. The fitter reports **85,822 combinational nodes against
83,820 (102.4%)** and stops at node-count legality, so placement never starts,
TimeQuest never runs and there is no `NDS.rbf` — the same `170011` / `11802`
pair as before, only 2,002 nodes over instead of 3,417. Its own ALM count fell
59,843 → 59,072 (141%) and registers 59,993 → 59,358.

At 141% ALMs the honest gap is still the ~20,000 nodes the ranked list above
calls for: registers alone are 71% of the device, so node-count shaving does
not reach a fit until items 5-10 land. Nothing about a timing claim survives
this either — any Fmax figure for the 67.03 MHz core domain predates the HLE
work and does not cover it.

What the sharing cost, and why it is not free: the engine is started by a
pulse the arbiter generates, not by the caller's level, because two callers
can both be holding `go` when the engine changes hands and a muxed level would
never fall between them. `swi_hle` also dispatches on the rising edge of `go`
now, so a request that outlives its completion cannot re-run the call — the
per-core version relied on the core dropping `go` in the `done` cycle, which
is true but fragile. Both are covered by `tb_swi_share` (44 checks), and the
ARM7/ARM9 benches still pass unchanged (43 and 109 checks).

## The capacity settings, measured (2026-11-03)

The shipping build at the time was 4,168 of 4,191 LABs (99%) while the same fit
used 39,254 of 41,910 ALMs (94%), and that gap is the question: ten ALMs to a
LAB means 4,168 LABs *are* 41,680 ALM slots, and 2,426 of them sat empty. Three
settings were tried against it. Two move nothing, and the third is worth 9
LABs.

| build | ALMs | registers | LABs | peak interconnect | setup worst | fit |
|---|---|---|---|---|---|---|
| shipping† | 39,254 | 31,129 | 4,168 | 89.3% | -9.155 | 00:56:15 |
| register + router duplication off† | 39,254 | 29,492 | 4,168 | 84.8% | not run | 00:49:29 |
| `PLACEMENT_EFFORT_MULTIPLIER 4.0` | 39,254 | 31,394 | **4,159** | 90.0% | **-8.475** | 00:45:00 |
| that setting + the CRT video modes + the RAM expansion pak (the pak tree)† | 39,729 | 31,179 | 4,181 | 91.6% | -8.354 | 00:50:53 |
| that + the firmware shadow's flag in its block RAM (today's tree)† | 39,083 | 30,691 | 4,154 | 79.8% | -8.376 | 00:46:36 |

**Duplication off.** `PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION OFF` removed
1,637 duplicate registers -- 31,129 to 29,492 -- and changed the ALM count by
zero and the LAB count by zero. The fitter's own breakdown says why: `[c] ALMs
used for registers` is 3,452 of the 40,132 placed, so the duplicates were
sharing ALMs the logic had already paid for. Registers were never the wall
(29,492 of 83,820 is 35%); the LAB is. Both switches, this one and
`ROUTER_LCELL_INSERTION_AND_LOGIC_DUPLICATION`, are reverted. They are
fitter-stage, so the map before them is byte-identical either way and only a
fit can price them -- which is why that row cost 49 minutes rather than 12.

**`OPTIMIZATION_MODE`.** It is still `BALANCED` in `NDS.qsf` while
`OPTIMIZATION_TECHNIQUE` is `AREA`, so it looked like a lever that had never
been pulled. Mapped with `AGGRESSIVE AREA` it produces **39,896 ALMs, 57,080
ALUTs and 28,538 registers -- every digit identical to the balanced map**, with
the same 46 warnings: the technique assignment wins and the mode has nothing
left to decide.

**Placement effort.** `PLACEMENT_EFFORT_MULTIPLIER 4.0` is the one that pays:
**4,159 LABs, 32 spare**, and setup 0.680 ns better at -8.475. It also costs
265 registers, raises the interconnect peak from 89.3% to 90.0%, and gives up
0.118 ns of hold -- still +0.130, positive in every domain -- and it shortens
the fit from 00:56:15 to 00:44:53, the placer spending its time once instead of
the router paying for a placement it did not like. The setting is in `NDS.qsf`
and is part of the shipping build.

Rebuilt from the committed tree, with nothing but the ten macros added and no
hand edits, the build reproduces every figure above and writes a
**bit-identical `NDS.rbf`** (sha256 `f227095515d0b4df...`). Only the wall-clock
minutes move between runs -- 45:00 here, 6:32 of it routing -- so the figures
quoted in this file are from that clean run.

The rest of the gap is packing, and the fitter prices its own shortfall:

```
[A] ALMs used in final placement                    40,132 / 41,910 (96%)
[B] estimate of ALMs recoverable by dense packing    1,716 (4%)
[C] ALMs unavailable                                   838 (2%)
      LAB-wide signal conflicts                           96
      LAB input limits                                   742
```

Nine LABs is 90 ALMs, about 5% of what that hint holds, so effort recovers a
real but small slice of it. There is no dense-packing assignment in 17.0 to ask
for the rest (`FITTER_EFFORT` is `Standard Fit` and
`ALM_REGISTER_PACKING_EFFORT` is already `HIGH`). The 838 is structural: 742
ALMs are lost to how many distinct inputs a LAB can take, which follows the
shape of the logic rather than the effort the placer spends.

So the LAB count still follows the LUT volume -- 25,803 of the 40,132 placed
ALMs hold LUT logic alone -- and a setting can recover the packing slack around
it, not the logic itself.

## The motion pak, measured (2026-11-14)

The slot-2 motion pak in `main_bus` (OSD bit 96) is a five-bit counter, a
17-step byte sequence, a 64 KB window decode, a byte-enable test and
three 8-bit axis values from the pad's sticks with a deadzone. Measured
on the same tree, macros and `SEED 2` as the fitter-noise section (stamp
261108), against that section's 4,157-LAB baseline:

| | baseline | with the pak |
|---|---|---|
| LABs | 4,157 / 4,191 | 4,142 / 4,191 |
| registers | 32,805 | 32,792 |
| `emu` setup slack | -8.210 | -8.417 |
| `emu` TNS | -49,244.967 | -56,615.113 |
| worst hold | +0.158 | +0.216 |
| peak interconnect | 90.5 / 90.0 / 94.4 % | 86.2 / 85.8 / 90.6 % |
| rbf | 3,748,048 | 3,765,048 bytes |

The design fits at this seed with 49 LABs spare instead of 34, and the LAB
and register counts moved down slightly.

### Across seeds

Seeds 4 and 5 on the same tree, one full compile each, to see how much of
the difference above belongs to the seed rather than the logic:

| seed | result | LABs | `emu` setup | `emu` TNS | worst hold |
|---|---|---|---|---|---|
| 2† | fits | 4,142 | -8.417 | -56,615.113 | +0.216 |
| 4 | failed to route (188026 / 11802) | -- | -- | -- | -- |
| 5 | fits | 4,132 | -10.975 | -56,916.851 | +0.256 |

The seed moves the setup slack by 2.558 ns between the two that route,
which is far more than the 0.207 ns the pak costs at a fixed seed, so
setup slack here is the seed's number before it is the design's. The
`emu` TNS is the opposite: -56,615 and -56,917 are 0.302 ns apart, and
both sit about 7.4 ns below the -49,245 the baseline tree measured at
`SEED 2`, so that change is the pak rather than the seed and is the one
number in this section worth acting on.

Seed 4 joining seeds 1 and 3 in failing to route is the other result:
three of five seeds fit. Seed 4 also reports a peak virtual memory of
9,365 MB on an 8 GB machine, so a failing seed is slow as well as
useless. One intermediate build in this directory produced a
3,679,032-byte rbf while the assembler still reported a compression ratio
of 1; that does not fit the reading and was not investigated.

## Slot-2 RAM expansion sizes (2026-11-15)

The row now picks Off / 8 MB / 16 MB, and the sizes are real: the pak
window at 0x09000000 grows from 0x09000000..0x097FFFFF to
0x09000000..0x09FFFFFF, and the SDRAM behind it moved down to make room.
What the 32 MB module actually holds, from the RTL rather than a datasheet:

| region | SDRAM halfwords | size |
|---|---|---|
| cart save data | 0x000000..0x0FFFFF | 2 MB reserved (M4) |
| main RAM | 0x200000..0x3FFFFF | 4 MB |
| palette/OAM overflow | 0x400000..0x4FFFFF | 2 MB reserved |
| VRAM banks | 0x600000..0x6B0000 | about 0.7 MB of an 8 MB reservation |
| expansion pak | 0x700000..0xFFFFFF | 18 MB |

The VRAM banks are what made this possible: `vram_arbiter` places them
from 0x600000 and `pbase` reaches only 0x90000 + 128 KB, so the 8 MB once
reserved for them was 7 MB of empty space. Moving the pak base from
0xA00000 to 0x700000 turns the old 8 MB region plus the 4 MB above it
into 18 MB, which is what a 16 MB pak needs.

That base now depends on a number in another module, so it is guarded:
`vram_arbiter` names the bank map's ceiling (`VRAM_SDRAM_TOP`, 0x6B0000)
and `tools/check_memmap.py` reads both it and `EXP_SDRAM_BASE` from the
RTL, failing if the pak base ever drops to or below the banks, or if less
than 64 KB separates them. Today the headroom is 0x50000 halfwords
(640 KB).

32 MB cannot come from that module at all: the pak alone is 16M
halfwords, the whole chip, and its window runs from 0x09000000 to
0x0AFFFFFF. So the 32 MB size is backed by DDR3 instead. The cart ROM
already lives there, and `ddr_bus_bridge` carries one 64-bit line per
transaction, so `exp_ddr` turns one halfword access into one line request
at line 0x200_0000 (256 MB in, past anything a cart slot can address) and
`ddr_arb` lets the pak and the cart take turns on that port. main_bus
keeps driving its usual held halfword request, and NDS.sv routes it to
`exp_ddr` instead of `mem_arbiter` when the size is 32 MB, so the bus
state machine never learns which memory answered.

The bus holds `req` across both halves of a 32-bit access, so `exp_ddr`
treats "the offset changed while `req` was still high" as the next beat
rather than waiting for `req` to drop; without that the second half would
stall forever.

What it costs, measured in `tb_exp_ddr` rather than estimated: one
halfword takes 6 clk_sys from `req` to `done` against a bridge that acks
in 2, and 12 against one that acks in 8, so the shim's own share is 4
clk_sys and does not follow the bridge. On top of that sits the DDR3 line
time, which these benches do not model.

The shim keeps two lines: the one the last access used, and the line
after it once the bus has been quiet for 8 cycles. A line is four
halfwords and `main_bus` asks for two per 32-bit access, so the second
half is a hit -- the bench counts one transaction for one `ldr` where it
counted two -- and a prefetched line answers in 2 clk_sys against 6 for
the fetch it replaces. The prefetch waits for that quiet period on
purpose. Firing at the first free cycle would put a fetch in front of
the next real access, and take a line from the cart, to gain nothing
while the port is already busy: `tb_pak_worst`, whose cart re-requests
every free cycle, never leaves an 8-cycle gap, so the cache leaves what
that bench measures alone bar one warm hit.

Stores are collected rather than sent one halfword at a time. `main_bus`
presents a 32-bit store as two halfword beats, so the shim holds the first
and merges the second into it, and the bench counts one line for the pair
where it counted two, with the merged enables reading 0x0F. A write is
answered in 2 clk_sys at either bridge latency, because nothing about it
waits for the port. The collected bytes go out before anything that would
read the line, before a write to a different line, and on their own when
the bus has been quiet for 8 cycles -- a lone halfword store that nothing
follows still reaches DDR3, which the bench checks by reading it back
after an idle gap. Writes also land in the cached copy of that line, so a
read that follows a store sees it without a fetch.

What contention adds is measured too, in `tb_pak_worst`, which runs the
real shim and arbiter against a 7-cycle line and a cart that re-requests
every free cycle: 12 clk_sys for a lone access, 19 worst and 16 mean
under that load, with the cart completing 14 lines across 8 pak accesses.
The mean is the one number the cache moves there, and it moves it by one
warm hit: the lone access fetches line 0, and the first streamed access
is then served from it. Nothing else in that bench is touched, because a
cart asking on every free cycle never lets the bus go quiet.
So the pak waits for about one cart line, not for a burst, which is what
the alternation is for. Both numbers scale with the line latency the
model is given; the 7 is `tb_ddr_bridge`'s model, not the DDR3 controller.

The DDR3 split has a guard as well: `check_memmap` now reads the pak's
line base and the cart's own line mapping (`{boot_slot, win_addr[25:3]}`)
and fails if the base ever drops inside the cart's range, and
`tools/test_check_memmap.py` breaks each split in turn to prove the guard
refuses it.

Lane arithmetic keeps a halfword inside one line (an
even offset never straddles two), so a partial write needs no
read-modify-write: the byte enables go to the DDR controller and it masks
the line write.

The pak's twelve window checks run twice: once against a mock that answers
the bus directly, and once -- compiled with `-DPAK_REAL` -- against this
shim, where the same words have to come back through the line cache, the
write buffer and the port handshake. That second run is what ties the
window tests to the hardware path; the mock alone would pass with a shim
that never issued a DDR3 access at all.

At 0x0A000000 the 32 MB pak covers the page this core gives the motion
pak, so that size shadows it -- a slot cannot hold both devices at once.
MiSTer's dual-SDRAM mode does not help here and is not used: it
repurposes the DDR3 pins, which this core drives as DDR3 for the cart.

Fit of the tree with the 32 MB pak, its line cache and its write buffer,
`SEED 2`, stamp 261115: 4,157 / 4,191 LABs (34 spare) and 39,119 / 41,910
ALMs, 33,283 registers, `emu` setup -8.751, TNS -54,941.052, worst hold
+0.259, rbf 3,738,524 bytes, 01:06:02 wall clock, no fitter or assembler
error.

Narrowing the shim's datapath -- a halfword out of a cached line and a
beat out of the store buffer as four-way 16-bit muxes instead of 64-bit
barrel shifters, and the flushed store merged into a cached copy by mask
instead of an eight-way byte loop -- is what moved the row above off the
one before it: 4,170 to 4,157 LABs, 39,214 to 39,119 ALMs, 33,358 to
33,283 registers. It buys 95 ALMs and 75 registers and gives back setup
slack, -8.266 to -8.751, with TNS 1,124 deeper and the bitstream 1,888
bytes larger. The trade was made for routing headroom, not for area: on
the same settings the seed that used to run out of routing now fits (see
the sweep below).

The write buffer was tried in a compact form too, and put back: two
halfword slots -- lane, data and byte enables each -- instead of a 64-bit
word with a byte mask, which is 29 fewer flops on paper. Built at `SEED 2`
it measured 4,174 / 4,191 LABs, 39,194 ALMs and 33,356 registers, against
4,157 / 39,119 / 33,283 for the form in the tree. Fewer flops, more
fabric: the fitter spent the difference duplicating the buffer for
routability, which is what it was already doing to the wide one. It also
moved setup the other way -- -7.917 and TNS -46,129.179 against -8.751
and -54,941.052 -- and took `pll_hdmi` from +0.157 to -0.470, so it is
not a change this tree can afford for 17 LABs of margin. The wide form
stays.

Moving the two cached lines into M10K was considered against that and not
taken. It would pull 128 registers out of the fitter's way, but a block
RAM read is registered: a hit would answer in 3 `clk_sys` instead of 2,
and the shim's own cost would go from 4 to 5, which is the property the
cache exists to protect. Trading a cycle on every hit for 128 of 4,157
LABs is the wrong side of that trade on a part that is 99 % full of
routing, not of registers.

The same tree before the write buffer, and before that narrowing, fitted
at 4,172 / 4,191 LABs, 32,642 registers, -8.248 / -48,507.556, hold
+0.248 and 3,733,660 bytes, so the buffer and the narrowing together cost
641 registers, give back 15 LABs, and move TNS 6,433 deeper -- at this
fill, inside what the sweep below shows seeds doing to each other. The 8/16
MB-only tree before the DDR3 path fitted at 4,122 LABs, -9.575 /
-54,038.768 with 32,605 registers -- recorded when that tree was built
at `3f91bda`, not rebuilt for this comparison -- so everything behind
the pak, cache and write buffer included costs 35 LABs, and setup is
0.824 worse than that baseline (-8.751 against -9.575).

The motion pak section above was measured before any of this, so its LAB
count is not comparable with these.

### Across seeds

Every `hold` column below is the `emu` domain's hold slack; above, a table
whose hold is the worst across every clock says `hold (worst)` in its
header.

Four seeds, each a full compile of the tree before the two bank writes were
captured:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,146 | 38,376 | 32,757 | -7.777 | -45,942.094 | +0.251 | -0.370 | 3,679,600 | 52:13 |
| 2 | 4,152 | 38,243 | 32,551 | -8.639 | -43,118.502 | +0.254 | +0.016 | 3,707,912 | 52:01 |
| 4 | 4,151 | 38,301 | 32,590 | -8.034 | -49,973.143 | +0.250 | -0.061 | 3,754,852 | 1:09:44 |
| 5 | 4,150 | 38,303 | 32,693 | -8.295 | -48,901.867 | +0.242 | -0.033 | 3,743,120 | 59:47 |

All four fit, with 45, 39, 40 and 41 LABs to spare. Nothing fails that
did not fail before: seed 2 closed the video path, and seeds 5, 4 and 1
missed it by 0.033, 0.061 and 0.370.

The same four seeds on the tree before the deferred link-register write,
kept because the paragraphs below quote it:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,152 | 39,169 | 33,318 | -8.559 | -53,402.246 | +0.249 | -0.418 | 3,794,856 | 51:12 |
| 2 | 4,157 | 39,119 | 33,283 | -8.751 | -54,941.052 | +0.259 | +0.157 | 3,738,524 | 01:06:02 |
| 4 | 4,169 | 39,093 | 33,207 | -8.409 | -51,033.563 | +0.075 | -0.188 | 3,731,896 | 59:30 |
| 5 | 4,159 | 39,241 | 33,355 | -7.526 | -47,247.484 | +0.253 | -0.360 | 3,764,240 | 48:44 |

All four fitted there too, with 39, 34, 32 and 22 LABs to spare. They
differed by 17 LABs, 1.225 ns on setup, 7,694 on TNS and 0.184 ns on
hold, and the spread did not follow the order of the seeds: seed 5
closed highest at -7.526, seed 2 lowest at -8.751, seed 4 tightest on
hold at +0.075. Comparing the two tables is the point of keeping both:
the `emu` column reordered -- seed 1 best at -7.777 where it was -8.559,
seed 5 third where it was best -- so setup at this fill follows the seed
and a change to the tree reshuffles the rows instead of shifting them
together.

`pll_hdmi` is the one path that does not clear on most of them: +0.157 on
seed 2, then -0.188, -0.360 and -0.418 on seeds 4, 5 and 1. That is the
closest thing to a failure in the table, and on that tree the seed the
`.qsf` names was the one where it closed.

Where the path is: the worst of them is `ascal|o_vcpt_pre3[3]` to
`ascal|o_fload[1]`, both on the 148.54 MHz video clock -- 6.203 ns of data
delay and -0.517 of skew against a 6.732 ns period. That is the
framework's scaler (`sys/ascal.vhd`), not this core's logic, and the delay
is nearly all routing, which is what 99 % fill leaves the fitter to work
with.

`SYNTH_TIMING_DRIVEN_SYNTHESIS`, which the `.qsf` had off, was tried
against it and does not fix it: at seed 1 it takes `pll_hdmi` from -0.418
to -0.228 and `emu` setup from -8.559 to -8.254, and at seed 2 it takes
`pll_hdmi` from +0.157 to -0.259, so it moves the path both ways and the
sign of the answer depends on the seed. It costs LABs (4,152 to
4,164 at seed 1, 4,157 to 4,167 at seed 2) and about 200 registers, while
`emu` setup improves on both (-8.559 to -8.254, -8.751 to -7.774) and
TNS improves by 12,245 at seed 2. The setting stays off because, on that
tree, the path it was reached for is the one it makes worse.

Timing-driven synthesis on the tree with the deferred link-register write
was measured at seeds 3 and 6, both with it on:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 3 | 4,118 | 38,203 | 32,140 | -9.381 | -44,749.704 | +0.250 | +0.150 | 3,755,072 | 55:14 |
| 6 | 4,143 | 38,159 | 32,193 | -8.212 | -42,160.637 | +0.235 | +0.047 | 3,719,736 | 44:54 |

Both fit, with 73 and 48 LABs to spare, and both close the video path.
That is the seed and not the switch, and seed 2 built both ways on this
tree is what says so:

| seed 2 | LABs | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| switch off | 4,152 | 38,243 | 32,551 | -8.639 | -43,118.502 | +0.254 | +0.016 | 3,707,912 | 52:01 |
| switch on | 4,153 | 38,195 | 32,234 | -8.115 | -41,635.751 | +0.251 | -0.186 | 3,724,716 | 45:53 |

One setting between them: the switch buys 0.524 ns of `emu` setup, 317
registers, 48 ALMs and 1,483 of TNS, and spends 0.202 ns of the video
path paying for it -- the endpoint it was reached for. So the runs at
seeds 3 and 6 close because those seeds place the path, not because the
switch helps it, and the direction matches the old tree: at seed 2 the
switch moved `pll_hdmi` from +0.157 to -0.259 there and from +0.016 to
-0.186 here. The setting stayed off.

The same two seeds were fitted again after both bank writes were captured,
with timing-driven synthesis still on:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 3 | 4,096 | 37,552 | 32,042 | -8.329 | -40,481.898 | +0.248 | +0.013 | 3,702,672 | 48:51 |
| 6 | 4,092 | 37,463 | 32,005 | -7.858 | -42,407.109 | +0.252 | +0.138 | 3,686,540 | 1:01:56 |

Both fit with more room than any row above -- 95 and 99 LABs spare, where
the four-seed sweep's best was 45 -- and 116 and 205 fewer ALMs than the
shipped seed. Both close the video path, seed 6 by 0.138 ns against seed
3's 0.013, where the shipped seed 2 with the switch off misses it at
-0.064. On `emu` setup the two seeds land 0.471 apart (-8.329 and -7.858)
and 1,925.211 apart on TNS, and both are shallower than seed 2's -8.907;
both also carry about a thousand fewer registers, 32,042 and 32,005
against 33,043.

That is a seed comparison as much as a switch comparison, so seed 2 was
built both ways on this tree:

| seed 2 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| switch off (shipped) | 4,125 | 37,668 | 33,043 | -8.907 | -44,808.642 | +0.254 | -0.064 | 3,695,232 | 1:03:38 |
| switch on | 4,092 | 37,559 | 31,959 | -7.940 | -45,601.081 | +0.252 | -0.207 | 3,726,460 | 47:42 |

One setting between them, and it is the trade the old tree showed: 0.967 ns
of `emu` setup, 33 LABs, 109 ALMs, 1,084 registers and 15:56 of wall, paid
for with 0.143 ns of the video path (-0.064 to -0.207), 792.439 of TNS and
31,228 bytes of bitstream. The switch is not a way to close the video path
on this tree either -- it spends the endpoint it was reached for, as it did
at +0.016 to -0.186 before the deferred link register.

What closes it is the seed: seed 6 reaches the same 4,092 LABs with the
switch on and lands the video path at +0.138, and its `emu` setup is 0.082
better than seed 2's with the switch on (-7.858 against -7.940). So on this
tree seed 6 dominates seed 2 in both configurations -- fewer LABs than the
shipped seed, a shallower `emu` path than either seed-2 build, and the only
one of the three that closes the video path.

The configuration was left as it stood, and `NDS.qsf` named seed 2 with the
switch off until the RTC row at the end of this file moved it to seed 4.
Moving to seed 6 would have needed a recorded bitstream and the board -- the
seed does not change the benches, and this fit changed nothing but the two
settings.

That a path at 99 % fill can be moved half a nanosecond by a synthesis
switch, in either direction, is the honest reading: this one is not a
constraint mistake that a knob corrects. Closing it on every seed means
pipelining inside `ascal` or running the scaler on the 1x pixel clock
instead of the 2x it uses; both change video timing, and neither can be
checked without the board. Nor is gate-level timing simulation an
alternative on this install: `quartus_eda NDS --simulation --tool=modelsim
--format=verilog` writes `simulation/modelsim/NDS.vo` in 22 seconds, but the
writer reports `Warning (10905)` that the functional netlist is the only type
this device supports, so there is no `.sdo` to back-annotate. Static timing
analysis and the bench suite are what this machine can check; the board is
the rest.

The store buffer was tried as the same kind of lever and also refused.
Dropping the cached copy of a line instead of merging the store into it
takes a 64-bit mask and two 64-bit merges out of the shim, and the bench
still passes with the read after a store refetching the line. At seed 4 it
came out worse on every axis: 4,169 to 4,172 LABs, 39,093 to 39,221 ALMs,
33,207 to 33,341 registers, `emu` setup -8.409 to -9.672, TNS
-51,033.563 to -58,463.849, `pll_hdmi` -0.188 to -0.299. The muxes it
removed were shared with the read path, so the fitter had been paying for
them once; the refetch cost is real and the saving was not. Reverted.

For `emu` setup the same holds. Its worst path at seed 4 ran from
`arm9|insn[12]` to `arm9|r14_b[1][18]`, -8.409: an instruction bit reaching
the link register's write enable and the bank behind it, inside one 14.9 ns
cycle at 67.027964 MHz. Nothing settable from the `.qsf` shortens that --
timing-driven synthesis gets -7.774 at seed 2 and -8.254 at seed 1 and
takes the video path with it.

The register itself was worth attacking, and it worked. `insn[12]` is Rd[0]
deciding whether a write lands in the banked link register, and it reached
85 cells before touching `r14_b[1][18]`; the fitter was duplicating decode
to meet a cone that starts at the instruction word. `insn` is only valid
for the execute cycle, so there is no spare state to move the write into
without putting a bubble in front of every instruction. Instead the select
is captured in a register (`lr_v`, `lr_m`, `lr_val`) and committed on the
next edge, with the four readers of the bank taking the pending value
through `lr_rd` -- so the compare starts at a flip-flop instead of the
instruction word and the architecture sees exactly what it saw before.

At seed 4 that is 4,169 to 4,151 LABs, 39,093 to 38,301 ALMs, 33,207 to
32,590 registers, `emu` setup -8.409 to -8.034, TNS -51,033.563 to
-49,973.143 and `pll_hdmi` -0.188 to -0.061, for a bitstream 22,956 bytes
larger and a flow of 1:09:44 against 59:30. The four-seed table above was
measured before this change and is left standing as it was; seed 4 is the
row that shows what it did.

Seed 2, the shipped one, was rebuilt on this tree afterwards: 4,152
LABs / 4,191, 38,243 ALMs, 32,551 registers, `emu` setup -8.639, TNS
-43,118.502, hold +0.254, `pll_hdmi` +0.016, 3,707,912 bytes, 52:01. The
video path still closes, by 0.016 ns where the old row had 0.157, and
`emu` setup and TNS both move the good way against that row (-8.751 to
-8.639, 11,823 shallower), so the deferred write did not cost the shipped
seed the one domain it was closing.

Which path is next was measured on that same seed-2 fit. The worst `emu`
setup path is no longer the link register: it runs from
`arm9|regs[4][29]` to `r8u_b[2][10]`, -8.639, through 25 cells and 25
hops, 22.733 ns of data path against a 14.917 ns relationship. 17.174 of
those nanoseconds are routing, 0.69 a hop, and the hops walk from X29 to
X27 to X19 and back to X29; the remainder is 25 cells, mostly the
register-file read mux (`rp_c[29]`) and the `t32b` decode, with the
fitter's own LUT (`OTERM1910`) in front of the banked write. So this one
is both deep and spread: the same shape as the video path, one level
further in, and `r8u_b` is the user-mode r8..r12 bank taking the same
instruction-driven write select that `r14_b` took.

Whether that select is worth attacking was measured on the same fit, not
assumed. Of the 200 worst `emu` setup paths, 200 start at `regs[...]` and
none at `insn[...]`, and the worst path that does start at the
instruction word is `arm7|insn[0]` to `arm7|r13_b~154` at -7.728 -- 0.911
ns clear of the worst path and better than every one of the 200. So the
select cone is not on the failing list: the 25 cells of the worst path
carry value from the register file into the bank, and deferring a write
select there -- the change that took `r14_b` from -8.409 to -8.034 --
would shorten a path that already clears the failure by 0.9 ns. The next
lever for `emu` setup is placement or a stage in the read path, not
another deferred select.

A LogicLock region around the ARM9, the obvious next try for those 17 ns
of routing, cannot be measured here. This install is Quartus Prime Lite
17.0, and the mapper reports Critical Warning (140003) twice -- once per
stage -- that the licence does not support LogicLock regions and that
the software removes them automatically. The assignment syntax itself is
accepted, which is what made the first attempt look possible: region
properties take `-section_id` (`LL_ENABLED`, `LL_AUTO_SIZE`, `LL_STATE`,
`LL_CORE_ONLY`) and membership takes both `-to` and `-section_id`, so the
project parses and fits with the block in the `.qsf`. It is deleted
before placement, which means the build is seed 2 again and says nothing
about the routing. A floorplan needs a subscription licence; on this
machine the placement half of the `emu` question is out of reach, and
only the stage in the read path is left measurable.

Seed 5 is the one that changed sides. On the tree before the shim's
datapath was narrowed it packed 4,129 LABs and then ran out of routing,
43:53 in, reporting 188005 (excessive demand for the available routing)
and 11802 (cannot fit). It now routes. What the shim gave up to get there
is the two 64-bit barrel shifters that pulled a halfword out of a cached
line and a beat out of the store buffer, each now a four-way 16-bit mux,
and the eight-way byte loop that folded a flushed store into a cached
copy, now a mask and a merge.

The LAB count alone does not show the edge: the rows above read 98 or
99 % either side of the narrowing, and the two seeds fitted before it did
so by 21 and 28 LABs. That is why the sweep is worth running after every
change to the tree.

A seed's outcome is not a property of the seed -- seed 4 failed to route
on the tree before the expansion work and fits here -- so a sweep says
what this tree does at the edge, not what a seed will always do. It is
also not stable to the run: seed 5 was built twice here, and the second
build repeated its counts to the register (4,159 LABs, 33,355 registers,
-7.526) while its wall time moved from 01:21:54 to 48:44 under a
different load. Counts and slacks are reproducible; minutes are not.

### Staging the bank writes, measured (2026-11-18)

The two failing bank writes took the link register's treatment: the select
and the value are captured and committed on the next edge, and the readers
take the pending entry. On the ARM9 that is `r8u_v`, `r8u_i` and `r8u_val`,
read back through `r8u_rd` by the user-bank read port and by the FIQ
swap's entry branch; the bulk `SWAP8` still writes the bank directly,
because it replaces all five entries at once and its path carries no read
mux. On the ARM7 it is `lr_v`, `lr_m` and `lr_val`, read back through
`lr_rd` by the four readers of `r14_b`, and BL's link write fills the same
registers instead of the bank. The link-register commits sit at the top of
their clocked block, so an exception entry -- which writes its own bank
later in the same block -- still wins the edge. The user-bank commit is
deliberately the last statement in its block instead: it belongs to the
instruction before the current one and has to outrank the FIQ entry swap,
which copies the `regs` shadow in and never saw an LDM or STM with S=1.

| seed 2, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| link register captured | 4,152 | 38,243 | 32,551 | -8.639 | -43,118.502 | +0.254 | +0.016 | 3,707,912 | 52:01 |
| both bank writes captured, immediate port | 4,125 | 37,668 | 33,043 | -8.907 | -44,808.642 | +0.254 | -0.064 | 3,695,232 | 1:03:38 |

Both paths the change was reached for are gone: of the 30 worst `emu` setup
paths on the new fit, none ends at `r8u_b` or `r14_b`, where the previous
fit's worst path was `arm9|regs[4][29]` to `r8u_b[2][10]` at -8.639. What
replaced it is the write into `regs` itself -- `arm9|rp_ic[2]~3` to
`arm9|regs[13][7]`, -8.907 -- which is the register file's one write port
and cannot be deferred without putting a cycle in front of every
instruction.

Seed 6 places that wall from a different start and keeps it: its worst `emu`
path is `arm9|insn[26]` to `arm9|regs[1][20]` at -7.858, 21.956 ns of data
delay against the same 14.917 ns relationship, and all 30 of its worst paths
end at a `regs` write. None ends at `r8u_b` or `r14_b`, so the captures hold
at that seed too; only the margin moves. That is why the seed is a decision
about where the wall sits, not a fix for it.

The fitter also warns once per build that `r8u_b` is assigned but never read.
It is read: the bank appears in the map report as 32-bit `r8u_b[n][m]` cells,
and `tb_arm9`'s STMIA^ and LDMIA^ cases write it and read it back. The front
end does not follow the read through `r8u_rd`, so the warning is a tool
artefact rather than a bank that optimised away.

So the fit moves the wrong way by 0.268 ns of `emu` setup and 1,690.140 of
TNS while using 27 fewer LABs (66 spare instead of 39), 575 fewer ALMs, 492
more registers and a 12,680-byte smaller bitstream. The video path moved
from +0.016 to -0.064 on the same `ascal|o_vcpt_pre3` endpoints, so seed 2
no longer closes it on this tree. Neither number is attributable to the
captures at this fill -- the netlist changed and the seed places it again --
but both are what that build does, and the LAB margin is the one
that decides whether the next change fits at all. The bench suite is 47
step(s), 47 passed, 0 failed with both captures in.

### Seeds on the bank-write tree (2026-11-18)

Four seeds fitted from the tree that carries both bank writes, at the
shipped timing switch and placement effort, so the rows differ in
nothing but the seed:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,123 | 37,711 | 32,966 | -8.694 | -45,129.477 | +0.239 | -0.313 | 3,714,024 | 47:39 |
| 2 (shipped) | 4,125 | 37,668 | 33,043 | -8.907 | -44,808.642 | +0.254 | -0.064 | 3,695,232 | 1:03:38 |
| 4 | 4,140 | 37,657 | 33,002 | -8.167 | -48,683.455 | +0.248 | +0.075 | 3,719,728 | 55:54 |
| 5 | 4,129 | 37,731 | 33,036 | -8.426 | -47,619.350 | +0.252 | -0.182 | 3,695,044 | 1:02:26 |

All four route. The `emu` domain fails at every seed, between -8.167 and
-8.907; what its worst path is was measured at seeds 2 and 6 above, and
nothing here moves it, because the seed cannot move a wall that the
netlist built. The seed does move the number by 0.740 ns, which is the
size of the effect a single fit would otherwise attribute to the change
that shares its tree.

Area moves by 17 LABs across the four (4,123 to 4,140), less than the 66
LABs of headroom the seed-2 fit leaves. The seed that uses the most of
it -- 4 -- is also the only one that closes the video path, at +0.075
where seed 2 on that tree sits at -0.064: 15 LABs and 0.740 ns of `emu`
setup for a path that clears instead of missing. That is not a free
switch of the shipped seed, because the release was measured at seed 2
and a shipped-seed change has to be run through the release path, not
read off this table.

The wall times spread from 47:39 to 1:03:38 for the same work, so they
are machine load rather than the seed; the counts and the slacks are the
seed's.

### Driving the write port from flops (2026-11-18)

The `emu` domain failed on paths into the register file's write port, so
the single-register decode sites now capture their value and the port is
committed from flops on the next edge. Every converted site ends in
`S_FETCH`, which reads no general register, so the value is in `regs`
before the next instruction decodes. Both fits are seed 2, timing-driven
synthesis off, placement effort 8.0:

| seed 2, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, immediate port | 4,125 | 37,668 | 33,043 | -8.907 | -44,808.642 | +0.254 | -0.064 | 3,695,232 | 1:03:38 |
| both bank writes captured, ARM7 port immediate | 4,126 | 38,603 | 31,618 | -6.715 | -25,738.048 | +0.245 | -0.042 | 3,749,628 | 1:12:46 |

`emu` setup moves 2.192 ns and TNS 19,070.594 in the fit's favour with
the seed, the switch and the effort unchanged. The seed alone moved setup
by 0.740 ns on the tree before this one, so 2.192 ns is more than a
placement roll. A standalone `quartus_sta` probe of the fit says where it
went: all 30 of the worst `emu` setup paths end at `arm7|regs`, led by
`arm7|insn[3]` and `arm7|insn_thumb` into `arm7|regs[6][20]` at -6.715,
20.789 ns of data delay against the 14.917 ns relationship. None of the
30 touches the ARM9's register file or `r8u_b`, where the previous fit's
worst path ended, so the ARM9 write port left the wall -- and the same
wall now sits on the ARM7, which still writes its register file
immediately.

Area is close to a wash: one LAB more, 65 spare instead of 66, 935 more
ALMs and 1,425 fewer registers. The deferred port is 41 flops --
`pw_en`, `pw_sel`, `pw_val` and `pw_mode` -- so the rest of the design
lost 1,466 registers as the decode left the bank. The bitstream is
54,396 bytes larger, hold is 0.009 ns tighter, the video path improves
0.022 ns and still misses at -0.042, and the fit took 9:08 longer.

Seed 4 was fitted on this tree as well, because it was the one seed that
closed the video path on the tree before it. It does not repeat that here:

| seed 4, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| seed 4 on this tree | 4,144 | 38,678 | 31,642 | -7.127 | -31,937.036 | +0.245 | -0.337 | 3,732,324 | 53:46 |

Eighteen more LABs, 47 spare instead of 65, and worse on both slacks:
0.412 ns of `emu` setup and 0.295 ns of the video path. The seed that
closed the video path on the tree before this one does not close it here,
which is the sweep's point seen from the other side: a seed's outcome
belongs to the tree it places, not to the seed. The shipped seed stays 2.

The bench suite was run against this tree before the fit: 47 step(s), 47
passed, 0 failed.

That was the tree the core shipped from for one fit. The `(shipped)` tags
in the tables above name the settings -- seed 2, timing-driven synthesis
off, effort 8.0 -- which have not changed; the figures beside them are the
tree before this change. The ARM7's port came next, below.

### Driving the ARM7 write port from flops (2026-11-20)

The probe above left the wall on the ARM7: all 30 of that fit's worst
`emu` paths ended at `arm7|regs`, led by `arm7|insn[3]` into
`arm7|regs[6][20]` at -6.715, while the ARM9's port -- already moved
behind flops -- had left the list. The same treatment goes to the other
core now: 15 single-register decode sites capture their select and value
into `pw_en`/`pw_sel`/`pw_val`/`pw_mode`, and the port is committed on
the next edge. Each of them ends in `S_FETCH`, which reads no general
register, so the value is in `regs` before the next instruction decodes.
The four sites that write two registers from one instruction -- a long
multiply's pair, a load with its writeback -- keep the immediate port,
because one pending write cannot carry both. Both fits are seed 2,
timing-driven synthesis off, placement effort 8.0:

| seed 2, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| ARM9 port from flops, ARM7 immediate | 4,126 | 38,603 | 31,618 | -6.715 | -25,738.048 | +0.245 | -0.042 | 3,749,628 | 1:12:46 |
| both bank writes captured, ARM7 port from flops | 4,105 | 37,529 | 31,713 | -5.207 | -18,145.820 | +0.255 | +0.109 | 3,726,228 | 49:07 |

Every column moves the right way this time: 1.508 ns of `emu` setup,
7,592.228 of TNS, 21 LABs (86 spare of 4,191 instead of 65), 1,074 ALMs,
23,400 bytes off the bitstream and 23:39 off the flow, for 95 more
registers. The video path clears at this seed for the first time, -0.042
to +0.109, and its worst path is a different one: `ascal|o_vcpt_pre3`
is out of the top five, which `ascal|o_v_hmin_adj[11]` into
`ascal|o_radl3[11]` now leads at +0.109.

A `quartus_sta` probe of the new fit says where the wall went, and it is
not the same wall. All 30 of the worst `emu` paths now *start* at the
ARM9's register file -- `arm9|regs[4][15]`, `arm9|regs[1][8]`,
`arm9|regs[6][8]~DUPLICATE` -- and end in the operand mux behind it,
`arm9|rm_val[30]~60_OTERM5278` and `arm9|rp_c[30]~130_OTERM5246`, led by
-5.207 with 19.324 ns of data delay against the 14.917 ns relationship.
None of them touches the ARM7's register file any more. That is a read
path, not a write port: the array drives the mux that feeds the shifter,
and no capture in front of a write address changes it.

One fit at one seed, so 1.508 ns is this build's number rather than a
repeatable effect: the seed spread measured two trees back was 0.740 ns
at a fixed tree, and this is twice that, but that spread belongs to
another netlist. What the fit does say without a sweep is that the ARM7
write port is nowhere in the worst 30.

The bench suite was run against this tree before the fit: 47 step(s), 47
passed, 0 failed.

That tree shipped for one fit; the ARM9's long multiply came next.


### The ARM9's long multiply, split across two states (2026-11-20)

The probe on the ARM7-port tree left its worst `emu` path on the ARM9's
long multiply: `regs[4][15]` through the `rp_c` read port into
`Mult1|ay[15]`, out through a DSP carry chain and the 64-bit `Add45`
chain into two write muxes, and on into the read-through mux of the
register it had just written -- 19.324 ns of data delay against a
14.917 ns relationship, 47 cells in 10 levels. Three quarters of that
is one cycle doing four things: read, a 32x32 product, a 64-bit
accumulate and two writes.

Both long-multiply groups -- UMULL/UMLAL/SMULL/SMLAL under `insn[23]`,
and SMLALxy -- now capture their operands where the instruction
decodes, `S_ML1` latches the product into `ml_p`, and `S_ML2` adds the
accumulator, sets N and Z and writes both halves. Real ARM9 silicon
takes five to six cycles for these; this takes three, and no longer
tries to take one. Both fits are seed 2, timing-driven synthesis off,
placement effort 8.0:

| seed 2, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| ARM7 port from flops, one-cycle multiply | 4,105 | 37,529 | 31,713 | -5.207 | -18,145.820 | +0.255 | +0.109 | 3,726,228 | 49:07 |
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |

Everything moves the right way, and the area is the surprise: 76 LABs
and 3,176 ALMs come back, 38 registers with them, the bitstream shrinks
75,652 bytes and the flow 8:11. The registered multiplier is what the
fitter wanted -- the LUT partial-product tree it had built around the
DSP block goes away. `emu` setup gains 0.832 ns and TNS 6,030.589,
the video path 0.207 (to +0.316), and hold gives back 0.005.

`emu` still fails, and a probe of the new fit says why: the wall is no
longer the multiply. It starts at the flags -- `arm9|n` into `n~5`,
then `Selector995~6`, `cond_hold~0`, `Mux35` and `f~1` -- and runs
through `regs~194` into the read muxes (`regs[12][8]`,
`regs[12][21]`, `rm_val[21]`) for 18.493 ns in 10 levels. Three of
those hops are a single interconnect each, 2.169, 2.681 and 2.171 ns,
so the condition is being evaluated in the cycle the read happens and
the two sides of its mux sit far apart.

The label `both bank writes captured` is the one `area_audit.py
--check-shipped` looks for, so it stays on the shipped row; the name is
history, not this change. When the shipped tree moves again, the row it
leaves behind takes a qualifier and the new tree's row takes the name.

The bench suite was run against this tree before the fit: 47 step(s),
47 passed, 0 failed.

This was the tree the core shipped from until the pointer mode.

### Seeds on the split-multiply tree (2026-11-20)

Four seeds fitted from the tree that carries the two-state long
multiply, at the shipped timing switch and placement effort, so the
rows differ in nothing but the seed:

| seed | LABs / 4,191 | ALMs | registers | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 4,021 | 34,353 | 31,652 | -3.665 | -11,552.085 | +0.255 | +0.043 | 3,660,444 | 41:30 |
| 2 (shipped) | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| 4 | 4,049 | 34,329 | 31,684 | -4.140 | -14,485.416 | +0.240 | +0.331 | 3,631,904 | 42:16 |
| 5 | 4,050 | 34,360 | 31,694 | -3.560 | -11,760.407 | +0.249 | -0.082 | 3,591,320 | 42:06 |

All four route. `emu` fails at every seed, between -3.560 and -4.375,
and the 0.815 ns between the best and the worst is the size of the
effect a single fit would otherwise credit to the change sharing its
tree; the previous sweep measured 0.740 on its own tree. No seed closes
the domain, and the shipped seed is not the best one at it: 5 is
0.815 ns ahead and 1 is 0.710.

The seed moves the video path as well, and not in the order the `emu`
ranking would predict: 5 leads on setup and is the only seed that
fails the video path (-0.082), while 2 and 4 clear it at +0.316 and
+0.331 and 1 by 0.043. Three seeds of four close a path the bank-write
tree closed at one in four, and seed 2 keeps the widest margin of the
three that do.

The shipped seed stays 2. Seed 1 would buy 0.710 ns of `emu` and still
clear the video path, but `emu` fails at both, so that gain is a number
and not a fix, and it costs 0.273 ns of the video margin -- the path
that actually limits the release. A shipped-seed change also has to go
through the release path rather than be read off a table.

Area moves by 29 LABs across the four, against 162 spare. The wall
times spread from 40:56 to 42:16 for the same work, so they are machine
load rather than the seed; the counts and the slacks are the seed's.

### MUL, MLA and the Thumb MUL, split across two states (2026-11-20)

The long forms' two states were extended to the rest of the multiply
space: MUL and MLA in the ARM encodings, and the Thumb ALU's MUL, which
still computed their product in the cycle that decoded and wrote it. The
same states carry them now -- `ml_single` selects a 32-bit result from
`ml_a * ml_b`, `ml_rd` names the one destination, and the flags come from
the low word. The bench suite ran first: 47 step(s), 47 passed.

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| 32-bit multiplies split | 4,036 | 34,171 | 31,454 | -4.656 | -17,557.912 | +0.249 | +0.079 | 3,664,300 | 49:02 |

`emu` gains 0.281 ns, and the ARM9 stops limiting the domain at all:
the probe's worst paths now start at `cart_slot|hdr[45][6]` and run into
`arm7_core|Mux3~2`, and no multiply is among the four it reports. Area
comes back as well, 182 ALMs and 221 registers of it, for 7 LABs.

The video path gives back 0.237 ns (to +0.079), TNS 5,442 and the
bitstream 13,724 bytes, and `emu` still fails. That is the seed-1 trade
and the condition latch's trade a third time: margin on the path the
release is timed on is not spent on a gain that is not a fix. It was
reverted; the split belongs with whatever next frees the video path
rather than ahead of it.

### Latching the condition (2026-11-20)

The probe on the split-multiply tree named the condition check as the
worst `emu` path: `n` into the condition function, its mux, and then the
whole decode cone it gates. Latching the answer where the instruction is
fetched -- `cond_r`, taken from the same word the instruction comes from,
and tested by the decode instead of computed in it -- removes that path
outright. It is also the change that does not pay:

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| condition latched at fetch | 4,036 | 34,425 | 31,982 | -4.323 | -13,890.762 | +0.247 | +0.276 | 3,655,488 | 52:32 |

0.052 ns of `emu` setup, for 1,775.531 of TNS, 0.040 ns of video margin,
7 LABs, 72 ALMs, 307 registers and 4,912 bytes. `emu` fails either way
and `pll_hdmi` is the path the release is timed on, so this is the seed-1
trade again: a number that is not a fix, paid for on the limit. It was
reverted.

The probe on that fit also says the flagged path was not the wall by
itself. The new worst four are all between -4.16 and -4.32 and all start
at `blk_list`: bit 0 into the encoder that produces `blk_idx` (fanout 110
and 129 on its two cells), out through the register read mux into `dp_a`,
and into a register at the core's edge -- 18.396 ns of data delay in 10
levels for the first, and -4.211, -4.184 and -4.161 for the next three
from `blk_list[4]` and `blk_list[1]`. So the domain is limited by a
cluster that one deep path used to hide, and the list walk is where the
cluster sits: a 16-bit register into a lowest-set-bit encoder that drives
a read-port index.

### Placement effort above 8.0 (2026-11-18)

`PLACEMENT_EFFORT_MULTIPLIER` was swept up from the shipped 8.0 at seed 2,
on the tree with the deferred link register only, so the rows differ in
nothing but the multiplier:

| effort | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 8.0 (shipped) | 4,152 | 38,243 | 32,551 | -8.639 | -43,118.502 | +0.254 | +0.016 | 3,707,912 | 52:01 |
| 10.0 | 4,147 | 38,243 | 32,677 | -7.557 | -42,383.255 | +0.253 | -0.208 | 3,707,004 | 1:04:18 |
| 12.0 | 4,147 | 38,243 | 32,677 | -7.557 | -42,383.255 | +0.253 | -0.208 | 3,707,004 | 55:30 |

The 12.0 row is not a rounding: the fitter says so itself -- `Warning
(170136): Design uses Placement Effort Multiplier = 12.0` -- and its
`NDS.rbf` is bit-identical to the 10.0 one, the same md5 over 3,707,004
bytes. Effort above 10.0 reaches nothing this design has, so 10.0 is the
top of the lever. It buys 1.082 ns of `emu` setup and 735.247 of TNS, and
costs 0.224 ns of the video path (+0.016 to -0.208), 5 LABs, 126 registers
and 12:17 of wall time. The video path is the one that fails first here,
so the shipped setting stays at 8.0.

The same lever measured on the tree with both captures does not pay. At
seed 2 with the switch off, effort 10.0 gives:

| effort, both captures | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 8.0 (shipped) | 4,125 | 37,668 | 33,043 | -8.907 | -44,808.642 | +0.254 | -0.064 | 3,695,232 | 1:03:38 |
| 10.0 | 4,119 | 37,668 | 32,988 | -8.206 | -49,184.182 | +0.254 | -0.980 | 3,779,332 | 54:44 |

Every timing number moves the wrong way: 0.701 ns of `emu` setup, 4,375.540
of TNS, and the video path from -0.064 to -0.980 with 6.461 of TNS of its
own. That is the opposite of what the lever did before the captures (+1.082
on setup, +735.247 on TNS), so the effort multiplier is one more knob whose
sign belongs to the tree rather than to the setting. Six LABs come back and
the flow is 8:54 shorter; the shipped setting stays at 8.0.

### Placement effort on the split-multiply tree (2026-11-20)

The lever was last read on the tree with both captures, 4,890 ALMs larger
than this one; read again at seed 2 with nothing else changed:

| effort, seed 2, TDS off | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| 8.0 (shipped) | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| 10.0 | 4,026 | 34,353 | 31,617 | -4.253 | -13,873.489 | +0.248 | +0.198 | 3,633,520 | 42:25 |

The sign has not changed with the tree: `emu` gains 0.122 ns and the video
path gives back 0.118, TNS 1,758, the hold rows 0.002 and 0.051 (to
+0.199, still passing); 3 LABs, 58 registers and 17,056 bytes come off
and the flow runs 1:29 longer. What has changed is the size of the buy:
1.082 ns on the old tree, 0.122 here. Effort is no longer a lever on the
`emu` path at all -- the probe's worst four now start at
`arm7_core|pc[1]` and sit within 0.052 ns of each other -- so the shipped
setting stays at 8.0.

### The split multiplies at seed 4 (2026-11-21)

The split was read at seed 2, where it lost 0.237 ns of the video margin.
A seed-2 loss can be the seed rather than the change, so the same tree
was fitted again at seed 4 and read against the shipped tree's own
seed-4 row, which the seed sweep already holds:

| seed 4, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, seed 4 | 4,049 | 34,329 | 31,684 | -4.140 | -14,485.416 | +0.240 | +0.331 | 3,631,904 |
| 32-bit multiplies split | 4,021 | 34,172 | 31,540 | -4.079 | -14,479.457 | +0.253 | +0.276 | 3,694,880 |

Two of the three numbers that made it a loss at seed 2 do not survive
the second seed. `emu` gains 0.061 ns here against 0.281 there, and the
video path gives back 0.055 against 0.237, so most of that video cost
was where the fitter put the logic and not what the change built. The
sign does not move: the split still spends margin on `pll_hdmi`, the
path the release is timed on, to move a domain that fails either way.
TNS is 5.959 better and hold 0.013 better, 28 LABs, 157 ALMs and 144
registers come off the fit, and the bitstream gains 62,976 bytes for the
two states. 40:13 of wall against 40:56 on the shipped tree at seed 2 is
machine load and not the setting.

The rule that retired seed 1 and the condition latch is the rule here.
The split stays out until something frees the video path; after that all
three changes want reading together at one seed.

### Moving the block-transfer index into a register (2026-11-21)

After the condition latch went out, the probe's worst four `emu` paths
were within 0.16 ns of each other and all started at `blk_list`: bit 0
and bit 4 of the list walking sixteen terms into `blk_idx`, then through
a register read-port index into `dp_a` and a register at the core's
edge. The list is written in S_EXEC and first read in S_BLK, and the
beat that clears a bit is the beat that has to produce the next index,
so the walk can end in a flop. `blk_first` does that, and the two Thumb
stack forms now name their lists so the list and the index come from one
expression:

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| block index in a register | 4,024 | 34,007 | 31,772 | -4.024 | -17,931.123 | +0.254 | +0.167 | 3,615,508 | 39:07 |

The cluster is gone from the domain. The probe's worst six on the new
fit are all inside `engine_a|renderer_2d` -- `s_bpp8` and `shw[0]` into
`wbank` -- and sit within 0.019 ns of each other, with no path naming
`blk_list`. So 0.351 ns of `emu` setup is that walk's whole share of the
domain, and what is left under it is the read-port mux in front of
`dp_a`, which the probe does not name in its first six.

It is still the same trade. The video path gives back 0.149 ns -- less
than the split's 0.237 and more than the latch's 0.040, but the same
direction -- TNS is 5,816 the wrong way, and `emu` fails either way. 5
LABs, 346 ALMs and 35,068 bytes come off the fit and 97 registers go on.
It was reverted. What it proves is worth keeping: the new `emu` limit is
the renderer's write bank, not a CPU path, so the next ARM9 change of
this kind buys less than this one did.

### Reading R15 from a flop (2026-11-21)

The worst `emu` path at placement effort 10 did not end at pc, it left
from it: `pc[1]` into `Add45` (pc+4), into the shifter amount, through
the barrel shifter's `ShiftLeft1` and `rotr`, `Mux52` and the ALU's
`Add7` into `pc[31]` -- 18.706 ns of data delay in 11 levels at -4.253.
The value an instruction reads from R15 cannot change between its fetch
and its execution, so the fetch can latch it and every R15 read
(`dp_a`, `rm_val`, `rs_amt`) starts at a flop instead:

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| R15 read from a flop | 4,016 | 33,996 | 32,110 | -3.893 | -8,423.520 | +0.249 | -0.333 | 3,558,740 | 40:26 |

This is the best `emu` result of the three changes read this week: 0.482
ns of setup and 3,691.711 of TNS, and the probe's worst six have moved
off pc -- they start at `sh_amt[4]`, `Equal81` and `insn[2]` and end in
`arm7_core|rread`. The video path goes from +0.316 to -0.333, though:
0.649 ns, and it fails. That is not a trade to weigh, it is the release's
timing path lost, so it was reverted. 13 LABs, 357 ALMs and 91,836 bytes
come off and 435 registers go on for the 32-bit latch.

### Where the three probes leave the tree (2026-11-21)

The week's three changes each removed a real path and each cost margin
on `pll_hdmi`: the split multiplies 0.237 at seed 2 and 0.055 at seed 4,
the condition latch 0.040, the block index 0.149, the R15 flop 0.649.
Only the first shrank with the seed, so most of its cost was placement;
the R15 flop's fail is the setting's and not the seed's until a second
seed says otherwise.

What the fits leave as targets, in the order the probes name them:

- `emu` is now limited inside `engine_a|renderer_2d` -- `s_bpp8` and
  `shw[0]` into `wbank`, six paths within 0.019 ns. That is the renderer
  and not a CPU path; it wants its own probe before any more core work.
- The ARM7's shift-amount mux into `rread` is the next CPU cluster, and
  it is what the R15 flop left behind.
- The shipped tree's own seed-4 fit is better than its seed-2 fit on
  both numbers at once (`emu` -4.140 against -4.375, video +0.331
  against +0.316). A shipped-seed change still has to go through the
  release path rather than be read off the ledger.
- The four retired changes -- seed 1, the condition latch, the split
  multiplies, the block index, the R15 flop -- all spend video margin.
  Once something buys video margin instead, they are worth re-reading
  together on one tree.

### A pointer mode for USB and Bluetooth devices (2026-11-21)

hps_io's `ps2_mouse` is the only pointing device a core is ever given:
one packet per toggle of bit 24, X and Y as a sign plus a magnitude, and
three buttons. This core had its two PS/2 mouse pins tied high and
ignored it. "Stylus cursor: Pointer" now moves the same absolute stylus
the d-pad and the stick move, with the left button as the pen tip, so a
USB or Bluetooth mouse, a laptop touchpad or a pen tablet in mouse mode
hovers and taps. The motion is relative because that is what the HPS
sends: there is no absolute position in the protocol and no pressure
channel at all, so the cursor starts at the centre of the screen and a
pen's pressure and tilt have nowhere to go.

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf | wall |
|---|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pad stylus only | 4,029 | 34,353 | 31,675 | -4.375 | -12,115.231 | +0.250 | +0.316 | 3,650,576 | 40:56 |
| both bank writes captured, seed 2 | 4,014 | 34,497 | 31,723 | -3.838 | -12,941.207 | +0.247 | +0.328 | 3,588,036 | 39:56 |

This is the first change this week that does not spend video margin:
0.012 ns the right way, which is placement noise rather than a result,
and 0.537 ns of `emu` setup, which is the best this domain has read.
TNS gives back 825.976 and hold 0.003, 15 LABs come off the fit while
144 ALMs and 48 registers go on, and the bitstream loses 62,540 bytes.

The gain is larger than 60 lines of pointer logic can buy, and the probe
says where it came from: the worst six paths are still `s_bpp8` into
`wbank` inside `engine_a|renderer_2d`, at -3.838 against the
block-index fit's -4.024 -- the same cluster, 0.186 ns shallower. So the
row is a placement the extra input logic moved rather than a shortened
path, and the number should not be quoted as a property of the mode.
The mode itself is benches: 47 step(s), 47 passed, with nine new checks
in `tb_input_mapper` for the packets, the toggle, the button, the edge
clamp and the two cases where the pointer must be ignored.

This was the tree the core shipped from until the RTC row.

### Seeding the clock from the HPS calendar (2026-11-21)

hps_io hands a core the host's calendar as one 65-bit packet: BCD seconds,
minutes, hours, day, month and year in the first six bytes, the weekday in
the seventh as a binary `tm_wday` where 0 is Sunday, `0x40` in the eighth,
and a toggle above it that says a new packet has arrived. This core's RTC
counted from its own reset date until now -- right for a DS, wrong on a
board whose menu already knows the date. **Firmware → RTC source** picks
between the two: `Internal` leaves the counter alone and `Host` latches the
packet's 56 bits and loads them into `nds_rtc` in one write.

The load is not on the packet's edge. `NDS.sv` holds the payload and pulses
`rtc_load` when a packet arrives while the row says Host, after a core
reset -- with the last packet it saw, so a core that starts on Host still
comes up on the calendar -- and on the switch from Internal to Host. A
packet that arrives while the row says Internal is ignored rather than
queued, and a host load wins over a seconds tick on the same cycle, so the
load cannot be counted twice. The weekday needed no conversion: the
packet's `tm_wday` is the same 0 = Sunday that the chip counts.

The benches run against this tree: 47 step(s), 47 passed, with checks in
`tb_rtc` for a host load of 2024-02-29 23:58:07, weekday 4, and the 113
seconds that carry it to 2024-03-01 00:00:00, weekday 5.

At seed 2 the row costs the release's path more margin than the tree has:
`pll_hdmi` goes from +0.328 to -0.115 and the fit fails. A probe on that
fit puts the worst paths in `ascal|o_hcpt[*]` into `ascal|o_radl2[*]` --
the HDMI scaler, which this change does not touch -- so the 0.443 ns is
where the fitter put the logic and not a path the row built. Seed 2 is then
not a seed this tree can ship on, and both trees were fitted at seed 4 to
read the row against a like-for-like baseline:

| seed 4, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, pointer mode, seed 4 | 4,035 | 34,428 | 31,782 | -4.215 | -11,371.210 | +0.194 | +0.384 | 3,674,156 |
| both bank writes captured, seed 4 | 4,043 | 34,237 | 31,503 | -4.474 | -9,255.070 | +0.243 | +0.239 | 3,671,232 |

At seed 4 the row costs 0.145 ns of the video path rather than 0.443, which
is the same placement sensitivity the probe describes, and 8 LABs. It
reports 191 fewer ALMs and 279 fewer registers than the tree without it --
the fitter's packing and retiming rather than the row's own logic -- and the
bitstream is 2,924 bytes smaller. `emu` gives back 0.259 ns, and the domain
is 2,116.140 of TNS better and 0.049 of hold better.

So the tree ships at seed 4, and `NDS.qsf` moves from `SEED 2` to `SEED 4`
for the first time since `SEED 1` became `SEED 2`. What that costs on its own
is the same pair read the other way: at seed 4 the pointer tree is 21 LABs
more, 69 ALMs fewer, 0.377 ns better on `emu` setup, 1,569.997 better on
TNS, 0.056 ns better on the video path, 0.053 ns worse on hold and 86,120
bytes larger than its own seed-2 row. Both trees were built with
`quartus_sh --flow compile`, which is the flow `build.bat` runs, so these
are release builds and not ledger readings.

The label `both bank writes captured` moved to this row and the pointer
tree's row took a qualifier, as it did when the pointer mode took it from
the block index; the touchpad row below takes it next. Nothing here has run
on a board: the bench checks cover the load, and the row itself is a menu
item waiting for a game that shows its date.

### A controller's touchpad as an absolute stylus (2026-11-21)

The DS's touch screen is an absolute device: a game asks where the pen is,
not how far it moved. Every stylus mode this core had was relative -- the
d-pad and the left stick walk a cursor, and hps_io's `ps2_mouse` is delta
packets -- so a controller with a touchpad could only nudge the pen across
the screen. MiSTer does send one absolute pointing device to a core: Light
Gun mode. Hold a finger on a DualShock 4's or a DualSense's touchpad, press
that pad's OSD button once, and Main maps a fixed window of the pad --
200..1720 across and 300..850 down, of the 1920x943 surface -- onto
-127..+127 and writes it to `joystick_l_analog_0` -- the port the left
stick uses, which this core gives to no game input. **Touchpad stylus:
Absolute** reads it as the pen's position, with the window's ends on the
screen's edges, so the outer margin of the physical pad does nothing.

Two mappings matter and both are arithmetic the bench can own. Adding 127
to the signed extremes gives 0..254, not 255 and 191, so x gains its top
bit and y is scaled by 191/254 in shifts: the pen reaches column 255 and
row 191 instead of stopping a pixel short of the corner. And the value is
signed, so a stick can also send -128, one count below Main's window, which
is clamped rather than wrapped onto the far edge. The pen is the tap button
and not the touchpad's click, because Light Gun mode drops the touchpad's
own mouse buttons and Main never tells a core whether a finger is down; the
d-pad keeps its game meaning in this mode, which takes the pen outright.
With the row Off nothing changes, and the same touchpad still drives
Pointer as a mouse, because MiSTer presents it as one whenever Light Gun
mode is off.

At seed 4 against the previous tree at the same seed -- one row of logic
between the two -- the row costs `emu` setup, TNS and ALMs, and gives back
LABs, video margin and bitstream:

| seed 4, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, seed 4 | 4,043 | 34,237 | 31,503 | -4.474 | -9,255.070 | +0.243 | +0.239 | 3,671,232 |
| both bank writes captured, no TCM | 4,021 | 34,638 | 31,783 | -4.662 | -13,964.027 | +0.250 | +0.261 | 3,611,128 |

0.188 ns of `emu` setup and 4,708.957 of TNS are the row's, and the domain
fails either way. The 401 ALMs are more than the handful of adders it adds,
and the 280 registers cannot be the row's at all because it holds no new
state: the count has moved that far between two fits of one design at this
seed before, 31,503 here against 31,782 on the fit before it, so the figure
is the fitter's packing rather than the change. What is not ambiguous is
the other side: 22 LABs come off the fit, 60,104 bytes off the bitstream,
hold gains 0.007 and the video path 0.022 ns. The release is timed on
`pll_hdmi`, the row is worth having, and it closes.

The benches run against this tree: 47 step(s), 47 passed, with nine checks
in `tb_input_mapper` for the mode -- both corners, the centre, the -128
clamp, the row winning over the stick cursor row, the tap pressing and
lifting, the d-pad still reaching KEYINPUT, and the pen holding still with
the row off. Nothing here has run on a board: whether a DualSense's
normalised touchpad lands corner to corner on a DS screen is the one thing
only hardware can answer, and the mapping is what the bench pins down.

The label `both bank writes captured` moves to this row, as it did twice
before it.

### The ARM9's tightly-coupled memory (2026-11-22)

The ARM946E-S has 32 KB of instruction TCM and 16 KB of data TCM, and the
DS's own libraries run from them: the crt0 of a libnds or blocksds build
points the ITCM's region register at 0x01000000 and runs from there before
it touches main RAM. The core had neither, so those addresses went to the
bus, nothing decoded them, and code that expected to be on chip went to the
fabric instead. `arm9_tcm` sits between `arm9_core` and `cpu_ce_bridge` on
the core's own handshake: a hit answers in one clock, a miss passes the
request through with its strobes intact, and the core does not know the
stage is there.

The area comes out of registers the core already had: CP15 c9 opcode_2 0
and 1 carry the base and the size, four kilobytes doubled by size[5:1]
minus three, c1 bit 16 and bit 18 the enables, and (addr - base) < size is
the whole test, which wraps right at 4 GB. The DS firmware programs the
ITCM area as 32 MB, so the 32 KB of storage answers at every 32 KB of it
and the mirror falls out of the index wrap rather than a wider compare.
Both TCMs are dormant at reset: the region registers are zero and a zero
size is no area, which is the state the core's post-BIOS control register
leaves them in. This core has no BIOS to fill them, and starting them
enabled would shadow the low vector page with zeros.

The memory is one byte-wide block RAM per lane, four per word. That is not
the obvious form. A single 32-bit array with byte-select writes into its
word is what the change was written as first, and Quartus 17.0's Verific
front end does not recognize it: all 12,288 words became registers, and
that fit reports 318,777 ALMs against 41,910, 761% of the device, 421,680
registers and 0 of 553 M10K blocks. Eight plain 8-bit arrays with one write
enable each ask nothing of the front end, so every lane is inferred as an
altsyncram: the fit below uses 289 M10K against 241 before it, and its
block memory is 393,216 bits larger, which is the 48 KB exactly.

At seed 4 against the tree before it:

| seed 4, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, no cache state | 4,016 | 34,663 | 31,830 | -4.205 | -14,778.535 | +0.250 | +0.136 | 3,775,172 |
| both bank writes captured, no TCM | 4,021 | 34,638 | 31,783 | -4.662 | -13,964.027 | +0.250 | +0.261 | 3,611,128 |

Five LABs and 0.457 ns of `emu` setup come off, and 25 ALMs, 47 registers,
814.508 of TNS and 0.125 ns of `pll_hdmi` go on. None of that is the TCM's
own arithmetic, two levels of register feeding a block RAM compared against
a bus decode: the ALM and register counts have moved further than this
between two fits of one design at one seed, and TNS follows the endpoints
the fitter picks. The bitstream is 164,044 bytes larger because every one
of those M10K blocks carries its initial contents. `emu` fails either way,
as it has since the ARM7 work; the release is timed on `pll_hdmi`, which
was 0.261 and is 0.136, so it stays positive. Hold does not move.

The benches run against this tree: 48 step(s), 48 passed, with sixteen
checks in `tb_tcm` -- the DTCM write and read with no fabric traffic either
way, the byte and halfword lanes, a miss keeping its strobes, the c1 and c9
gates for both TCMs, the ITCM's 32 MB mirror at 0x01000000, a 64 KB area
answering where the storage wraps, and `c_ready` as a pulse. Nothing here
has run on a board: that a game which relocates itself into the ITCM runs
from it is the thing only hardware can show, and both TCMs start empty, so
a tree that never programs them behaves as it did.

The label `both bank writes captured` moved to this row when it landed; the
section below moves it on. The touchpad's row takes a qualifier.

### The ARM9's cache state, before the caches (2026-11-22)

The cache step starts with the state software programs before it turns a
cache on, because nothing downstream can be enabled or maintained until it
is there. `arm9_core` now keeps c2's two cachability maps (opcode_2 0 for
data, 1 for instruction), c3's write-bufferability map, c5's four
permission halves, c6's eight region words and c9's lockdown registers.
The reserved bits are masked the way the part does: c2 and c3 keep eight,
the normal c5 halves sixteen, c6 keeps base [31:12], size [5:1] and
enable [0], and a lockdown word keeps its L bit and two-bit way index.

Two splits were wrong before. c9 was keyed by opcode_2 alone, so an
`MCR p15,0,Rd,c9,c0,0` -- data cache lockdown -- landed in the data TCM
region, which lives at CRm 1. The TCM bench never saw it because crt0
writes c9,c1,x. Lockdown and TCM are now four registers, and
`tb_arm9_cp15` writes both pairs and reads all four back. And c2 had been
called a translation table base, which this part does not have: it is the
per-region cachability map, eight bits wide. The ARM9 program in
`tb_arm9` had been checking a 0x1234 round trip through it, so it now
writes 0xA5A5 and expects 0xA5.

c7 decodes into a one-cycle strobe (`cp15_c7`: bit 7, CRm in 6:3 and
opcode_2 in 2:0, with Rd in `cp15_c7_arg`) instead of being dropped. The
ARM946E-S's set is nine commands: whole-cache invalidate for each cache,
single-line invalidate by address, single-line clean and
clean-and-invalidate by address or index, and prefetch. There is no
clean-all and no invalidate-by-index on this part, so those encodings
raise no strobe; the bench checks that, and all nine in order with their
Rd. An instruction-side invalidate drops the fetch buffer. The two
test-and-clean reads report the cache already clean, and a WFI (c7,c0,4,
plus the c8,2 alias GBATEK lists) stops the core until an interrupt, the
same stop HALTCNT uses.

The interesting part is the fit, because the change is 585 new flops and
65 ALMs -- 680 to 715 more device registers depending on the seed -- on a
device already at 96% LABs. At seed 4 the release path
`pll_hdmi` goes negative for the first time in this run of work, so that
fit cannot ship. At seed 2 it closes with 10 ps to spare:

| seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, cache state | 4,046 | 34,809 | 32,510 | -4.758 | -16,699.057 | +0.250 | +0.010 | 3,760,180 |
| ..., no cache state, seed 4 | 4,016 | 34,663 | 31,830 | -4.205 | -14,778.535 | +0.250 | +0.136 | 3,775,172 |
| ..., cache state, seed 4, does not ship | 4,035 | 34,728 | 32,545 | -4.880 | -14,215.390 | +0.244 | -0.257 | 3,780,436 |

Read the seed-2 row against the other seed-4 row, not the first one: seed 2
and seed 4 of this same tree differ by 11 LABs, 81 ALMs, 35 registers and
0.388 ns of `emu` setup with no RTL difference at all. That is the size of
the placement noise, and it is larger than the effect being measured. What
is clear is the register count -- 585 new flops plus retiming -- and a few
more LABs; the 0.257 ns the release lost at seed 4 is where those flops
pushed the fitter, not a path through the new state, which lives in the
`emu` domain. Seed 2 buys the margin back at +0.010, the thinnest this
tree has shipped on, so `NDS.qsf` now says SEED 2 and the next RTL change
should be fitted before anything else is built on it.

The label `both bank writes captured` moved to this row when it landed; the
section below moves it on. The benches: 50 steps, 50 passed.
`tb_arm9_cp15` contributes 43 checks --
the two c2 maps and their masking, c3, four c5 halves, eight c6 regions
with the DS's opcode_2 1 mirror, both c9 pairs, the c7 reads, the ten
strobe values including the WFI, the two encodings that must not strobe,
and the interrupt wake. `tb_arm9` and `tb_arm9_tcm` still pass. Nothing
here has run on a board.

What is left of the cache step is the caches: c1 bit 12 and bit 2, the
4 KB data and 8 KB instruction arrays, the line reload and the coherence
hook. The strobe and the state are the pieces they hang off.

### An input log instead of a savestate (2026-11-22)

M6 is the last open milestone, and the two rows still open in it, save states
and a true per-frame rewind, want the same improbable thing: the whole
machine -- both CPUs, both buses, the 2D engines, the audio channels, the
caches, the firmware's own state -- captured and put back inside one frame on
a device at 96% of its LABs. That is not a fit that gets better with effort.
It is megabytes of state behind a 16-bit DDR path whose `emu` domain already
misses timing, and a savestate that takes two frames to load is not one.

What a run actually needs from a savestate, for the things people use one
for -- practise a section again, hand a run to someone else, record a TAS --
is the frame-by-frame input, because from the same boot the rest of the
machine is a function of it. So that is what this step stores.
`rtl/input/input_replay.sv` keeps the mapper's whole output as one word per
frame:

    {5'd0, hinge, mic_lvl[11:0], touch_down, touch_y[7:0], touch_x[8:0],
     keys[11:0]}

the buttons, the touch panel's pressed flag and both coordinates, the
microphone level and the hinge, with five zero bits on top to make the word
48 wide in the source. Quartus sees the zeros and infers the array as
8192x43: 43 M10K blocks and 352,256 bits, against 289 M10K blocks in the
tree before it. 8192 frames is 2 minutes 17 seconds at the DS's 59.83 Hz,
one simple dual-port block RAM, port A writing the live word and port B
reading the next one back, both at `clk_sys` on the frame tick.

The log is session state and not saved state: power takes it, and `reset`
deliberately does not, because a log is worth nothing unless it can be
replayed from boot. Selecting Play and then resetting the core replays a run
from its first frame. Record stops at the depth instead of wrapping, so a
run that fills the log replays whole, and the frames nobody can replay are
the ones after the end rather than the ones where the log ate its own start.

The row is on the System page, `Input replay` with Off, Record and Play, on
P6O[98:97]. Those two bits were free, so `Rewind buffer` at P6O[46:45] and
everything else in the map keep their meanings. A mode change takes effect
on the next frame tick, never in the middle of a word, and Play primes its
read on the frame it is selected, so the first frame played is the first
frame recorded rather than the second. Off passes the mapper's outputs
straight through.

The cost, the two seed-2 rows compared against each other and the shipped
row at seed 1:

| seed 1, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, replay log | 4,038 | 35,143 | 32,736 | -4.004 | -11,854.877 | +0.257 | +0.241 | 3,871,272 |
| ..., input log, seed 2, does not ship | 4,018 | 35,192 | 32,793 | -4.091 | -12,661.459 | +0.249 | -0.087 | 3,886,764 |
| ..., cache state, seed 2 | 4,046 | 34,809 | 32,510 | -4.758 | -16,699.057 | +0.250 | +0.010 | 3,760,180 |

At one seed the log is 383 ALMs, 283 registers, 43 M10K blocks and 126,584
bitstream bytes, and it takes 0.097 ns off `pll_hdmi`, +0.010 to -0.087, so
seed 2 of this tree misses the release -- the second time in this work that
it has gone negative, after the cache tree at seed 4. The same tree at seed
1 closes at +0.241, and the 0.328 ns between two seeds of one unchanged
tree is larger than the effect being measured; the cache tree moved 0.267 ns
between seeds 2 and 4 for the same reason. What is not noise is the shape of
the cost: 283 flops, less than half the 680 device registers the cache state
added, but 43 block RAMs that no placement removes and 383 ALMs, which is
more than those flops alone account for because the ring's address compare
and the read-back mux do not fold into the memory. Seed 1 pays it out of
placement and 0.231 ns of margin over what had shipped, so `NDS.qsf` now
says SEED 1. `emu` setup is still negative and still not the release path;
the worst hold falls from +0.208 to +0.131, the lowest this tree has shown
and still positive.

The benches: 51 steps, 51 passed, `tb_input_replay` contributing 30 checks
-- Off as a wire, Record storing one word per frame and counting them, Play
returning them first one first and stopping at the end of the log, the log
surviving a core reset and replaying again after it, Record starting a fresh
log at index 0, and a log filled to its depth that stops recording and still
replays whole.

None of this has run on a board. A log also reproduces inputs and not a
machine: anything a game reads from outside the mapped inputs -- the RTC,
microphone noise, the wireless unit -- diverges on replay, and save states
and a true rewind remain M6 rows.
### Cache line state, and a readout for the log (2026-11-22)

Two of the rows the log left behind, in one tree: the state a cache
maintenance command acts on, and something on screen that says what the
input log is doing.

`rtl/cpu/arm9_cache_tag.sv` is that state and nothing else. Four tag arrays
per cache at the geometry CP15_CACHETYPE already declares -- 32-byte lines,
four ways, 32 sets over 4 KB of data cache and 64 sets over 8 KB of
instruction cache -- plus a valid bit per set and way and a dirty bit for
each of the data cache's 128 lines. Nothing is filled from memory, nothing
is served out of the arrays, and every access still reaches the bus, so no
timing changed; what changed is that the nine c7 commands CP15 already
decoded now do something. Before this, test-and-clean answered "clean" by
construction because there was no line state to test.

Two decisions came out of making the commands mean what they say.

Whole-cache invalidate clears a bitmap. A generation bit is smaller, but it
flips back: invalidate twice with a fill in between and the second one
revalidates the line the first threw away. A walk over the sets is exact
but lets an allocation land in a set that has been cleared or is about to
be. One cycle and a bitmap is both.

The compare is combinational and the state moves on the access's own cycle.
Software writes a line and then cleans it -- a DMA writeback does exactly
that -- so the clean has to see the store that came before it. A registered
array read put the dirty bit a cycle behind the store and the clean found
nothing to do; `tb_arm9_cp15` caught it in the core, as a test-and-clean
reading 1 where it should read 0, before a fit was spent on it.

The strip is the other half. `rtl/video/replay_status.sv` draws the log's
state along the bottom row of the picture while the row is not Off: `REC
0123`, `FULL8192`, `PLAY0123/8192`, `END 0123/8192` or `EMPTY`, in a bar
from column 8 to 23 with the text from column 9. The digits are BCD
counters inside the recorder, incremented on the same frame tick as `count`
and `pos`, so the readout cannot disagree with what is stored and there is
no divider in the video path. One pixel clock enable, gated off while the
boot menu is open, so the two overlays never share the row.

The README also stops implying things the menu cannot do. `Show FPS`,
`Frame graph`, `Bus activity LEDs` and `Rewind buffer` are rows with
nothing behind them, and it now says so where those rows are described.

The cost, the row that shipped and the fits behind it:

| seed 1, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| ..., replay log, seed 1 | 4,038 | 35,143 | 32,736 | -4.004 | -11,854.877 | +0.257 | +0.241 | 3,871,272 |
| both bank writes captured, seed 1, retired | 4,105 | 37,556 | 35,893 | -5.378 | -16,596.011 | +0.248 | +0.128 | 3,915,836 |
| ..., staging copy, seed 2, does not ship | 4,108 | 37,512 | 36,011 | -5.202 | -18,941.233 | +0.245 | -0.010 | 3,990,212 |

The cache state is not cheap, and it is not cheap where it was designed to
be. Both caches' tags come to 2,816 bits, which is nothing, but Quartus put
them in registers rather than RAM: 3,157 flops and 2,413 ALMs, which takes
the design from 84% to 90% of its ALMs. The strip is inside that figure and
the fit does not separate it out, but its counters and font cells are a
handful next to 3,157. The 44 ALMs between the two seeds say this is not a
placement accident; it is what an associative tag compare costs when it
cannot be read a cycle late. The next step, 12 KB of data arrays and the
line reload, therefore has to go to block RAM: 45% of the block memory is
spent and the 10% of ALMs left is not another set of arrays this size.

Seed 1 was measured twice. The first fit was of the staged copy; `rr_way`
then moved up the file so iverilog would accept it, and a comment changed,
and fitting the tree as committed reproduced that row figure for figure --
4,105 LABs, 37,556 ALMs, the same +0.128. The fingerprint is what noticed
the difference at all: it refused the first fit as evidence for a tree it
was not built from, which is the check doing its job on an edit that
turned out not to matter. The seed-2 row is the staged copy, one
declaration away from what ships.

Seed 2 misses the release by 10 ps -- `pll_hdmi` at -0.010 against +0.128
at seed 1 -- so `NDS.qsf` still says SEED 1 and all three rows are in the
ledger. The margin is thinner than the log alone left it, +0.241 to +0.128,
against the 0.328 ns that two seeds of one unchanged tree have moved. This
is the second tree in a row where seed 1 is the one that closes.

The benches: 53 steps, 53 passed. `tb_arm9_cache_tag` is 58 checks over
both geometries -- fill, hit, the dirty bit, every c7 form, lockdown, and
the whole-cache invalidate that a walk would get wrong. `tb_arm9_cp15`
grew to 45 with a store, a clean and two test-and-cleans run through the
core, and `tb_input_replay` is 37 with the tens carry at depth 16 as well
as at 8192. The strip has its own bench, 75 checks over its five states,
the digits and the bar's edges.

None of it has run on a board. The tags and the strip are simulation and
Quartus claims only, and the state without the data arrays is correct and
useless: a cache that allocates is still the missing half, and until it
lands the strip reports on a log that no game can see.
### The lines themselves, and the tags in MLAB (2026-11-22)

Two more of the rows after the cache state: the storage a cache needs, and
whether the tags can be moved out of the registers they landed in.

`rtl/cpu/arm9_cache_data.sv` is the storage: four ways of eight words per
set behind one byte-enabled write port and one registered read port, sized
for both geometries by the same parameters -- 1,024 words for the data
cache's 4 KB, 2,048 for the instruction cache's 8 KB. Byte lanes are four
byte-wide arrays rather than one word-wide array with a byte enable,
because a store has to write the lane it addresses without reading the word
first. The module holds no idea of what it holds: validity and dirtiness
stay in `arm9_cache_tag.sv`, and this is indexed by what that one says.

The read port is registered on purpose. An asynchronous read of a
1,024-word array is not a memory to Quartus, it is registers -- the same
finding that cost the tags 3,157 flops. A registered read is what makes
this a memory: by arithmetic, a lane of 1,024 bytes is one M10K block, so
four blocks for the data cache's 4 KB and eight for the instruction cache's
8 KB, against the 45% of the device's block memory the design already
spends. No fit holds this module yet, so that is arithmetic and not a
measurement.

What is not here is the path that uses it. Today the core reads memory
through the bus and updates the tags as a side effect; serving a load out
of these arrays needs a probe cycle, a fill on a miss and -- because the
DS's data cache is write-back -- eviction that writes a dirty line back and
a c7 clean that copies the line to memory instead of clearing a bit. A fill
with nothing serving it is eight bus reads for no return, and serving
without write-back hands back stale lines as soon as a game's working set
outgrows the cache. So the array is built and benched and not yet in the
datapath, and the next step is all of that rather than a shortcut through
it.

The tags, part two: the register bill. Both caches' tags are marked
`ramstyle = "MLAB"` -- a LUT RAM in the LAB can serve an asynchronous read,
where a block RAM cannot -- and the fit came back byte for byte identical
to the register one: 4,105 LABs, 37,556 ALMs, 35,893 registers, 3,915,836
bytes, -5.378 setup, +0.128 on `pll_hdmi`, and "Total MLAB memory bits: 0"
in the report. The attribute is inert. Quartus 17.0 will not put an array
with an asynchronous read in MLAB either, and it says so nowhere except by
doing exactly what it did before; the ledger row is `nds-mlab-s1`, and the
figures are the ones the shipped row already carries because the build is
the same build.

The way to get those 2,413 ALMs back is to register the tag read and
forward the store -- the fix the module header already names as the price
of the asynchronous compare. That costs a probe cycle, which is the cycle
the data array's registered read needs anyway, so it belongs with the
serving path rather than before it.

The bench: `tb_arm9_cache_data` is 31 checks -- a word read back where it
was written, the four ways of a set kept apart, the eight words of a line
kept apart, each byte lane written alone with the other three untouched, a
write with no lanes enabled changing nothing, the deepest address of each
geometry not wrapping onto set 0, the two geometries not sharing cells, and
the enable holding the read port still. Two of them failed on the first
run and both were the bench's own mistakes: a byte lane written with its
data in the wrong bits, and a read of a word nothing had ever written.

The suite is 56 steps, all passing.

### The cache serves a load (2026-11-22)

The arrays are wired in. A load from main RAM with c1 bit 2 set looks in
the tags in the cycle the decode produces its address, and if the line is
there the word comes back out of `rtl/cpu/arm9_cache_data.sv` with no bus
access at all; if it is not, the line is filled behind the load with eight
bus reads. The probe is in that cycle because the decision to ask the bus
or not has to be made before the bus is asked, and a registered tag read
would arrive a cycle too late. The array's read is registered, so the word
lands at the end of that cycle and is waiting in the one that used to be
the bus wait.

Stores stay write-through, and that is a choice about what can go wrong.
The ARM946E-S in a DS is write-back; a write-back cache writes a dirty
line out when it evicts it and copies it to memory on a c7 clean, which is
two more bus paths and two ways to lose data if either is wrong.
Write-through keeps memory authoritative: a store reaches memory and, if
the line is here, the array as well, so nothing is written back, nothing
is lost, and a c7 clean is a bit. The price is bus traffic on stores a
write-back cache would absorb, and it is worth paying before the fetch
path and the coherence hook exist.

Allocation follows from that. Only a load the core is going to fill may
take a line, so a valid line always has its eight words; a store to a line
the cache does not hold writes memory and allocates nothing, which is why
`tb_arm9_cp15` now loads its line before it stores into it. Block
transfers, LDRD/STRD and SWP bypass the cache -- they are not filled, so
they must not allocate -- and a block store into a line the cache does
hold does update it.

Three real defects turned up between the first compile and this row, and
none of them was in the part of the design that was being thought about:

* with every way of a set locked, a miss could not take a line but the
  fill ran anyway and wrote its eight words into the way the tags still
  called valid, corrupting a locked line. The tags now report whether a
  line can be taken at all (`alloc_ok`), and the core only fills when they
  say yes.
* the array's read address was a register set in the decode cycle, so the
  array registered the previous access's address and every hit returned
  the word before the one asked for. The bench saw it as a hit whose value
  was right for the wrong word; the address is combinational now.
* the hand-assembled program in the new bench put its register number in
  the CRn field of three CP15 encodings, so it wrote c9 instead of c1 and
  the cache never came on -- which the bus counts showed at once, because
  every load still cost a read.

And the one the fit found, which no bench could have: `NDS.qsf` switches
RAM recognition off for `arm9_core`, because Quartus 17.0's Verific front
end aborts on the core's register arrays; the comment there has
the failure and the KB number. The data array
lives inside that entity, so it was built out of registers -- 21,824 logic
elements, and the design needed 5,606 LABs against a 4,191-LAB device.
Quartus does not honour `ramstyle` against that switch, and says nothing.
Recognition is now turned back on for `arm9_cache_data` alone; measured in
a project of the core by itself, the array is 32,768 block bits and 6,340
registers for the whole core with the switch on, and 32,800 flops and no
block bits with it off.

The other thing no bench caught: moving the cache's declarations above the
machine's states, where iverilog can see them before the lines that read
them, left `tb_arm9` uncompilable for a while with `d_probe` used 239
lines before it was declared. Quartus never complained, which is exactly
why the suite has to be run on the tree and not on memory of it.

The cost, and the two seeds it took to ship:

| seed 1 and seed 2, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, seed 1, tags only | 4,105 | 37,556 | 35,893 | -5.378 | -16,596.011 | +0.248 | +0.128 | 3,915,836 |
| the arrays wired in, seed 1, does not ship | 4,107 | 37,465 | 35,904 | -4.512 | -16,603.387 | +0.201 | -0.064 | 3,998,024 |
| both bank writes captured, seed 2, the cache tree, retired | 4,130 | 37,518 | 36,019 | -4.972 | -24,042.628 | +0.244 | +0.081 | 4,005,936 |

The array costs two LABs at seed 1 and the fit comes in ninety-one ALMs
lighter, because 32,768 bits that were never in the logic budget now sit
in four M10K blocks: block memory goes from 2,545,995 to 2,579,787 bits.
What it costs is on the release path, and at seed 1 it costs too much:
`pll_hdmi` was +0.128 on the tags-only tree and is -0.064 here, which by
this project's rule does not ship. The seed-2 fit of the same tree, same
settings, is +0.081 with TNS 0.000, so `NDS.qsf` said SEED 2 from that
change and the seed-2 row was the shipped one -- until the instruction
cache's array went into the fetch path (next section), which moved both.
The tags-only row it replaces was a seed-1
build, which is why the table above names both seeds: that row is evidence
about the tree before this change, not about the configuration that now
ships.

Seed 2 is 25 LABs over that tree's seed-1 fit -- 4,130 against 4,105, 61
spare of 4,191 instead of 84 -- and 53 more ALMs. Against the tags-only
row it is 38 fewer ALMs and 126 more registers. The `emu` figure moved the
other way at both seeds, from -5.378 to -4.972 at seed 2, and its TNS is
the worse one, -24,042.628 against -16,596.011, so what bought the video
path is where one path landed and not a shallower machine.

+0.081 ns is thin, and this file has measured thin before: two seeds of
one unchanged tree have moved `pll_hdmi` by 0.328 ns. The rule is a
measured non-negative slack and +0.081 is one, but another tree's placement
can put the video path back under zero without touching the cache at all.

The bench measures the bus, not the registers, because a hit is a claim
about the bus: `tb_arm9_cache_path` counts the reads of one line's 32 bytes
and stops the program at ten points to record the count. A miss and its
fill are nine reads; four different loads of the line are nine; a store
and a reload are nine, because the store updated the array; a byte and a
halfword out of the cached word are nine; a second line in the same set
fills into the next way and leaves the first at nine; an invalidate makes
the next load pay nine again; and with the cache off one more read takes
it to nineteen. Twenty-two checks, with the values beside them.

What is still not there: the instruction cache's arrays (its tags are
recorded, but nothing is served and allocation is off, since a valid line
with no data in it is worse than no line); coherence, so a DMA write into
main RAM leaves a cached line stale until software invalidates it, which
the hardware requires of software too; and a fill is nine separate bus
reads with no window protection, so another master writing the line while
it is being filled leaves a mixed line behind. That last one belongs with
the coherence hook rather than with a wider state machine.


### The instruction cache serves a fetch (2026-11-24)

The instruction cache's arrays are wired into the fetch path, and neither
cache's fill goes back to the bus for the word that demanded it any more.

A fetch is served the way a load was, one address earlier. The probe is
combinational off the pc in the fetch state, the array's registered read
lands at the end of that cycle, and a new state takes the word: two cycles
from the address to the instruction, against a bus wait that was already
longer than that. The address is presented before the fetch decision is
taken because the decision is "ask the bus or not", and a registered tag
read would answer a cycle too late to stop the bus.

The line is taken in the probe cycle, with the access that missed on it,
and the fill follows from the same decision. That is only safe because
interrupts are sampled in the fetch state, so nothing can run between
taking a line and filling it; the probe is gated on that state's own
decision as well, so a fetch an interrupt, a halt or the fetch buffer
answers instead never takes a line, and a valid line is always a filled
one. Filling behind the fetch is what the miss's own bus read allows: the
register is written from that read, so the fill may take as long as it
likes.

Two defects, and neither was in the part of the design being thought about:

* a c7 invalidate lands on the tags at the end of the cycle it decodes, and
  the fetch after it probed in that same cycle -- the compare saw the line
  still valid and served the instruction from the line the command was
  dropping. The fetch now waits the one cycle the tags take. It is
  invisible anywhere else, and `tb_arm9_icache` is what shows it: sixteen
  reads of the line after the invalidate, where a command that never
  reached the tags shows eight.
* the bench's own end condition was the last instruction's address, which
  the fetch reaches before that instruction has executed -- its line was
  still filling, so the check read an uninitialised memory word and called
  the loop's result wrong. It waits for the last store now, not the pc.

The bench: `tb_arm9_icache` is 7 checks, and the bus counts are the whole
argument. Three fetches before c1 bit 12 takes effect, then one line fill,
then a loop of eight iterations that reads nothing at all: eleven reads of
the line's 32 bytes, which is three fetches and the eight of the fill
below. A second line is served after one fill. An invalidate makes the
very next fetch pay for the line it had just been served from. And one
line serves ARM and Thumb both: the program switches with bx and the Thumb
loop's result comes back out of the array, which takes a halfword of the
word the fill put there and would not run otherwise. `tb_arm9` is still
161 checks and the same 563 bus reads, because c1 bit 12 is off there and
every fetch takes the bus.

The fill cut is the other half of the change. The word a miss waited for
is the line's own and it arrives on the bus, so the array's write port
takes it from that read, and the fill walks the other seven, skipping the
word it already holds. A miss is eight reads rather than nine, both
caches, and the data cache's bench says so: nine at every sample through a
program of hits is eight, and the invalidate and reload that was eighteen
is sixteen. The fill's word order is a function of the word the miss
brought in, so the seven still go in in order and neither cache has a bus
read to hide.

The cost, and the two seeds it took to ship this one:

| the instruction cache served, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| the instruction cache wired in, seed 2, does not ship | 4,183 | 40,521 | 41,246 | -4.823 | -26,551.557 | +0.251 | -0.010 | 4,094,536 |
| both bank writes captured, the cache tree, retired | 4,189 | 39,751 | 41,186 | -5.177 | -27,807.962 | +0.248 | +0.016 | 4,065,468 |

The cache-tree fit it replaces was 4,130 LABs, 37,518 ALMs and 36,019
registers at seed 2, so the fetch path costs 59 LABs and 2,233 ALMs -- and
5,167 registers, which is the part worth explaining. The instruction
cache's tags are four ways of 64 sets of 21 tag bits, 5,376 flops, and
they were in the tree before this change with `.alloc(1'b0)`: nothing
could ever write them, so synthesis removed them whole and the fit never
paid for them. What the register count shows is the tags existing for the
first time, not a path that got expensive. Block memory goes from
2,579,787 to 2,644,299 bits: the 8 KB array, in eight M10K blocks.

The release path is why there are two rows. At seed 2 the tree with the
array wired in is `pll_hdmi` -0.010 -- inside the 0.328 ns seed-to-seed
spread this file has measured on one unchanged tree, and negative, which
by this project's rule does not ship. The seed-4 fit of the same tree,
same settings, closes it at +0.016 with TNS 0.000, so `NDS.qsf` says
SEED 4 and the seed-4 row is the shipped one. It is 4,189 of 4,191 LABs:
two spare, where the cache tree had 61, and 39,751 of 41,910 ALMs. That
is the headline of this row more than the slack is -- the device has room
for the caches and not for much else, so the next change that adds logic
has to find the room by removing something, and a fit that does not place
is now the expected outcome rather than the exception.


### A write from another master, and what the caches are worth (2026-11-25)

The caches now hear about the writes they did not make, and the tags
stopped holding bits that nothing behind them can tell apart. It took two
versions of the hook and five fits to get there, and the second version is
the one that places.

`main_bus` is the only place that knows a write into main RAM has completed
and who made it: `is_ram && !is_read && !m9_active` is a write that the
ARM9 did not make, which is the ARM7 or one of the DMA channels. At that
beat it offers the address for one cycle. The core hands it to both caches'
tags, and the tag instance drops the set it lands in, all four ways --
valid, and dirty with them -- in a block placed after the allocation
block, so a write landing on a line being taken in the same cycle wins
rather than being undone. The fetch buffer is cleared with it: a word
fetched from a line the same cycle forgot must not be executed.

Why the set and not the line. The first version compared the line's tag
against the four ways and dropped the way that matched, which is exact. It
costs a second asynchronous read of every tag array, because the access and
the snoop present different addresses to the same flops, and the price on
this device is about 520 ALMs: the fit puts registers down 3,344 and ALMs
up 191, and the device packs eight registers to an ALM, so the 3,344 give
back some 330 of the 191 and the rest is the added logic. On a tree already
at 95% of its ALMs that mattered more than anything else in this change.
Four seeds of the exact version (below) place it at between -0.127 and
-0.270 ns of `pll_hdmi` slack, and a negative `pll_hdmi` slack is what this
project does not ship. Dropping the set needs a decoder on the write side
and no read at all. What it costs is the three ways of that set that did
not hold the line: they refill on their next access, which is a bus read,
where a way kept that should have gone is a stale word.

Two details are worth their words:

* the snoop is not gated on the cache's `enable`. The valid bits outlive
  the enable bit, and the case a gate gets wrong is off, then on, then a
  write from another master: the set must not be there when the cache is
* the BIOS call's memory writes are this core's own but do not come the
  store way (`S_SWI` writes memory from the HLE's result), so the core
  snoops those too: `sn_wr = snoop_wr || (S_SWI && bus_ready && bus_wr)`.

`tb_arm9_coherence` drives the port the way `main_bus` does. A word written
into main RAM behind the data cache's back is the word the next load
returns, and the line pays a fill again -- 16 bus reads where a hit is 8; a
code line snooped makes the next fetch of its subroutine pay for it, 16
reads instead of 8; a snoop of an address nothing holds still drops its set,
so the line beside it in that set pays for a fill it did not need and is
read twice; and the data line, in another set, stays at its 16. With the
port tied off the bench fails five checks and returns the stale word, which
is what makes it a test rather than a demonstration.

The tags were 22 and 21 bits wide, the address above the line index, and
that is more than the memory behind them can distinguish. Main RAM is 4 MB
at 0x02000000 and `main_bus` folds the whole 16 MB 0x02 page onto
`{3'd0, 1'b1, a[21:1]}`, so the four 4 MB blocks of that page mirror each
other and the ten address bits above a[21] carry nothing: a line needs
a[21:10] for the data cache and a[21:11] for the instruction cache, 12 and
11 bits. The four mirrors are one line now instead of four, which is the
same fact from the other side.

That is 1,536 and 2,816 tag flops where there were 2,816 and 5,376, and the
fit agrees with the arithmetic: registers go from 41,186 to 37,396 in the
shipping fit, 3,790 against the 3,840 the widths ask for. Block memory is
2,644,299 bits, unchanged. LABs come down rather than up, which is the
headroom this change had to find: 4,152 where the cache tree placed 4,189
-- thirty-nine spare, where the shipped tree had two -- and ALMs from
39,751 to 38,342, the first change to this core in a while that leaves the
device roomier than it found it.

`tb_arm9_cycles` answers the other question -- what any of this is worth.
Against a bus that answers in eight cycles, a loop of `subs; bne` costs
20.29 cycles an iteration with c1 bit 12 clear and 7.28 with it set, and a
loop of `ldr; subs; bne` costs 18.18 against 12.28. The load loop gains
less than the fetch loop because a hit is served in two cycles and the
phase pays one fill: 64 iterations, one line, seven more reads. And the
bench is the one place in this file that says out loud what the caches do
not buy: against the two-cycle bus the other benches model, a hit costs
exactly the miss it replaces, because the probe and the registered read are
two cycles themselves. Against that bus a cache is worth nothing but bus
slots, and the numbers above are what a ten-plus cycle arbiter read buys
back.

One defect came out of the suite and not out of the fit. The bench runner
puts the tree's own iverilog 14 on PATH, and 14 refuses a continuous
assignment that names a localparam declared later in the module: `sn_wr`
sat above the state encoding, which version 11 accepted and 14 would not.
The two coherence wires sit below `reg [3:0] state` now, in the tree this
section's last row measures.

The cost, and the seeds it took:

| the caches snoop, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| line-precise hook, seed 4, does not ship | 4,185 | 39,942 | 37,842 | -5.883 | -22,239.006 | +0.252 | -0.151 | 4,049,480 |
| line-precise hook, seed 6, does not ship | 4,189 | 40,080 | 37,842 | -4.617 | -24,348.136 | +0.243 | -0.127 | 4,046,832 |
| line-precise hook, seed 1, does not ship | 4,175 | 39,933 | 37,809 | -4.819 | -19,642.609 | +0.253 | -0.270 | 4,054,580 |
| line-precise hook, seed 5, does not ship | 4,189 | 40,006 | 38,273 | -4.825 | -18,008.745 | +0.245 | -0.204 | 4,039,052 |
| both bank writes captured, set-granular | 4,152 | 38,342 | 37,396 | -4.824 | -17,086.828 | +0.247 | +0.027 | 4,008,232 |

The last row was the release path, and the cheaper hook is what made it
one -- until the maintenance read two sections below. The same tree at
seed 4 with the exact hook was -0.151 ns; the set-granular one is +0.027
with TNS 0.000, at 1,600 ALMs less than the
exact version and 1,409 fewer than the cache tree this replaces -- so the
seed that could not close the HDMI path with the compare closes it with
room, and `NDS.qsf` stays at SEED 4.

The fill window turns out to be covered by the same block. A line's valid
bit is set when the line is taken, in the probe cycle, and the snoop block
is the last one in the tag, so a write that lands while a fill is still
running clears that bit and the fill finishes into a line nothing will
read: the array may hold a mixture of the two words, and no access can
ever see it. That was the open question at the end of the previous section
and it closes here. What is left on the bus side is a burst fill, one
transaction for a whole line instead of seven, which is a question of bus
slots rather than of correctness.
### What the wider drop costs (2026-11-25)

The hook drops a set and not a line, and that has a price. It is measured
now rather than argued: `tb_arm9_snoop_cost` fills all four ways of one set
with four different lines, snoops one of them, and reads all four again.

Four lines of one set resident, one of them snooped:

* every way refills -- 16 reads a line, 64 for the set, where the line that
  was written needs 8 and the three that were not need nothing
* so one snooped write costs 24 words of refill, the three ways that were
  dropped for belonging to the same set as the word that changed
* at the 8 cycles a word this bench's bus answers in, that is about 190
  cycles of work thrown away per snooped write into a full set

A snoop into a set holding nothing, which is what a DMA writing a buffer in
address order does -- consecutive lines are consecutive sets -- costs no
reads at all, and the bench's total says so: 64 reads for the whole program,
which is the four fills and the four refills and nothing else.

Both ends matter. The cost is bounded by how full the set is, and the case
that hurts is a working set with several resident lines per set, which is
what a four-way cache exists to keep. The number to beat is therefore 24
words per snooped write into a full set, or 0 in the sequential case: a
line-precise drop would pay 8 and 0. That is the whole argument for a
deferred precise snoop -- the tag module already invalidates a line by
address on its maintenance port (`M_INVLINE`, `m_a_set`/`m_a_tag`, a
registered read of the four ways), so a snoop presented there would be
exact and would cost the snoop a cycle of latency rather than an ALM.

Nothing in this section changes the design: it is a bench and a number.

### The maintenance-port snoop, built (2026-11-25)

The section above left the exact drop as a design. It is built now, and it
is still not what ships, but for a different reason than expected.

The tag module's own snoop port is gone: no `snoop`/`snoop_addr`, no
set-granular block, no per-way comparator anywhere. `arm9_core` builds the
line (`{sn_addr[31:5], 5'd0}`) and presents it on the maintenance port of
both caches, `mnt_cmd = M_INVLINE`, which already reads the four ways and
compares `m_a_set`/`m_a_tag` for the c7 commands. The snoop rides the cycle
the write completed in, so the write-to-drop window is the one cycle the
set-granular hook had; a c7 command holding the port in that same cycle
pushes the snoop back through `sn_pend`, and the tag ignores an access in a
maintenance cycle, so a fill that would have taken a line then does not and
the next access refills. The read/write race documented two sections up is
unchanged: one cycle, not closed with a stall.

`tb_arm9_snoop_cost` changed sides. Four lines of one set resident and one
of them snooped now cost 40 bus reads -- four fills, and the snooped line
refilling -- where the set-granular hook paid 64. The three ways beside it
keep their words, and the empty-set snoop is still free. `tb_arm9_coherence`
keeps its seven checks with the third back to its precise expectation: the
line that was not written keeps its 8 reads, in the same set or not.

What the port reuse costs, against the same seed-4 flow:

| the maintenance-port snoop, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| seed 4, does not ship | 4,190 | 39,414 | 37,722 | -5.245 | -21,911.082 | +0.250 | -0.219 | 4,033,308 |
| seed 1, does not ship | 4,182 | 39,363 | 37,646 | -5.164 | -23,229.501 | +0.251 | -0.199 | 4,062,868 |
| seed 6, does not ship | 4,187 | 39,388 | 37,685 | -5.655 | -28,105.487 | +0.249 | -0.161 | 4,040,732 |

The estimate above was wrong. Reusing the maintenance port was supposed to
be free; it is 1,072 ALMs more than the set-granular tree at seed 4, and
the three seeds land -0.219, -0.199, -0.161 on `pll_hdmi` -- the same class
of failure as the per-way comparator, for a different reason: with a c7
argument the address comes from a register and c7 is rare, and with a live
snoop address the same read is a second, dynamic port on four tag arrays,
which Quartus maps and the seed cannot time at 4,190 LABs (one spare
out of 4,191).

So the release path does not move: the shipped row stays `both bank writes
captured`, 4,152 LABs and `pll_hdmi` +0.027, and `NDS.qsf` stays at SEED 4
with the set-granular hook. The maintenance-port version is the one to
revisit after something else gives up ALMs, and its shape is recorded
above; the measurement stands either way -- 40 reads against 64.

### Where the ALMs are, and what the exact drop would cost to fit (2026-11-25)

The fitter's own per-entity table from the seed-4 fit that does not ship
(`NDS.fit.rpt`, "Fitter Resource Utilization by Entity"), which is the map
the next attempt has to work from:

| entity | ALMs | what it is |
|---|---|---|
| `emu` | 33,927 | the core under `sys_top` |
| `arm9_core` | 13,944 | ARM9, its caches, TCM, cp15 |
| `renderer_2d` | 6,488 | the 2D engine |
| `arm7_core` | 6,196 | ARM7, the other CPU |
| `i_cache_tag` | 2,672 | 64 sets x 4 ways x 11-bit tags |
| `main_bus` | 2,527 | arbitration, the RAM ports |
| `ascal` | 1,968 | framework scaler |
| `sys_io` | 1,856 | the IO window |
| `d_cache_tag` | 1,586 | 32 sets x 4 ways x 12-bit tags |
| `cart_slot` | 1,195 | |
| `audio_out` | 908 | |
| `hps_io` | 791 | framework |
| `math_unit` | 767 | |
| `dma_engine` | 700 | |
| `osd` | 526 | framework |
| `pll_hdmi_adj` | 471 | |
| whole design | 39,414 | 94%, 4,190 of 4,191 LABs |

The table says two things. The two tag modules are 4,258 ALMs between them,
a tenth of the device, and almost all of it is flops: that is the same-cycle
compare the header argues for, and the arrays cannot go to block RAM without
putting a cycle between a store and the clean that follows it. And the
instruction cache's tags are 1,086 ALMs more than the data cache's for no
reason but geometry, 64 x 4 x 11 bits against 32 x 4 x 12 -- so the tag pair
is not waste that a cleanup can recover.

What the exact drop wants is the 1,072 ALMs between 38,342 and 39,414, or
the 38 LABs between 4,152 and 4,190 -- a device with one LAB spare.
Nothing in the table gives that up for free. In the order this section
would try them:

* the by-address maintenance read (`b0..b3`, `m0..m3`) is a second
  32:1 or 64:1 mux per way, on top of the access's own read. Serving a
  maintenance command one way per cycle over four cycles removes those
  muxes and the four compares, and costs c7 latency, 1 cycle to 4. That is
  the one candidate with a measured shape and no new state.
* the tag's `last_hit`/`last_way`/`last_valid`/`hits`/`misses` are
  diagnostics; they are read by the status path today, and are ~100 flops
  across both tags -- worth taking only if the status path stops needing
  them.
* `arm7_core` and `renderer_2d` are the largest pools outside the ARM9, and
  the report gives no hot spot inside either yet: finding one is work, not
  a knob.
* `ascal`, `hps_io` and `osd` are framework and not this core's to trim.

The RTL for the exact drop is kept as a patch rather than in the tree:
`docs/precise-snoop.patch` applies to the shipped tree with `git apply` and
touches five files (both tags, the core, and the two benches). It is the
tree the three rows above measure -- 40 bus reads against 64, and three
seeds short of the release path.

### One read per way, and the exact drop places (2026-11-25)

The gap was 1,072 ALMs, and the by-address maintenance read was most of
it: `b0..b3` was a second, TAGW-wide read of every tag array, and it had
to be live in every cycle because a snoop can arrive in any of them. It
does not have to be. A maintenance command and an access never come in the
same cycle -- the core guarantees it, and the command wins if they ever do
-- so the array is indexed by whichever address is live:

    wire            mnt_on = mnt && (mnt_cmd != M_NONE);
    wire [SETB-1:0] rd_set = mnt_on ? m_a_set : set_of;

That is one SETB-wide mux in front of each array instead of a second
TAGW-wide read of it. The valid bits read once too, serving the probe and
the command from the same bit, and `b0..b3` are now `a0..a3`.

The ALM count went *up*, 39,414 to 40,283, and the tree places anyway:
4,191 of 4,191 LABs, every LAB and no spare, `pll_hdmi` +0.038 with TNS
0.000, where the same logic with the second read was -0.219 at this seed.
So the change is a shorter path rather than a smaller one -- the second
read's fan-in leaves the compare that drives the write enables, and the
fitter no longer has to buy that path back somewhere else. Measured, not
argued: this is the first tree in the whole exercise that ships the exact
drop, and it needs no seed hunt to do it.

| the maintenance read shared, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, shared read | 4,191 | 40,283 | 38,144 | -5.300 | -37,641.902 | +0.244 | +0.038 | 4,037,796 |

`NDS.qsf` does not move: SEED 4, TDS off, effort 8.0. `tb_arm9_snoop_cost`
keeps its precise numbers (16/8/8/8, 40 reads in all) and `tb_arm9_coherence`
its seven checks with the same-set line keeping its reads; the full suite
passes on this tree. `docs/precise-snoop.patch` still applies to the row
above it, not to this one.

### A tidied header, and the same tree (2026-11-25)

`rtl/cpu/arm9_cache_tag.sv`'s header still described the version that read
an array twice: it said the snoop went through `b0..b3`, "which the c7
commands pay for", and it priced the tag pair at 3,157 flops and 2,413
ALMs from a 90% tree. Both are now wrong in the shipped design, so the
header says what the module does -- one read per way, `rd_set` picking the
command's set or the access's -- and prices the pair at 4,258 ALMs from
the per-entity table.

The fit is the proof that this was comments and nothing else: every
column below is identical to the row above it, which is what a comment
change should produce when the seed is unchanged.

| the tidied header, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, tidied header | 4,191 | 40,283 | 38,144 | -5.300 | -37,641.902 | +0.244 | +0.038 | 4,037,796 |

### The line buffer in block RAM: -4,689 ALMs, -120 LABs, -0.206 ns of
### HDMI (2026-11-26)

`renderer_2d`'s `wbank` -- the line being composited -- was 5,376 of the
module's 7,800 registers, plus a 64:1 read mux on the composite path. It
is the largest single block of flops in the design outside the CPU
caches, and its neighbour `lbuf`, same width and twice the depth, costs
nothing because it is block RAM.

It cannot be an array swap. The composite read-modify-writes one pixel in
the same clock it reads it, and a registered RAM read cannot do that, so
the quad under the pen sits in a register and the RAM copy is touched
only on the way in and out:

  * the 3D merge walks `d3_col` monotonically over quad-aligned chunks,
    so the read port fetches the next quad while the pen is still inside
    this one -- no stall, and the burst keeps its one-beat-per-clock
    contract, which matters because that stream has no back-pressure;
  * the BG and sprite walks wrap, scroll backwards and revisit quads, so
    they take an explicit two-clock load whenever the pen leaves a quad.

The renderer benches pass: `tb_renderer_2d` at 1,199 clocks a line
against the 1,280-clock period (1,039 before, the difference all in BG at
585 versus 425; the 3D merge is unchanged at 284), `tb_3d_path` end to
end, and the suite 59 of 59.

The fit is where the idea stops.

| the line buffer in RAM, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| both bank writes captured, line buffer in RAM | 4,071 | 35,594 | 33,162 | -5.088 | -15,857.132 | +0.249 | -0.168 | 3,919,656 |

ALMs fall by 4,689, registers by 4,982 and setup TNS by more than half.
LABs -- the resource this device actually runs out of -- fall by 120, and
`pll_hdmi` goes from +0.038 to -0.168. The loss is placement, not
structure: synthesis reports `altsyncram:wbank_rtl_0` with block memory
bits up 5,120, and the video domain's own path did not change -- `lbuf`'s
read is already registered behind `disp_q`, and the composite only feeds
its write port. But the release rule is slack >= 0, and 38 ps is not
enough margin to absorb a 120-LAB reshuffle without hunting a seed.

So this tree did not ship. Its RTL was kept as `docs/wbank-bram.patch`,
which applied to the row above, and the fit above is what it did, until
the patch was retired on 2026-12-05 (*The working bank's patch is
retired*). The
useful result is negative and worth having: 5,376 flops of renderer
register cost 120 LABs, so the renderer is not where the headroom for
granted-line mode was assumed to be, and the next attempt at it should
start from the video path's slack rather than from area.

### What binds the 144.93 MHz domain (2026-11-26)

The shipped tree has 38 ps on `pll_hdmi`, and the fits in this file land
anywhere from -0.625 to +0.384, so the question worth asking was not
which path to shorten but which path the slack actually sits on. A
TimeQuest report filtered to that clock answers it for the shipped tree,
and the top of the list is a tie:

| path | slack | what it is |
|---|---|---|
| `sm_d1` -> `vga_scaler_out` | +0.038 | our own shadowmask bypass, RAM to RAM |
| `ascal` `o_hpixs[3]` -> `o_hpix2[3]` | +0.106 | ascal's own worst path |
| `ascal` `o_acpt4[0]` -> `o_shift[51]` | +0.183 | the 144-bit rotate under it |

The first one is this core's. `MISTER_DISABLE_SHADOWMASK`'s bypass is a
five-deep, 24-bit `always` chain, and Quartus recognised it as an
`altshift_taps`: 144 block-memory bits, a RAM-to-RAM hop of 5.9 ns with
-0.59 ns of skew, and it is the worst path in the domain. 120 flops that
look free are not free at all; they are a memory read and a memory write.

The first attempt was aimed at the other end. `ascal` takes a `MASK`
generic that decides, at elaboration, which interpolators are built. The
core can only ever select two of them: `sys_top` ties
`.mode({~lowlat, filter, 2'b00})` into a five-bit port, so `o_hmode` and
`o_vmode` are "000" (nearest, which reads the polyphase output) or "100"
(polyphase), and bilinear, sharp bilinear and bicubic are unreachable
through any OSD setting. Masking those three (`8'h11`) mapped to counts
*identical* to HEAD's in every column -- 37,931 ALMs needed, 34,814
registers, 2,644,299 block-memory bits, 66 DSPs, byte-for-byte the same
map summary apart from its timestamp. Quartus had already folded them.
So there was nothing to win, the mask is not in the tree, and the
experiment cost one synthesis and no fit.

The fix went on the path that was ours: keep the bypass in logic.

    (* ramstyle = "logic",
       altera_attribute = "-name AUTO_SHIFT_REGISTER_RECOGNITION OFF" *)
    reg [23:0] sm_d1, sm_d2, sm_d3, sm_d4, sm_d5;

That removes the hop -- neither tree below puts `sm_d1` in its top twenty
-- and it makes the design smaller, in LABs, which is the resource the
device has none of:

| the bypass in logic, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| shadowmask bypass in logic | 4,135 | 38,800 | 37,587 | -5.408 | -40,631.079 | +0.249 | -0.135 | 3,982,824 |
| that, plus the line buffer in RAM | 4,058 | 36,637 | 33,990 | -4.413 | -24,620.231 | +0.247 | -0.389 | 3,993,644 |

`pll_hdmi` goes the wrong way in both, and the second row is the best CPU
tree in this whole exercise -- 4.413 ns of setup, TNS a third of the
shipped tree's, 133 of 4,191 LABs free -- carrying the worst video margin
of any tree measured. What binds in both is ascal's counter:
`o_hcpt[1] -> o_vcpt_pre[8]` at -0.135 with -0.494 ns of skew, and
`o_hcpt[1] -> o_vcpt_pre[5]` at -0.389 with -0.478. That is
`o_hcpt+1 < o_htotal`, a twelve-bit incrementer and compare whose result
enables the vertical counter pipeline. The path is six cells -- `Add177`,
then `LessThan38` three times, one of them a physical-synthesis rewrite --
and 3.9 ns of interconnect, 1.0 of which is the 48-fanout enable crossing
eight LAB columns to `o_vcpt_pre[5]|ena`. The shipped fit reports the same
logical path with -0.133 ns of skew, so it is the reach of that enable and
the clock arrivals at its two ends that the slack measures, not the
arithmetic.

So the answer to "attack the HDMI slack" is that this domain does not bind
on a path the core can edit. It binds on ascal's counter enable and on how
far the fitter spreads the flops that enable drives -- which is why the
tree with every LAB used came out best, and two smaller trees came out
worse. A
0.5 ns skew is the whole budget here. Neither change is in the tree: the
bypass fix is measured above and the `MASK` is a no-op. Any future change
to the video domain should be judged by a fit, not by an argument about
which path it shortens.

### Seeds, the adaptive filter, and the counter lock (2026-11-27)

The fit above leaves `pll_hdmi` 0.43 ns short of the shipped tree, and the
cheapest lever in the ledger is the seed: the same logic closes at -0.082
in `nds-ml-s5` and at +0.331 in `nds-ml-s4`, 0.413 ns apart, and
`nds-tds-s2` sits at -0.259 against +0.150 for `nds-tds-s3`. Refitting one
seed moves it too, but only 0.05 (`nds-tds-s2` -0.259 against
`nds-tds-s2b` -0.207). So the seed is where a placement lottery would be
won.

The bypass-in-logic plus line-buffer tree was fitted at two more seeds:

| same tree, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| `nds-sw1` | 4,060 | 36,672 | 33,925 | -5.749 | -29,402.507 | +0.255 | -0.467 | 3,947,584 |
| `nds-sw2` | 4,032 | 36,599 | 34,004 | -4.919 | -26,867.241 | +0.246 | -0.322 | 3,965,656 |
| `nds-smwb`, seed 4 | 4,058 | 36,637 | 33,990 | -4.413 | -24,620.231 | +0.247 | -0.389 | 3,993,644 |

All three land within 0.145 ns of each other, a third of the 0.413 ns the
same exercise finds elsewhere. That is the answer to the seed question: on
this tree the margin is not a placement lottery, because the worst path is
ascal's counter enable whichever way the fitter lands the flops. Seeds 5
and 6 were not run -- at 50 minutes each they were buying a different
sample of the same 0.15 ns.

That answer holds for `nds-smwb` and not for the shipped tree: three seeds of
`dca8d3291a78` span 0.564 ns and two of them fail the slack rule, so the seed
is a release variable after all. See *What actually fails in the video
domain*.

The adaptive filter has a supported off switch: the framework's
`MISTER_DISABLE_ADAPTIVE`, which sets `video_freak`'s `.ADAPTIVE` generic
false and clears the low bit of the menu's 0x2B read. On the shipped tree:

| shipped tree | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| as shipped | 4,191 | 40,283 | 38,144 | -5.300 | -37,641.902 | +0.244 | +0.038 | 4,037,796 |
| `nds-adap`, adaptive off | 4,114 | 38,186 | 37,462 | -5.428 | -35,362.618 | +0.250 | -0.150 | 4,069,116 |

2,097 ALMs leave the design and only 77 LABs, because that pipeline was
packed into LABs the rest of the core already needed. Video margin gets
0.188 ns worse, the CPU tree 0.128 ns worse, and the core loses its
adaptive filters. Not shipped, and not a direction: it costs behaviour and
buys no margin.

Locking the counters, the one idea that would attack the enable's reach
directly, is not available in this toolchain. Quartus 17.0 Lite accepts a
LogicLock region and then removes it -- `Critical Warning (140003):
Current license file does not support LogicLock regions. The Quartus
Prime software removes all the LogicLock regions in your design
automatically` -- and the per-register form fares no better. On a
four-flop probe project:

    set_location_assignment LABCELL_X10_Y10_N0 -to "r[4]"

gives `Error (171011): Can't assign node "r[4]" to location
LABCELL_X10_Y10_N0 -- node is type Register cell`, with `Warning
(292013): Feature LogicLock is only available with a valid subscription
license` above it. Pins place in Lite; registers and regions do not. The
0.48 ns of skew on `o_vcpt_pre[5]` is therefore out of reach here: the
fit that was started for it was stopped once the region had been removed,
since what it was fitting was already the seed 4 row above. Closing this
domain has to come from the logic or from a licensed fitter, not from a
constraint.
### The shipped tree's own seeds, and the enable's worth (2026-11-27)

The margin that matters belongs to the tree that closes, so the seed
sweep was repeated on the shipped tree instead of on the bypass tree.
Seed 1 produced no bitstream: `quartus_map` ended with `Error (293007)`,
out of memory, after `Error (125085)` complained that the QSF had been
changed outside Quartus. Seed 2 fitted:

| shipped tree, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| as shipped, seed 4 | 4,191 | 40,283 | 38,144 | -5.300 | -37,641.902 | +0.244 | +0.038 | 4,037,796 |
| `nds-sh2`, seed 2 | 4,191 | 40,325 | 38,185 | -4.969 | -34,313.716 | +0.251 | -0.526 | 4,079,660 |

That is 0.56 ns worse than the seeded baseline, and the path dump says
the violation changed identity rather than getting longer. At seed 4 the
worst path is ascal's counter enable, `o_hcpt -> o_vcpt_pre`, with
-0.133 ns of skew. At seed 2 it is `o_poly_phase1.t1[0] ->
o_h_poly_phase.t1[0]`: one logic level, 0.337 ns of cell delay and
6.269 ns of interconnect, a single net from `FF_X19_Y45_N40` to
`FF_X29_Y67_N19`, ten columns and twenty-two rows apart, against -0.452
ns of skew. No logic changed between the two fits; the fitter put two
flops that talk to each other at opposite corners of the device.

So the seed lottery here is not a different critical logic but the length
of one direct hop. The shipped seed is the best of the three samples
taken -- seed 4 +0.038, seed 2 -0.526, adaptive off -0.150 -- and there
is nothing left to win in it.

Locking the counter enable is ruled out by the toolchain, so the
remaining question is what shortening it would buy. The experiment
removes the last-pixel term from `ascal`'s vertical-counter enable, so
`o_hcpt` feeds only the twelve counter flops and the 48-fanout enable
disappears from the design. This tree is not functional and is not
offered for shipping; it is a bound. Same seed, same settings:

| shipped tree, TDS off, effort 8.0 | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| as shipped, seed 4 | 4,191 | 40,283 | 38,144 | -5.300 | -37,641.902 | +0.244 | +0.038 | 4,037,796 |
| `nds-ena`, enable cut | 4,172 | 38,728 | 37,863 | -5.290 | -36,306.828 | +0.252 | -0.097 | 4,013,988 |

The counter-enable path leaves the report's top three, so the cut did what
it was meant to do to that net -- and the domain still misses. The new
binding path is a third ascal path, `o_v_poly_t.b1[15]` through
`Add235`'s carry chain to `o_v_poly_pix.b[2]`, and skew decides it again:
the launch clock reaches `DSP_X32_Y79_N0` 0.813 ns later than it reaches
the receiving flop in row 75. The run is 0.135 ns worse than the uncut
tree at the same seed, which is inside the seed noise measured above, so
the measured worth of the enable's fanout is zero to within a tenth of a
nanosecond. Removing it does not find the 0.43 ns; it moves the miss to
whichever skew-bound path is next.

There is no knob to reach for either. In 17.0 Lite the synthesis and
fitting options expose `ALLOW_REGISTER_DUPLICATION` and
`ROUTER_LCELL_INSERTION_AND_LOGIC_DUPLICATION`, both already on, and
nothing else that acts on fanout: no `MAX_FANOUT`, no physical-synthesis
effort setting, no region, as the LogicLock probe showed.

Three fits, three different paths, one recurring term: -0.452, -0.133 and
-0.813 ns of skew against 6.732 ns of period, on a device whose LABs are
100% used. The video domain's last four tenths are clock arrival
differences that the core can neither name nor place. That closes the
line from the RTL side: `ascal` is framework, the fitter that could place
those flops is not in this licence, and every core-side change measured
here lands at zero or worse. Anything that spends the domain's remaining
+0.038 ns has to be judged by a fit from now on.

### The line collector: 16 grants to 3, and 0.34 ns of HDMI lost
### (2026-11-27)

A cache miss fetched its line one word per transaction: eight reads, eight
arbiter requests, and eight times the ARM9 waited for a grant. The burst
itself was already in `mem_arbiter` -- `sdram_bst`/`sdram_len`, built for
the 2D engines' VRAM reads -- so the missing halves were a requester on the
master A side and somewhere to put the beats. Both went into `main_bus`,
which is the point of that shape: the core's fill states do not change,
`arm9_core.sv` is untouched, and every cache bench measured the handshake
it already measured.

The policy is one line wide on purpose. The second read that lands in the
same 32-byte line as the previous read becomes a 16-halfword burst: one
grant, sixteen beats, the first two answered at once and the other
fourteen caught in a 256-flop collector (eight words, a 17-bit tag, the
beat counter). Read nine of the fill is a collector hit and never reaches
the arbiter. A lone read triggers nothing, and any completed main-RAM
write from any master drops the collector.

It was measured before it was claimed, in `tb_main_bus` with a grant
counter added, because the bench's old `bus_rd && bus_ready` count says
nothing about a 16-beat transaction:

| eight word reads of one line | arbiter grants | bench clocks |
|---|---|---|
| collector defeated (`last_rd <= 1'b0`) | 16 | 128 |
| collector on | 3 | 86 |

Those clocks are the bench's SDRAM model, which answers an access in one
clock: they count slots, not time. `sdram_ctrl`'s header puts a single
access at ~9 clocks, so 86 against 128 is not a hardware ratio and is not
quoted as one. In `tb_cpu_clk`, whose program walks fresh main RAM, the
ARM9 alone goes 4,253 -> 1,964 cycles; the ARM7, which the collector does
not serve (`m9_active` only), stays at 4,781 and its 8.95 own cycles per
instruction do not move.

Two bugs on the way, both caught by a bench number that made no sense
rather than by reading: the burst request kept the previous access's
`ram_wr`, so a fill following a store went out as a write burst and wrote
the line's first halfword over itself (`tb_cpu_clk`: "ARM9 alone: 153
cycles", the program's stores never landing); and `tb_cpu_clk` tied the
burst ports low, which left `tb_main_bus` as the only bench exercising
them, and the debug dump showed `BSTREQ`/`BSTD` with `w0 = xxxxxxxx`.

The fit is where it stops:

| the collector in `main_bus` | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| burst read from master A | 4,171 | 39,045 | 38,449 | -5.332 | -31,343.690 | +0.249 | **-0.302** | 4,038,268 |

It is a *smaller* design than the tree it came from -- 1,238 fewer ALMs,
20 fewer LABs, TNS 6,298 ps better -- and it still loses 0.34 ns in a
domain it does not touch. The collector is on `clk_sys`; the binding path
is the renderer skew the section above describes. At 4,171 of 4,191 LABs
there is no room for the fitter to keep that placement while moving
anything else, and -0.302 against +0.038 is more than the 0.145 ns a seed
sweep spans. So it does not ship and the tree is restored: the collector
exists in this section and as `nds-col-s4` in `fits.csv`, not in the rbf.

What would make it shippable, in the order worth trying: a four-word
collector (128 flops), a fill as two bursts and six hits, four grants
instead of three -- except the flops are not the term, since the design
got smaller; a seed sweep, which the numbers above say cannot cover
0.34 ns; or the licensed placement this domain has needed since the wmask
line. The reading of this fit is the one the section above reached and
this one confirms: on this device, area is not what binds, and a change
that wins area can still lose the only margin there is.

### Contended: the collector's two fits and the engines' wait (2026-11-27)

The collector was built twice. The first shape held a whole 32-byte line and
turned a miss into one 16-beat burst; it fitted at **-0.302** on `pll_hdmi`.
The second holds 16 bytes -- half a line -- and bursts 8 beats at a time,
two per fill: 128 flops instead of 256 and **-0.074** on the same seed.
Neither ships, and the second is still the right shape: it costs the video
domain a quarter of what the first did, and the measurements below say it is
kinder to the engines as well.

The bench grew a second requester: a 2D engine's stand-in on the arbiter's
VRAM port, four-beat read bursts with eight idle cycles between them. The
arbiter serves VRAM before the bus window, so the fill now has to share the
controller. The same eight-word fill, three shapes, one bench:

| shape | grants | clocks, idle | clocks, contended | engine's worst wait |
|---|---|---|---|---|
| no collector | 16 | 128 | 152 | 11 |
| 16-byte collector | 4 | 91 | 102 | 12 |
| 32-byte collector | 3 | 86 | 92 | 20 |

That is the number the last round could not state. With the port free the
collector is worth 34 clocks of a 128-clock fill, and the grant count alone
says little; with an engine on the port it is worth a third of the fill
(152 -> 102), and grants stop growing with contention. The table also names
the price of the wide burst: a granted burst holds the controller for every
beat and `sdram_ctrl` has no back-pressure, so 16 beats double the engine's
worst wait (11 -> 20) where 8 beats leave it at 12.

The fits, both at the shipped seed:

| the collector in `main_bus` | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---|---|---|---|---|---|
| 16-byte, 8-beat bursts | 4,186 | 39,977 | 38,428 | -5.503 | -30,514.801 | +0.247 | **-0.074** | 4,046,464 |
| 32-byte, 16-beat bursts | 4,171 | 39,045 | 38,449 | -5.332 | -31,343.690 | +0.249 | **-0.302** | 4,038,268 |

The shipped tree is 4,191 LABs, 40,283 ALMs, 38,144 registers and +0.038.
Both collector trees are *smaller* in ALMs and both lose the one number
that decides: measured in ALMs this change is a win, measured in the video
domain it is a loss, and the loss is what the bitstream pays.

-0.074 is inside the 0.145 ns a seed sweep spans on this device, so a fit at
another seed might come back green -- which is exactly the trap the earlier
section named. A passing seed is placement, not a better design, and three
fits on one tree already showed the spread is the fitter's freedom rather
than the logic's. The tree is restored: the shipped row still speaks for
dca8d3291a78 at +0.038, and both shapes live as
`fpga/docs/line-collector.patch` with `nds-col-s4` and `nds-c4-s4` in
`fits.csv`.

What the work leaves behind is the bench, in that patch: the grant counter,
the burst device model, the engine stand-in, and the checks that a fill
completes, that its words survive the engine's traffic, and that the engine
is never left waiting longer than a burst. Whoever fits a bus change next
gets the contended number without building the harness again.

### The bench at 64 beats, with a latency, a save and a DMA (2026-11-27)

Four follow-ups from the contended round, measured in the same bench and
kept with the collector in `fpga/docs/line-collector.patch`.

**The controller has a price per transaction now.** The stand-in answered in
the cycle after the request, which is why every clock count before this was
called a floor. It takes `sd_lat`: a granted request costs that many clocks
before its commit or its first burst beat. The number is `sdram_ctrl`'s own
and not a guess: its header puts a single access at **~9 clocks** from the
request edge to done, and a burst at N beats plus the row and CL overhead,
so nine is what both shapes pay once per transaction. (The first cut of this
section used 12; the controller's figure is nine, and the numbers here are
the ones at nine.)

| shape | grants | 1-clock | 9-clock | 64-beat engine, 1-clock | 64-beat engine, 9-clock |
|---|---|---|---|---|---|
| no collector | 16 | 128 | 272 | 632 | 1,472 |
| 16-byte collector | 4 | 91 | 127 | 265 | 406 |

**The baseline build.** Every "no collector" column above is one bench
built twice, and the recipe sits in `tb_main_bus`'s header so it does not
have to be reconstructed from memory: force the lone-read trigger off
(`last_rd <= 1'b0;` in `main_bus.sv`) and compile the same testbench with
`-DNO_COLLECTOR`. That define only changes what the bench expects -- sixteen
grants, no bursts -- and skips the save-against-the-bus's-burst row, because
without the trigger there is no bus burst to contend with. The traffic is
otherwise identical, which is what makes 128/91 and 272/127 a comparison
rather than two anecdotes.

Latency cannot change the grant count, and the clock count is where the
shape pays: sixteen latencies on a fill against four, so the fill goes from
128/91 to 272/127. The ARM9's cached program in `tb_cpu_clk` says the same in
whole-program terms -- **4,253 -> 3,599 cycles on the one-clock model, 9,041
-> 4,886 at nine** -- so the collector is worth 1.85x once the controller
is paid for, where the one-clock model put it at 1.18x. The 4,253/3,599
pairing quoted before is the conservative one; the realistic model makes the
shape look better, not worse.

**The zero-gap row, tightened.** The earlier row started the fill with a
store and then ran its reads after the engine had stopped, so only the store
saw the starvation. The bench now issues a read *inside* a burst and lets
the fetch run: a read arriving in a two-burst fetch waits **133 clocks**, and
in a four-burst fetch **279**, so the wait is the rest of the fetch and it
scales with the fetch, not with the burst. With eight idle cycles the wait
is one burst -- 73 clocks with a collector, 65 without, at zero latency;
91/90 at nine -- and the engine's own wait moves 69 -> 72 at zero latency
and 82 -> 90 at nine. An 8-beat bus burst costs the engines 3 to 8 clocks,
where the four-beat engine row put the whole-line shape's 16 beats at 20.
The boundary is a property of the priority order, not of the collector: the
no-collector build measures the same 133/271. What the collector changes is
what a bus request does when it *does* get in.

**The save path.** The save port was tied off; it is driven now. A save two
cycles into a streaming 64-beat burst waits **76 clocks** with the collector
against **24** without, because a granted burst holds the port for every
beat and the save wins the next free one; with the port idle, 12 either way.
Against the bus's own 8-beat burst -- the shape the save path actually shares
a requester with -- the wait is **33 clocks**. The save's bound is therefore
the rest of a granted burst, not the arbiter's priority order: ~50 clocks of
added worst-case save latency, which belongs in the cart's budget if the
shape ever ships.

**What a DMA transfer costs.** The DMA master's port is driven too, with
`dma_engine`'s own handshake, and a 1 KB write (256 words) is **512 arbiter
grants, 8,704 clocks at nine, and 256 snoops** -- one maintenance command
per word. That is two grants a 32-bit word, the rate the *shipped* fill runs
at and four times a collected one (0.5 grant a word), so the collector's
advantage over DMA is the same 4x it has over the current bus, and the
coherence bill is one snoop per word rather than per line. The DMA's slots
are the largest single consumer this bench has measured, and unlike the fill
it has no burst path at all.

**What a burst channel is worth.** A DMA transfer pays one handshake per
32-bit word: 512 grants and 8,704 clocks for 1 KB. The arbiter already
carries a burst and answers main RAM addresses, so the same traffic on that
channel is measurable at every length the burst port takes. For 1 KB:

| beats a burst | grants | clocks |
|---|---|---|
| 8 | 64 | 1,409 |
| 16 | 32 | 961 |
| 32 | 16 | 737 |
| 64 | 8 | 625 |

Eight times fewer grants from 8 to 64 beats and 2.3x less time: what a burst
saves is the arbitration, which is charged once, and the beats inside a grant
are nearly free.

**What a write burst would be worth.** `sdram_ctrl` has no `wr_bst`, so the
write half of a DMA is 512 grants and 8,704 clocks today. The bench's device
model now stands in for the controller that would have one -- a halfword a
beat, the same cadence, and the write checked against the array -- and 1 KB
of burst writes through the arbiter is **32 grants and 961 clocks**, exactly
the read at that length. So a copy at 16 beats is 64 grants and 1,922 clocks
against 1,024 and 17,408: sixteen times fewer transactions, nine times less
time, and the 4x a burst buys over a single read turns out to be
direction-blind at the arbiter. What is *not* measured is the interface a
write burst would need: `sdram_wdata` carries one halfword at grant, so the
arbiter would grow a write-data stream and the controller a `wr_bst`. That
is the RTL this bench cannot price, and it is all that stands between 961
and 8,704.

**A save against DMA.** The DMA holds the port one grant at a time, so a
save arriving mid-transfer waits **12 clocks**, the same as an idle port,
where an engine's 64-beat burst costs it 76. The save path's worst case is
the engines' bursts, not the DMA, and that is now measured rather than
argued from the handshake.

**Capping an engine's grant.** The starvation row's remedy is a cap: the
engine asks for fewer beats per grant, so the bus window's longest exclusion
is one capped burst. The engine's stand-in is split at four lengths, with a
CPU read issued inside a 256-halfword fetch -- one 256-pixel scanline -- and
then the same caps again with the requester leaving no hole and the arbiter's
fairness bit doing the work instead:

| cap | idle cycles | fair bit | fetch clocks | CPU read waited |
|---|---|---|---|---|
| 64 | 0 | no | 299 | 307 |
| 16 | 0 | no | 467 | 475 |
| 64 | 1 | no | 328 | 90 |
| 32 | 1 | no | 388 | 58 |
| 16 | 1 | no | 508 | 42 |
| 8 | 1 | no | 748 | 34 |
| 64 | 0 | yes | 327 | 90 |
| 32 | 0 | yes | 383 | 58 |
| 16 | 0 | yes | 495 | 42 |
| 8 | 0 | yes | 719 | 34 |

The cap alone makes both sides worse, and that is the part worth keeping: a
shorter burst does drop the request for a cycle, but the arbiter only
re-arbitrates on a cycle where the request is *still* low, and a zero-gap
engine never gives it one -- so the read waits out the whole fetch (475
against 307) while the fetch pays sixteen arbitration overheads instead of
four (467 against 299). With one idle cycle between bursts the arbiter sees
the dropped request, and then the cap is exactly the bound: the read's wait
falls to 90, 58, 42 and 34 clocks at 64, 32, 16 and 8 beats, for fetches of
328, 388, 508 and 748. 32 beats is where the wait is already under 60 for
only 8% more fetch than uncapped; 16 buys another 16 clocks for another 31%
of the fetch; 8 spends a third again to save 8.

**The fairness bit does the requester's job.** `mem_arbiter` now carries one
bit -- after a VRAM grant, the bus gets the next one if it is asking -- and
the last four rows are the same caps with the engine's gap set to zero. The
waits are identical to the gap-one rows to the clock (90, 58, 42, 34), and
the fetches are slightly *shorter* (327 against 328, 383 against 388, 495
against 508, 719 against 748), because the arbiter re-arbitrates without
waiting for the engine to drop and re-raise its request. So "cap plus a
hole" needs no cooperation from the engine and no change to any requester:
one bit in the arbiter, and the cap becomes a bound the bus can rely on.

The bit's history does not need a register. The first shape kept its own
`last_vram` flop; the second asks the arbiter's existing `owner` whether the
last grant went to VRAM, the same fact it already holds for the bus
protocol, so the feature adds a comparator to the grant decision and no
state. The bench cannot tell the two apart -- 327/383/495/719 fetches and
90/58/42/34 waits either way. The fitter can:

| build | LABs | ALMs | registers | `pll_hdmi` |
|---|---|---|---|---|
| no collector (`nds-c4-s4`) | 4,186 | 39,977 | 38,428 | -0.074 |
| collector (`nds-col-s4`) | 4,171 | 39,045 | 38,449 | -0.302 |
| fairness, own flop (`nds-fair-s4`) | 4,141 | 38,684 | 38,169 | **-0.678** |
| fairness, `owner` history (`nds-fairb-s4`) | 4,190 | 41,189 | 38,542 | **-0.200** |
| fairness, latched window (`nds-fairw-s4`) | 4,183 | 40,166 | 38,670 | **-0.428** |
| shipped (`nds-hdr-s4`) | 4,191 | 40,283 | 38,144 | +0.038 |

The third and fourth rows are the same feature fitted twice, so the flop's
price is their difference: 0.478 ns for one register in the grant decision.
Reusing `owner` recovers most of it and still does not clear zero, and in
that fit the worst path is `pll_hdmi`'s own output counter (-0.200, TNS
-2.395) rather than a hop inside the arbiter -- what closes late is the whole
clock. The fair arbiter therefore stays in the patch with the burst, and the
follow-up it needs is not a cheaper bit but a shorter grant path for the bit
to sit on.

**Shortening the decision instead of the state.** That last result is ambiguous
about where the 0.200 ns goes: the worst path in the `owner` fit is the
`pll_hdmi` counter, not the arbiter's mux, so the comparator may be paying
for placement rather than for depth. The third shape tests the other half of
the question. A single `fair_win` register takes `fair_en && bus_req` when a
VRAM grant is taken and again when that transaction ends, so the VRAM branch
tests one bit -- `vram_req && !fair_win` -- where the old one tested an owner
code and a request line, and the mux that sells the grant sees a register
instead of a comparator. It latches a fact the old condition re-derived every
cycle, which is why the bench cannot tell the shapes apart: 327/383/495/719
fetches and 90/58/42/34 waits, check for check, in all three buses. The
window also clears itself when the bus drops `bus_req`, so a latched window
cannot hold VRAM off after the request it was opened for.

It also answers the question, and the answer is no: the latched shape fits
4,183 LABs, `emu` setup -5.120 and **`pll_hdmi` -0.428**, worse than the
comparator it was meant to replace. Three shapes of one feature now read
-0.678, -0.200 and -0.428 while the bench sees a single behaviour, and in
every one of those fits the failing paths sit inside `ascal`'s interpolator,
in the `pll_hdmi` domain -- a handful of them, 1.9 to 2.4 ns of total negative
slack where the `emu` domain carries 30,000. So the quarter-nanosecond is
not the arbiter and not the bit: it is where the fitter put whatever it moved,
and no cheaper decision logic buys it back. That is the strongest of the four
independent results --
the burst, the two fairness shapes and the renderer constant -- all pointing
the same way.

**What the cap costs the renderer, and what the fit said.** The cap is not only
a bench stand-in: `renderer_2d` fetches the 3D line as `D3_CHUNK`-halfword
bursts and `D3_CHUNK` is 64, so a 32-beat cap is that constant halved -- eight
bursts per 256-pixel line where there were four. `tb_renderer_2d` prices it:
the merge pass goes 284 -> 312 clocks, the line 1,039 -> 1,067, which is four
more grant latencies and still 213 clocks inside the 1,280-clock line period,
with `tb_3d_path` and the `PAK_REAL` bus bench green. The fit is what says no:
4,186 LABs, `emu` setup -4.372, **`pll_hdmi` -0.228** against the shipped
+0.038. A constant inside the renderer is not supposed to cost a quarter of a
nanosecond of the video domain, and that it does is the sharpest evidence yet
that the domain answers to placement: the same occupancy, one parameter
changed, 0.27 ns of margin gone.

**The write-data path.** `sdram_wdata` carries one halfword at grant, so a
burst write needs data per beat: staging fed by the master. The model fills
a FIFO of `wf_depth` halfwords at one per `wf_rate` clocks from the grant,
and a beat that arrives before its data stalls the burst. 1 KB at 16 beats:

| staging | source | clocks | stalls |
|---|---|---|---|
| none | -- | 961 | 0 |
| 16 deep | one a clock | 961 | 0 |
| 2 deep | one a clock | 961 | 0 |
| 1 deep | one a clock | 1,441 | 480 |
| 16 deep | one every 2 clocks | 1,185 | 224 |

Depth only buys head start, and the grant's own 9-clock latency already
gives it: two halfwords never stall, so the RTL price is 32 flops of double
buffering once the source keeps up. A single register cannot be refilled on
the cycle a beat takes it, so it alternates: 1,441 clocks for 480 stalls,
1.5x the burst it should be. And a
source at half the beat rate starves 224 of the 512 beats: depth cannot fix
a rate, the burst just degrades to 1.23x its cost, still 7.3x better than
the 8,704 word-at-a-time writes.


## Sanity check against the DS itself

Before trusting any of the numbers above, the core should be the machine it
claims to be. Every figure below is from GBATEK's DS technical data and
memory maps, read against the RTL and the constraints file:

| hardware | this core |
|---|---|
| ARM946E-S at 67.027964 MHz | 67.027964 MHz from the `pll` megafunction (`NDS.sdc`) |
| ARM7TDMI at 33.513982 MHz, exactly half | half-rate CE off the same clock |
| 4 MB main RAM, 16-bit bus | 4 MB at 0x0200_0000, one halfword a grant |
| 96 KB WRAM: 64 KB ARM7 + 32 KB shared | both mapped, shared half allocated by WRAMCNT |
| 656 KB VRAM as nine banks, A and I 128 KB, B..H 64 KB | the same nine banks at the same sizes |
| 2 KB palette + 2 KB OAM | palette RAM and engine A/B OAM |
| two 256x192 LCDs at 59.8261 Hz | 256x384 stacked, and every output mode lands on 59.8261 Hz |
| 263 lines a frame, 15.734 kHz line rate | CRT modes are 263 lines at 15.734 kHz |
| 8 KB instruction and 4 KB data cache, 32-byte lines, 4-way | 64 and 32 sets of 4 ways, 32-byte lines |
| 16 sound channels timed off 16.757 MHz | 16 channels, counter in the 16.757 MHz domain |
| four DMA channels, four timers per CPU | four of each |
| 3D engine, two 2D engines, capture | geometry + raster, engines A/B, composer |

The functional spec holds. The *timing* is where the model is not the
machine, and it is worth stating plainly because every clock count in this
document is in our currency:

- Hardware: a 16-bit bus at 33.514 MHz moves one halfword a cycle, so a
  32-bit word is two bus cycles, **59.7 ns**, when the controller pipelines
  consecutive accesses.
- One-clock model: a fill of 8 words takes 91 clocks at 67.027964 MHz, which is
  11.4 clocks -- 5.7 bus cycles, **170 ns** -- per word, 2.9x the hardware's
  best case. Without the collector it is 16 clocks a word, 239 ns, 4x.
- Nine-clock model: 34 clocks a word, 507 ns, 8.5x.

So the model is between three and eight times slower per word than the bus
it is standing in for, and the cause is structural: every halfword pays a
grant, a hold cycle and a strobe slot, where the hardware pays a cycle. Two
consequences. The absolute times quoted here -- a 1.9 us fill, a 130 us
kilobyte moved by DMA -- are upper bounds, not predictions. And the
collector's win is measured against a handshake-heavy model, so if real
hardware pipelines consecutive halfwords the absolute saving shrinks --
what survives is the shape: a per-word handshake removed, worth 1.4x to
2.1x depending on the latency assumption, in the same direction at both
ends of it.

What the check did *not* find is a functional mismatch: the clocks, cache
geometry (4 KB data / 8 KB instruction -- the common "8 KB data cache" claim
is wrong, and the core already had it right), VRAM bank sizes, frame rate
and line rate all match the hardware, and the audio and I/O counts do too.


## What actually fails in the video domain (2026-11-28)

Four fitted trees, timed path by path instead of by their summary slack and
filtered to the `pll_hdmi` clock:

| tree | seed | worst path | slack | skew | data delay |
|---|---|---|---|---|---|
| `nds-hdr-s4` (shipped) | 4 | shadowmask `sm_d1` RAM -> `vga_out` RAM | +0.038 | -0.592 | 5.902 |
| `nds-ship-s2` | 2 | `ascal` `o_poly_phase1.t1[0]` -> `o_h_poly_phase.t1[0]` | -0.526 | -0.452 | 6.606 |
| `nds-fairw-s4` | 4 | `ascal` `o_shift[17]` -> `o_hpixs.b[1]` | -0.428 | -0.139 | 6.821 |
| `nds-cap32-s4` | 4 | `ascal` `o_vpix_inner[1].g[5]` -> `o_poly_lum[7]` | -0.228 | -0.103 | 6.657 |
| `nds-ship-s5` | 5 | `osd` `osd_de[2]` -> `osd_mux` | -0.066 | -0.581 | 6.017 |

Four fits, four different worst paths, and not one of them starts or ends in
the PLL. TimeQuest names a generated clock after the register that gates it,
which is where the document's "binds on `pll_hdmi`'s counter" came from -- the
clock's name, not the logic on the path.

What the four rows share is the skew column: -0.10 to -0.59 ns of clock
arrival difference between the launch and latch register, against a 6.732 ns
relationship. At seed 2 the data path is the shortest of the four (6.606) and
the fit still fails by 0.526, all of it skew; on the shipped seed-4 tree the
skew is worse still (-0.592) and a 5.902 ns data path survives it by 0.038. So
this domain's margin is not logic depth, area or the arbiter: it is where two
144.93 MHz flip-flops land relative to one another, inside `ascal`'s
interpolator or the shadowmask path. That is why five bus candidates moved the
number by 0.1 to 0.7 ns without touching a single cell in the domain.

Where the delay is wire there is a second lesson. On `nds-fairw-s4`, 3.331 of
the 6.821 ns is interconnect from `o_shift[17]` to its first mux cell and
1.318 ns more to the second; the logic is three `Mux` cells. That is the
pipeline `MISTER_DISABLE_ADAPTIVE` deletes for 2,097 ALMs and still 0.188 ns
worse -- freeing area here buys nothing; shortening wires, or the skew,
would.

**The shipped tree's own seed spread.** Same tree (`dca8d3291a78`), three
seeds, everything else equal:

| seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst domain path |
|---|---|---|---|---|---|---|
| 2 (`nds-ship-s2`) | 4,191 | 40,325 | 38,185 | -4.969 | **-0.526** | `ascal` poly phase |
| 4 (`nds-hdr-s4`) | 4,191 | 40,283 | 38,144 | -5.300 | **+0.038** | shadowmask RAM -> RAM |
| 5 (`nds-ship-s5`) | 4,190 | 40,200 | 38,258 | -4.764 | **-0.066** | `osd` mux |

Two of the three seeds fail the slack rule, and the spread is **0.564 ns** --
nearly four times the 0.145 ns this document quoted from `nds-smwb`'s sweep,
and larger than any logic change priced here. For this tree the seed is the
knob. The shipped row is a seed-4 fit; a build of the same tree at seed 2 or
5 would not ship, which makes "which seed" a release decision rather than a
detail, and saying so is the cheapest change in this document.

The seed-2 figures were re-measured from a fresh copy of the tree today and
reproduced exactly (40,325 ALMs, 38,185 registers, a 4,079,660-byte rbf and
the same slacks), so that row is a measurement and not a stale one. The fresh
capture is `nds-ship-s2`; the older `nds-sh2` row carries the same figures
under a tree fingerprint that does not match this tree, which is why both are
kept rather than one rewritten.

Verdict: the bench is the deliverable, the shipped tree is still the one at
dca8d3291a78, and every shape priced this round stays in the patch -- the
collector at -0.302 ns on `pll_hdmi`, the narrow burst at -0.074, the
fairness bit at -0.678, -0.200 and -0.428 in its three shapes, and the halved
3D fetch burst at -0.228. Five candidates, five video-domain losses and one
conclusion: nothing bus-side or engine-side lands until that domain has
margin.

**What is left to try, in order.** First, the domain's failing path, now
measured rather than assumed: it is ascal's interpolator, and what it needs is
margin, not an arbiter that moves out of its way -- see *What actually fails
in the video domain* below. Second, a seed sweep as release procedure: the
three fairness shapes span 0.478 ns on identical bench behaviour, which is
and the shipped tree's own seeds 0.564 ns, so a green seed means nothing
until a seed is declared: README's *Seed policy* fixes seed 4 as the
release seed and seed 2 as its confirmation, both recorded in
`fits.csv`. Third, `ascal`'s counter enable, which is where the shipped tree's
0.48 ns of skew sits and which this licence cannot constrain -- and which
duplicating does not rescue either (-0.068, see *Duplicating the enable*
below). Fourth, once
margin exists, the two changes worth taking are the 32-beat cap (one constant,
28 clocks a line, already fitted red) and the collector, in that order, each
on its own fit.

### Duplicating the enable: 0.106 ns worse, and a different path (2026-11-28)

The five path rows above contain no enable and no counter: they are RAM-to-RAM
hops, interpolator stages and the OSD mux. That leaves one explanation for the
counter enable's price still standing -- not the bit, its reach. `sys_top`
drives a single sticky register, `scaler_out`, into ascal's `o_ce`, and that
one net gates both `OSWEEP`'s counters and the whole `VSCAL` interpolator, so
the fanout the fitter has to spread covers the block's worst paths. Duplicating
it tests the reach directly, and unlike a LogicLock region it is something this
licence allows.

The change is six lines and cannot alter behaviour: a second register,
`scaler_out2`, set by the same `cmd == 1` decode on the same clock, drives a
new port `o_ce2`, and `VSCAL` reads that one instead. Same data, same clock,
both sticky from the same write, so the two designs are functionally identical
and the fit is the only question. It was answered at seed 4 on the shipped
tree, `0882649dfe2a` against `dca8d3291a78`:

| tree | retiming | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|
| shipped (`nds-hdr-s4`) | on | 4,191 | 40,283 | 38,144 | -5.300 | **+0.038** | `sm_d1` RAM -> `vga_out` RAM |
| enable split (`nds-ce2`) | on | 4,178 | 39,871 | 38,263 | -6.345 | **-0.068** | `sm_d1` RAM -> `vga_out` RAM |

The split is 0.106 ns worse and fails the rule, and it did not even move the
path it was aimed at: `sm_d1` into `vga_scaler_out`'s shift register is still
first, at -0.068 over 5.962 ns of data delay and -0.638 ns of skew, with
ascal's `o_hcpt[2]` -> `o_radl3[8]` fourth at +0.107. So the enable was not
spreading anything onto that path -- or if it was, the fitter re-spent what it
gained. The two fits that do remove a candidate say the same thing from the
other side: the shadowmask bypass in logic took `sm_d1` out of the top twenty
and landed at -0.135, and this split leaves the bypass alone and lands at
-0.068. Different edits, different worst paths, the same quarter nanosecond.

What the report shows instead is a domain made of near-ties: the six paths
ending in the `pll_hdmi` clock run -0.068, +0.033, +0.068 and +0.107, one
violated of six. An edit worth less than that spread changes which path is
first and little else, which is why every change priced in this file lands
between -0.074 and -0.678 and none of them is separable from the seed.

The counters in the table are noise and should be read as such, because they
are larger than the effect: ALMs -412, registers +119 and `emu` setup -1.045 on
a tree that differs by six lines. A seed change on the identical shipped tree
already moves `pll_hdmi` 0.564 ns, registers 114 and ALMs 125, so one fit per
tree cannot price 0.1 ns. That is this measurement's other result, and the
reason the seed policy comes first in the list above.

Verdict: the enable stays as it is. The duplication buys nothing, so it goes
into `fpga/docs/line-collector.patch` with the rest of the unshipped work and
out of the tree, and the third item above is closed by it.


### Retiming off: -0.009, and five paths inside 2 ps (2026-11-29)

`PHYSICAL_SYNTHESIS_REGISTER_RETIMING` was already in `NDS.qsf` set to `ON`,
and the fitter's own log prices it at 3,002 ps of estimated slack improvement,
so it was the cheapest placement knob to test: one line, no logic. Set to
`OFF` on the shipped RTL, seed 4, fitted as `nds-psx` (tree `ff93d05cb807`,
which differs from the shipped `dca8d3291a78` in that line alone):

| tree | retiming | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|
| shipped (`nds-hdr-s4`) | on | 4,191 | 40,283 | 38,144 | -5.300 | **+0.038** | `sm_d1` RAM -> `vga_out` RAM |
| retiming off (`nds-psx`) | off | 4,115 | 37,391 | 35,930 | -5.511 | **-0.009** | `ascal` `o_vcpt_pre2[11]` -> `o_state.sREAD` |

Turning it off costs 0.047 ns and the green, so the knob stays `ON` and there
is nothing to take from it. What the fit is worth is the path list: its six
worst `pll_hdmi` paths land at -0.009, +0.001, +0.001, +0.001, +0.002 and
+0.005, five survivors inside a 4 ps band, and not one is the shadowmask path
that governs the shipped tree. A single QSF line moves the domain's floor by
47 ps and hands TimeQuest a different six paths to report -- the near-tie
structure *What actually fails in the video domain* found, seen from one more
direction.

The counters are the other result. Registers -2,214 and ALMs -2,892 on a
change that adds and removes no logic: retiming pulls registers into ALM
inputs and DSP blocks, and the fitter counts them where they land. No counter
column here can be read as a change in logic at the 0.1 ns scale, and this row
is the cleanest demonstration of it -- larger than any RTL effect recorded in
this file, produced by a fitter option.

So the knob list is closed: `PHYSICAL_SYNTHESIS_REGISTER_RETIMING` costs the
slack it claims to buy back, and synthesis effort is already a recorded no-op
(effort 10 and 12 produce the same rbf and the same slacks). What is left in
the domain is what the path lists keep saying it is -- register placement -- so
the next change worth a fit was one that adds a register rather than one that
asks the fitter to look harder. *An output stage in `ascal`* below is that
change, and it still fails the second seed.

### An output stage in `ascal`: green at three seeds, red at the pair

Two measurements say the video domain has no depth left to remove: its worst
paths are near-ties inside `ascal` and the shadowmask, and an identical tree
moves 0.564 ns between seeds. So the one untried shape is a register -- not a
moved net, an added stage. `VSCAL` now writes its eight ports from a shadow
set (`p_r`, `p_g`, `p_b`, `p_hs`, `p_vs`, `p_de`, `p_vbl`, `p_brd`) loaded on
the same enabled clock, and `o_r<=p_r` plus its seven siblings at the end of
the process leave every output one pixel clock late and nothing else changed.
Transparent by construction: one cycle of video delay, no new state, no reset.
No bench compiled `ascal` when this fit was run -- it is VHDL and there was
no ghdl on the machine then -- so the Quartus map was the only check it
got; `tb/tb_ascal_stage.vhd` is that check now (README, *ascal's output
stage*), and the map still gives 0 errors.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| shipped (`nds-ship-s2`) | on | 2 | 4,191 | 40,325 | 38,185 | -4.969 | **-0.526** | `ascal` poly phase |
| shipped (`nds-hdr-s4`) | on | 4 | 4,191 | 40,283 | 38,144 | -5.300 | **+0.038** | `sm_d1` RAM -> `vga_out` RAM |
| shipped (`nds-ship-s5`) | on | 5 | 4,190 | 40,200 | 38,258 | -4.764 | **-0.066** | `osd` mux |
| output stage (`nds-cepipe-s1`) | on | 1 | 4,149 | 37,981 | 37,138 | -5.832 | **+0.215** | `ascal` `o_b[4]` -> `sm_d1` RAM |
| output stage (`nds-cepipe-s2`) | on | 2 | 4,108 | 37,999 | 37,032 | -5.728 | **-0.032** | `sm_de2` RAM -> `hdmi_osd` `multiscan[1]` |
| output stage (`nds-cepipe`) | on | 4 | 4,128 | 37,905 | 36,994 | -5.869 | **+0.092** | `ascal` `o_hbcpt[2]` -> `o_fload[0]` |
| output stage (`nds-cepipe-s5`) | on | 5 | 4,122 | 37,955 | 37,098 | -6.093 | **+0.046** | `ascal` `o_acpt4[3]` -> `o_hpixs.b[1]` |
| output stage, retiming off (`nds-psx-stage`) | off | 4 | 4,142 | 37,516 | 35,975 | -6.564 | **-0.146** | `sm_d1` RAM -> `vga_out` RAM |
| output stage + OSD register (`nds-osdreg-s2`) | on | 2 | 4,183 | 39,862 | 38,027 | -6.335 | **-0.793** | `ascal` `o_hcpt[11]` -> `o_pev[0]` |
| output stage + OSD register + `o_pev` pipeline (`nds-pev-s2`) | on | 2 | 4,135 | 38,476 | 37,436 | -5.713 | **-0.182** | `ascal` `o_vcpt_pre3[9]` -> `o_vcpt_pre3[11]` |

Every row says which `PHYSICAL_SYNTHESIS_REGISTER_RETIMING` state it was
fitted with: `on` is what `NDS.qsf` ships, and the `off` rows exist to
price the knob, not to ship.

Verdict: it does not ship, by the rule as written. Green at seeds 1, 4 and 5,
red at seed 2 by 32 ps -- and seed 2 is the declared confirmation -- so the
stage stays in `fpga/docs/line-collector.patch` with the rest of the unshipped
work. Counting three green seeds and calling it a pass would be the seed hunt
the policy forbids; what the fourth fit changes is what the failure looks
like.

What four seeds say that two could not. The stage's own spread is 0.247 ns
across 1, 2, 4 and 5, against 0.564 across the shipped tree's three, and its
worst seed violates by 0.032 where the shipped tree's worst violates by 0.526.
Green at three of four against the shipped tree's one of three -- and the seed
that fails does not fail on the shipped tree's path: `sm_de2` RAM into
`hdmi_osd`'s `multiscan[1]`, where the shipped tree's seed-2 failure is inside
`ascal`'s poly phase. Every seed has its own worst path: `ascal` `o_b[4]` into
the shadowmask RAM at seed 1, `ascal` `o_acpt4[3]` into `o_hpixs.b[1]` at seed
5. Nothing is being fixed in place; the domain moves as a whole and now moves
it 0.215 ns at its best seed, which is the placement thesis again with a tree
that survives three placements out of four.

It also prices the next attempt. The pair fails by 32 ps on one path that is
now named, so the change worth a fit is not another general stage but a
register where `sm_de2` meets the OSD mux -- and if that cannot be made
transparent, the honest reading is that this tree is good enough for every
release except a seed-2 one, which is a policy question and not an RTL one.

The counters stay unexplained, and the record should say what is and is not
known about them. The patch adds 29 registers and no logic; the map prices
the change at +31 registers and +51 ALUTs; the fits report
1,150 fewer registers at seed 4 and 1,153 fewer at seed 2 -- 38,144 to
36,994 and 38,185 to 37,032 -- with 2,378 and 2,326 fewer ALMs. The two
seeds agree to within three registers, so the delta belongs to the netlist
rather than to placement, and it is forty times the register count the
change adds: it is not the stage's own flops on either side. The patch
adds those flops and the `o_ce` -> `o_ce2` copy, and nothing else.

Swings that size do not need an RTL change. Turning
`PHYSICAL_SYNTHESIS_REGISTER_RETIMING` off on the shipped tree moved 2,214
registers and 2,892 ALMs at one seed, on a QSF line that adds and removes no
logic. The reading that fits both is the fitter's own bookkeeping -- ALM
register packing, and the retiming it is allowed to do -- rather than a
decision inside `ascal`. That is a reading, not a measurement.

The map settles that reading, because the arithmetic above only means
something if the RTL really adds a few dozen registers. `quartus_map NDS`
on the two sources -- Analysis & Synthesis only, 8 min 22 s and 8 min 55 s,
no fitter involved -- gives:

| entity | head (ALUTs / regs) | stage (ALUTs / regs) |
|---|---|---|
| `ascal:ascal` | 2,810 / 4,386 | 2,817 / 4,416 |
| `sys_top`, own level | 52,174 / 30,428 | 52,218 / 30,429 |
| `sys_top`, with children | 54,984 / 34,814 | 55,035 / 34,845 |

The total moves 31 registers and 51 ALUTs, not 1,150 and 2,378: one is
`scaler_out2` in `sys_top` and the rest is the stage. So the flops the change
declares are in the netlist before the fitter runs, and the
thousand-register delta appears only after it -- in retiming and ALM
register packing, where the retiming-off control already moved 2,214
registers and 2,892 ALMs on a QSF line that adds no logic. Measured, not
inferred: the fit delta is the fitter's bookkeeping.

The row split is good to four registers, not one. The inferred block
`altshift_taps:sm_de2_rtl_0` (4 registers, 6 ALUTs) sits in `sys_top`'s own
row on the head tree and is absent on the stage tree, where `ascal` instead
holds `altshift_taps:o_v_poly_phase_a2.t3_rtl_0` with the same counts. The
two cancel in the total, which is why the design-level +31 is the number to
quote and a row is not.

The same knob on the stage tree is the control for that reading. One fit at
seed 4 with `PHYSICAL_SYNTHESIS_REGISTER_RETIMING` off -- the last row of the
table, 47 minutes -- moves 36,994 registers to 35,975 (-1,019) and 37,905
ALMs to 37,516 (-389), 89 % of the -1,150, and costs 0.238 ns and the green:
`pll_hdmi` goes from +0.092 to -0.146, landing on the shipped tree's own
`sm_d1` RAM -> `vga_out` path. Turn the knob off on both trees and the stage
is +45 registers (35,930 -> 35,975), the map's +31 plus fit-level packing.
So the thousand-register delta is retiming, and the 1,150 is a loan retiming
takes back -- with the margin that came with it, which is why the QSF line
stays `ON`.

### A register at the OSD input: the path leaves, the seed stays (2026-11-30)

The stage's failing seed names one path, and it is the only `pll_hdmi` path
in the top list that starts at a memory rather than a register: `sm_de2`,
the inferred shift-taps block behind `MISTER_DISABLE_SHADOWMASK`, into
`hdmi_osd`'s `multiscan[1]`. So the change worth a fit was not another stage
but one register on the OSD's four inputs, all on `clk_hdmi`:

```verilog
reg [23:0] osd_din_r;
reg        osd_hs_r, osd_vs_r, osd_de_r;
always @(posedge clk_hdmi) begin
	osd_din_r <= hdmi_data_mask;
	osd_hs_r  <= hdmi_hs_mask;
	osd_vs_r  <= hdmi_vs_mask;
	osd_de_r  <= hdmi_de_mask;
end
```

Transparent by construction: `din`, `hs`, `vs` and `de` move together, so the
overlay stays on the same pixel and the video leaves one pixel clock later.
`ascal` changes its outputs only on the enabled clock, so the register samples
a value that is already stable between enables -- the delay is exactly one
enabled clock and never a torn one. It is the fourth hunk of the patch's
`sys_top.v` section and is staged there with the stage; the tree still has no
version of it. No bench covers it: there is no top-level video bench, so the
map and the fit are the only checks, and neither of them proves the picture is
still aligned.

The fit is `nds-osdreg-s2`, stage plus register, seed 2, retiming on, 47
minutes. `quartus_map NDS` on the same two sources prices the register itself
at +9 registers and -48 ALUTs -- 54,987 / 34,854 against the stage's
55,035 / 34,845 -- so the change is in the netlist and its ALUT delta is
inside the row-split noise. The fit reports 38,027 registers, 3,173 above the
map's count, which is the fitter's duplication and packing again rather than
structure.

What the fit answers is the path, and the answer is yes: `sm_de2` into
`multiscan[1]` is gone from the top eight, and the OSD's own worst path is now
-0.044, `v_cnt[8]` into `osd_div[2]`. The other seven are inside `ascal`,
from -0.554 to -0.028, and the worst of them is `o_hcpt[11]` into `o_pev[0]`
at -0.793. So the register did what it was aimed at and the domain's floor
moved somewhere else, 0.761 ns lower than the stage at the same seed.

That is the result, and it is not a green. LABs are 4,183 of 4,191, so this
design is at its logic ceiling. The flop count is not what fails it, though:
27 registers added off the video path on the same stage tree are green at
seed 2, +0.285 (*27 flops that are not on the path* below), so the failure
follows where this register sits -- in the OSD mux's own logic on `clk_hdmi`
-- rather than how many flops it adds. Read together with `nds-cepipe-s2`,
the pair says the seed-2 failure was never the OSD path's fault alone:
removing that path does not remove the failure, it hands it to `ascal` with
less room.

Verdict: the register does not ship either, and it stays in
`fpga/docs/line-collector.patch` with the stage. The next change worth a fit
is one that reduces the `pll_hdmi` register-to-register depth inside `ascal`
-- the same seeds' worst paths are all there now -- rather than one that
moves where the domain's floor sits.

### 27 flops that are not on the path: green at the seed (2026-12-01)

The OSD register's fit left one reading untested: 4,183 of 4,191 LABs and a
27-flop addition either side of a 32 ps failure, which reads like a logic
ceiling that charges for any flop. The control is the same stage tree
(`7059c744e534`, seed 2) with 27 registers added where the OSD register is
not: on `clk_sys`, behind the status bus, one clock of latency on 27 bits of
`gp_out` that no reader can see.

Getting the flops to exist took two corrections, and both are the kind that
produce a fit and measure nothing. A free-running LFSR on `clk_sys` with
`(* preserve *)` was optimised away -- the map came back at the stage tree's
own 34,818 registers, not one more -- because a register nothing reads is
dead logic. A two-deep delay of the same bus was then folded into a
shift-register RAM (34,758, sixty fewer than the tree it was added to),
which is the fitter using `altshift_taps` for what it is for. With
shift-register recognition off on that one register the flops stick: the map
counts 34,838, +20 where the block declares 27, because seven of the delayed
bits are tied off or duplicate another and Quartus builds one flop each.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| output stage (`nds-cepipe-s2`) | on | 2 | 4,108 | 37,999 | 37,032 | -5.728 | **-0.032** | `sm_de2` RAM -> `hdmi_osd` `multiscan[1]` |
| output stage + 27 flops off the path (`nds-flop27-s2`) | on | 2 | 4,149 | 37,810 | 36,488 | -6.056 | **+0.285** | `ascal` `o_v_poly_t.b0[10]` -> `o_v_poly_pix.b[0]` |
| output stage + OSD register (`nds-osdreg-s2`) | on | 2 | 4,183 | 39,862 | 38,027 | -6.335 | **-0.793** | `ascal` `o_hcpt[11]` -> `o_pev[0]` |

The control is green, 0.317 ns better than the tree it was added to, and it
uses 41 more LABs to get there -- so 99 % utilisation is not by itself what
fails a seed. Three of its eight worst paths are the polyphase pixel mux at
+0.289 to +0.292 and no OSD path and no shadowmask path is in the list at
all: the registers did not buy a re-placement, they bought a different one.
Registers fall 544 and ALMs 189 at the same seed, which is the fitter's
bookkeeping again and larger than anything 20 flops can own.

What that settles is the OSD register's reading. Its -0.793 is not the price
of 20 flops at 99 % LAB utilisation -- the same count, placed off the path,
closes the domain 0.317 ns better than the tree it was added to. The failure
follows the register's position, in the OSD mux's own logic on `clk_hdmi`,
rather than its count, which is the distinction the seed policy exists to
force. The row stays a measurement and the register stays in
`fpga/docs/line-collector.patch`.

### Pipelining the border enable: the path leaves, 0.611 ns better (2026-12-01)

The OSD register's fit left one path at the top of its list that is a
register-to-register compare inside `ascal`: `o_hcpt[11]` into `o_pev[0]`, at
-0.793. `o_pev` is the border enable -- `o_hcpt` against `o_hmin`/`o_hmax`
AND `o_vcpt` against `o_vmin`/`o_vmax`, four 12-bit comparators -- and it
lands in the first position of an eleven-stage shift that carries it to
`o_pev(11)`, where it chooses the border colour. The chain is eleven deep,
so the compare is evaluated for the pixel that entered eleven clocks ago; it
does not have to be evaluated in one clock.

The change splits it: each axis registers its half one clock earlier
(`o_pevh`, `o_pevv`) and the first shift position ANDs them. `o_pev(11)` is
unchanged by construction -- it is still slot 11 of the same shift -- so the
picture, the syncs and the border move by nothing. `tb/tb_ascal_stage.vhd`
is what checks that, and the stage variant now carries this hunk: `brd`
moves on every traced line (48 border pixels inside a 112-pixel line), the
tool refuses a run whose `brd` never moves, and a second control that
narrows the border by one pixel is rejected in both clocks. None of that
asks the fitter anything.

The map, though, does not like it. The base tree's `o_pev` chain is inferred
as `altshift_taps` (8 registers, 14 ALUTs, 36 memory bits); with the decode
in front of it the chain is logic, and Analysis & Synthesis moves from
54,987 ALUTs and 34,854 registers to 55,146 and 34,851 -- +159 ALUTs for the
same function, on a design using 99 % of its LABs.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| output stage + OSD register (`nds-osdreg-s2`) | on | 2 | 4,183 | 39,862 | 38,027 | -6.335 | **-0.793** | `ascal` `o_hcpt[11]` -> `o_pev[0]` |
| + `o_pev` pipeline (`nds-pev-s2`) | on | 2 | 4,135 | 38,476 | 37,436 | -5.713 | **-0.182** | `ascal` `o_vcpt_pre3[9]` -> `o_vcpt_pre3[11]` |

The path is gone from the top eight and the domain moves 0.611 ns: four
paths at -0.177 to -0.182, all of them `o_vcpt_pre3`'s own carry, then
`o_vacpt[2]` into `o_vpixq_pre[3].b[3]` at -0.064 and green from +0.032.
LABs fall 48 and registers 591 on a change that adds two flops, which is the
fitter's bookkeeping again and not a decision inside `ascal`.

Verdict: it does not ship, and this time the policy is the reason rather
than the change. -0.182 at seed 2 is still red, so the pair is not met. What
the fit buys is a price and a name: 0.611 of the 0.793 that seed was failing
by came from one combinational compare, and what is left is the vertical
counter's carry. The next change worth a fit is a register on
`o_vcpt_pre3`, which is where the floor sits now.

### The release seed reads the same tree 0.127 ns short (2026-12-01)

The seed policy exists because a seed is a placement and not a property of
the design. Seed 2 priced the border pipeline at -0.182; the same tree at
seed 4, the release seed, is -0.127. The conclusion is the same -- it does
not ship -- but the path is not, and that is what the second fit buys.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| output stage + OSD register + `o_pev` (`nds-pev-s2`) | on | 2 | 4,135 | 38,476 | 37,436 | -5.713 | **-0.182** | `ascal` `o_vcpt_pre3[9]` -> `o_vcpt_pre3[11]` |
| the same tree (`nds-pev-s4`) | on | 4 | 4,143 | 38,487 | 37,272 | -5.126 | **-0.127** | `ascal` `o_hcpt[5]` -> `o_vcpt_pre2[5]` |
| shipped tree, for scale (`nds-hdr-s4`) | on | 4 | 4,191 | 40,283 | 38,144 | -5.300 | +0.038 | -- |

Four paths share the top of the seed-4 list, -0.127 to -0.123, and they
leave `o_hcpt[5]` for `o_vcpt_pre2[5]`, `o_vcpt_pre2[4]`, `o_vcpt[4]` and
`o_vcpt_pre2[2]`. The chain is `Add177` (the 12-bit `o_hcpt+1`),
`LessThan38` (`o_hcpt+1<o_htotal`) and then the line-advance enable that
updates the vertical shift: eight interconnect hops worth 3.253 ns and nine
cells worth 3.282 ns, 6.535 ns of data between two flops of one clock.

Neither the border decode nor the vertical counter's carry is in that list.
The pipeline's target path is gone at this seed as well, so what -0.182 at
seed 2 and -0.127 at seed 4 have in common is that both are red. A tree read
at two seeds is one placement watched twice, not two placements agreed.

Verdict: another measurement, not a release. -0.127 at the release seed is
the number that decides, and it is 0.165 ns below the shipped tree's +0.038.
The floor there is the horizontal counter's increment-and-compare -- `Add177`
into `LessThan38`, one level below the vertical counter's carry in the same
chain -- and that is where the next retime belongs.

### A successor register for the vertical counter (2026-12-01)

The fit before this one ended with four paths at -0.177 to -0.182, every one
of them `o_vcpt_pre3`'s own carry: `o_vcpt_pre3[9]` into bits 8, 9, 10 and
11 of the same register, through `Add179`, the twelve-bit `+1`. The counter
does three things on one clock -- increment, wrap at `o_vtotal`, reload at
`o_vsstart` -- and the wrap compare reads the end of that adder, which sat
across five cell hops and 3.57 ns of pure interconnect in that placement.

The change keeps the successor in a register of its own. `o_vcpt_nx` is
`o_vcpt_pre3+1` by induction: declared `:= 1`, set to 1 when the counter
wraps to 0 and to `o_vsstart+1` when it reloads, otherwise
`o_vcpt_pre3<=o_vcpt_nx` and `o_vcpt_nx<=o_vcpt_nx+1`. Every branch keeps
`nx = pre3+1`, so the counter still advances one line per line and the wrap
test reads a flop instead of the adder's last sum bit. The `MOD 4096` on the
increment goes with it: a twelve-bit `+1` wraps by type, and `o_vtotal` is a
`uint12`, so the wrap branch catches 4095+1 before the else branch could.

`tb/tb_ascal_stage.vhd` carries the hunk in the same variant as the rest of
the patch, so the five-step suite compares a tree that has this counter
against the tree that does not: five interpolators, plain and gapped clocks
with gap lengths 2 and 3, both control mutations in both clocks, a full
frame, and the down geometry with stalls. All of it passes, which is the
claim that the picture still advances exactly as before. What a bench cannot
say is what the fitter makes of it.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| output stage + OSD register + `o_pev` (`nds-pev-s2`) | on | 2 | 4,135 | 38,476 | 37,436 | -5.713 | **-0.182** | `ascal` `o_vcpt_pre3[9]` -> `o_vcpt_pre3[11]` |
| + successor register (`nds-pev3-s2`) | on | 2 | 4,188 | 41,019 | 38,405 | -5.841 | **-0.214** | `ascal` `o_vcpt_pre2[10]` -> `o_state.sREAD` |

The path it was written to remove is gone: `o_vcpt_pre3` and `Add179` are
not in the top eight at all. What the top eight are, to seven places out of
eight, is `o_vcpt_pre2` into the vsync state machine -- [10] to
`o_state.sREAD` at -0.214, [7] to the same state at -0.176, [8] at -0.152,
[10] to `o_state.sDISP` at -0.161, [7] at -0.123, [8] at -0.099, [0] at
-0.066 -- with `Equal36`, an equality compare on `o_vcpt_pre2`, into
`vcarry_v` into `o_state~18` on the way, on hops of 1.171 and 1.487 ns. The
eighth place is `o_hcpt[8]` into `o_radl0[9]` at -0.033.

So the counter's own carry was removable, and removing it did not buy the
seed: the domain is 0.032 worse at the same seed, and the floor moved one
tier along the same chain rather than down. The area is why that is neither
a surprise nor a measurement of the change: 53 more LABs, 2,543 more ALMs
and 969 more registers on twelve more flops, the same order as the
544-register swing the twenty-flop control produced in the other direction,
which is placement bookkeeping and not size. A tree that is re-placed is a
different tree, and at 99 % LAB utilisation the difference is worth more
than the change.

Verdict: another price, not a release. The register is exact -- the bench
says so over five steps -- and the fit says the twelve-bit adder was not
what would have made this seed green. What is left is a compare whose input
is the vertical counter and whose output is the vsync state machine, and a
change that would shorten *that* -- deciding the line's state a clock
earlier, from `pre3`, the way the border decode is now decided -- is a
different kind of change and a fit of its own.

### The counter at the release seed: one path, 0.457 of skew (2026-12-01)

The counter tree was fitted at seed 4 as well, because -0.214 at seed 2 is
one seed and not a verdict on a change.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| `nds-pev3-s2` | on | 2 | 4,188 | 41,019 | 38,405 | -5.841 | **-0.214** | `ascal` `o_vcpt_pre2[10]` -> `o_state.sREAD` |
| `nds-pev3-s4` | on | 4 | 4,191 | 41,021 | 38,298 | -6.708 | **-0.293** | `hdmi_osd` `v_cnt_2` -> `multiscan[0]` |

At seed 4 the domain misses on exactly one path: `hdmi_osd|v_cnt_2` into
`hdmi_osd|multiscan[0]`, 6.368 ns of data and -0.457 of clock skew, then
nothing until five polyphase paths at -0.047. The skew is most of that
path's story -- with the -0.10 the others carry, the same data delay would
clear the requirement by about 0.35 -- so what seed 4 fails on here is where
the OSD's clock landed, not anything the counter change added.

That does not make the counter green anywhere: -0.214 at seed 2 and -0.293
at seed 4, against -0.182 and -0.127 for the tree it was added to. Both
seeds agree the change costs; they disagree by 0.134 about how much, which
is the size of the placement noise the ledger cannot yet separate from a
change.

Verdict: still not a release, and now for a second reason -- one of the two
seeds fails on a path this change does not touch, at a skew larger than the
violation itself.

### The line-advance enable: the floor is the divider now (2026-12-01)

The third unshipped change retimes the line-advance enable the way the
vertical counter was retimed: `o_hcpt_nx` holds the successor, `o_hcpt+1`,
so the wrap compare against `o_htotal` reads a flop instead of the end of
the adder, and the `MOD 4096` on a twelve-bit `+1` drops out.

| tree | retiming | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|---|
| output stage + OSD register + `o_pev` (`nds-pev-s2`) | on | 2 | 4,135 | 38,476 | 37,436 | -5.713 | -0.182 | `ascal` `o_vcpt_pre3[9]` -> `o_vcpt_pre3[11]` |
| + both successor registers (`nds-hcpt-s2`) | on | 2 | 4,161 | 38,978 | 38,065 | -5.378 | **+0.170** | `ascal` `o_div[0][20]` -> `o_div[1][20]` |

At seed 2 the domain clears by 0.170, and every one of the eight worst
paths is the same pair of flops: `o_div[0][20]` into `o_div[1][20]`, 5.886
ns of data under a 6.732 ns relationship with 0.200 of clock uncertainty
and 0.476 of skew against it, the eight differing only in the last few
hundredths of data delay. That is the divider's own chain, which this
change does not touch. The three paths the earlier fits were failing on --
the `o_hcpt+1` compare, the vertical carry, the vsync state machine -- are
all gone from the list.

0.352 is a large move for two registers, and part of it is placement: the
same tree reads 2,041 fewer ALMs than the one it was added to, which is
bookkeeping the ledger has already seen swing that far between seeds. What
the numbers support is narrower and still worth having: at this seed the
retimes remove the paths that were failing, and what is left underneath
them is the divider.

Verdict: green at the confirmation seed, not a release. Seed 4 is the
release seed, and the tree with both successors reads -0.118 there (see the
union section below), so this rung is not green at the seed that counts.
The patch now carries this change alone, at a price no fit has measured
yet.

### The counter retime comes out (2026-12-01)

Measured at both seeds, the vertical counter's successor register lost slack
both times: -0.214 at seed 2 and -0.293 at seed 4, against -0.182 and -0.127
for the tree it was added to. A change that is worse at both seeds has no
release in front of it, so it comes out of `docs/line-collector.patch`. The
ascal section now carries the output stage, the OSD register, the `o_pev`
pipeline and `o_hcpt_nx`; `o_vcpt_pre3` is back to the shipped compare, and
the section still applies to the shipped source byte for byte.

What the cut costs is a number. The +0.170 at seed 2 was measured on the tree
that carried both registers; nothing here claims it for the cut tree, which
has not been fitted. That fit is next, because the patch now holds a change
whose price at either seed is unknown.

The withdrawal also says something about the method, which is the section
after this one.

### Challenging the ladder (2026-12-01)

The work so far has been a ladder: find the worst path, put a register in
front of it, fit, find the next. Four rungs, all in `pll_hdmi`:

| rung | seed 2 | seed 4 | spread | worst path after it |
|---|---|---|---|---|
| shipped (`nds-hdr-s4`) | -- | +0.038 | -- | divider |
| OSD register (`nds-osdreg-s2`) | -0.793 | -- | -- | `o_hcpt[11]` -> `o_pev[0]` |
| + `o_pev` pipeline (`nds-pev`) | -0.182 | -0.127 | 0.055 | `o_vcpt_pre3` carry |
| + vertical successor (`nds-pev3`) | -0.214 | -0.293 | 0.079 | `o_vcpt_pre2` -> state, OSD |
| + pixel successor (`nds-hcpt`) | **+0.170** | -0.118 | 0.288 | divider, polyphase |

Three things in that table the ladder assumes are not there.

First, a rung can remove its path and still lose slack. The vertical
successor deleted the `o_vcpt_pre3` carry from the top eight at seed 2, and
the domain went from -0.182 to -0.214: the freed slack went somewhere else,
onto `o_vcpt_pre2` into the vsync state machine, which the change does not
touch. "The path is gone" and "the design is faster" are different claims,
and only the second is a reason to keep a change.

Second, at this resolution the rungs are not separable from the seeds. The
counter moves the domain 0.032 the wrong way at seed 2 and 0.166 the wrong
way at seed 4, so the same change is worth 0.134 more at one seed than at
the other. A rung worth less than about 0.15 cannot be ranked against
another rung, and two of the four are in that band. The early rungs clear
it; the late ones do not.

The spread column is the other half of that: two fits of one tree. It reads
0.055 and 0.079 over the two middle rungs and 0.288 over the last, so the
seed is not a constant tax on every tree at this fill -- it was under 0.08
until the last rung. What the last row says is narrower than "the floor
moves with the seed": at this fill the design's slack depends on where two
clock branches land, and one reading per tree cannot tell that apart from a
rung worth 0.17.

Third, the ladder ends somewhere it cannot climb. With both registers in,
all eight worst paths at seed 2 are `o_div[0][20]` into `o_div[1][20]`:
5.886 ns of data under 0.476 of adverse clock skew. Three of the four rungs
moved the target from one logic path to another; the fourth moved it onto
the divider, which no rung touched. The divider section at the end of this
file takes that path apart: the 5.886 is two 21-bit carry chains in series,
because `HSCAL` does the divider's eight steps two per clock, so this is a
construction and not a wall.

So the challenge to the method is this: the ladder is a good way to learn
what the domain is made of and a bad way to decide what ships. It got the
first half right -- each rung removed the path it was aimed at -- and the
second half wrong twice: the last rung's gain did not survive a second
seed, and the floor it reached is two adders deep by construction. A rung
that shortens the divider is a change to `ascal` and to the bench, which is
a different kind of claim from a register and a fit.

What would falsify this was cheap to run: the tree with both registers
green at seed 2 and green again at seed 4. It was run, and that tree reads
-0.118 at seed 4 (see the next section): the last rung's 0.170 does not
survive it, and what is left is one seed, which the policy says is not a
release.

### The union at the release seed: green at two, red at four (2026-12-01)

| tree | seed | LABs | ALMs | regs | `emu` | `pll_hdmi` | worst path |
|---|---|---|---|---|---|---|---|
| both successors (`nds-hcpt-s2`) | 2 | 4,161 | 38,978 | 38,065 | -5.378 | **+0.170** | `o_div[0][20]` -> `o_div[1][20]` |
| the same tree (`nds-hcpt-s4`) | 4 | 4,181 | 39,457 | 38,219 | -5.951 | **-0.118** | `o_h_poly_use_adaptive` -> `o_h_poly_phase.t1[10]` |

Two fits of one tree, 0.288 apart, and not the same floor underneath: at
seed 2 all eight worst paths are the divider at -0.476 of skew, and at seed 4
the divider is not in the list at all. The worst path there is a polyphase
phase register, 6.476 ns of data at -0.174 of skew, then five polyphase data
paths at -0.030 carrying -0.457.

One correction, from the round that fitted the cut tree: the directories
these two rows were recorded from now hold the tree the patch builds, not a
tree with both successor registers, and the tree that does carry both has
never been fitted. The rows keep their figures and the verdict keeps its
direction -- red at the release seed -- but what they establish is the patch
tree's two seeds, not the union's. The section on the seed-4 fit below takes
that apart.

That is the falsification test the section above asked for, and the ladder
fails it. The last rung is worth +0.170 on one seed and -0.118 on another,
so its value is not a property of the change. By the policy the tree is
simply red: green at one seed and red at the other is not a candidate.

It also retires the phrase "the floor". There were three different answers
for what sits under this domain in four fits -- the vertical carry, the
vsync state machine, the divider, the polyphase phase register -- and which
one appears depends on where the fitter put the clocks. A floor that moves
with the seed is not a floor to climb toward; it is the noise, seen from
underneath.

The cut tree was then fitted at seed 4, and the flow stopped after mapping:
no fitter was left running, the guard's log was empty, and the database held
only `NDS.map.rpt` from 20:51. Nothing is claimed for it. It was restarted
from that map, because it is the tree the patch builds, it has a real chance
of being red at 4 for the same reason this one was, and that answer is worth
more than another rung.

### Probing the divider's 0.476 (2026-12-02)

The ladder left the divider as the worst path, so the next question is what
is actually wrong with it. The two databases above answer that: `quartus_sta
-t` with `report_timing -setup -npaths 2 -detail full_path` against
`pll_hdmi`, 51 seconds for both fits.

The split is not the one the ladder assumed:

| part | seed 2 (`nds-hcpt-s2`) | seed 4 (`nds-hcpt-s4`) |
|---|---|---|
| worst path | `o_div[0][20]` -> `o_div[1][20]` | `o_h_poly_use_adaptive` -> `o_h_poly_phase.t1[10]` |
| relationship | 6.732 | 6.732 |
| clock uncertainty | -0.200 | -0.200 |
| clock skew | -0.476 | -0.174 |
| data delay | 5.886 | 6.476 |

The seed-2 skew first. The launch flop is `FF_X25_Y77_N44` and the capture
is `FF_X24_Y78_N56`, one row and one column apart, and the clock reaches
them 8.704 and 8.228 ns after the edge: 2.343 of route and 0.565 of cell for
the launch, 1.929 and 0.503 for the capture. The two branches separate above
the global clock buffer, not on the way to the flops, so no placement region
puts them on one branch. Seed 4 is the same story on other flops: the
polyphase paths at -0.030 carry -0.457 between `FF_X16_Y74_N20` and
`FF_X30_Y75_N26`, fourteen columns apart. So 0.46 to 0.48 is what this
clock build produces between two branches at this fill, whichever paths sit
on them; the skew is the clock tree's and the path inherits it.

The data delay is the part the ladder got wrong. The path has two logic
levels and 33 cells, and they are two 21-bit carry chains in series: the
first, `Add112`, ends 2.279 ns after the launch edge, 0.911 of route later
`Add114` starts, that ends at 13.514, another 2.531, and 0.517 of route and
the flop's 0.559 of setup finish it. The arithmetic is not hidden in the
netlist: `ascal`'s `HSCAL` process runs a 21-bit non-restoring divider over
`FRAC(8)` as four stages of two conditional add/subtracts, two per clock,
and `o_div[0]` -> `o_div[1]` is the second of those stages. The direction
word reaches `o_hfrac(1)` three clocks after the sample enters, and the two
chains are the second and third stages, not a long route.

That makes this floor a construction. Under the same 0.476 of skew, a stage
between the chains leaves one 2.531 ns chain, 0.517 of route and 0.559 of
setup in the cycle: 3.607 ns of the 6.056 the requirement allows, or about
2.4 ns of slack. That is arithmetic from the path above and not a fit, and
it is the divider alone: both seeds put their other paths under 0.5 of skew,
so nothing else in the domain is two adders deep.

What it would take is a divider with one add per clock instead of two, and
the alignment to match -- a change to `ascal` and to the bench, not a
register and a fit. The sections after this one scope it and find that it
buys nothing that binds. It is not in the patch. The probe's cheaper result
is the other half: the rungs were right that the skew is placement's and
wrong that the path it carried was out of reach.

### The worst path in the ledger (2026-12-02)

`area_audit.py --paths` fills four columns the ledger did not have:
`path_from`, `path_to`, `path_skew` and `path_data`, read from the first
row of a `report_timing -detail summary` page. Quartus's own `NDS.sta.rpt`
carries the per-clock slack table and not the paths, so the tool asks
TimeQuest for the page when the directory does not already hold it -- 51 s
for two trees in the probe above -- and the row keeps it after the report
directory is gone, which is the point of the ledger.

The two fits the probe read now carry theirs:

| ledger row | worst path | skew | data |
|---|---|---|---|
| `nds-hcpt-s2` | `o_div[0][20]` -> `o_div[1][20]` | -0.476 | 5.886 |
| `nds-hcpt-s4` | `o_h_poly_use_adaptive` -> `o_h_poly_phase.t1[10]` | -0.174 | 6.476 |

Nothing in the audit compares those columns against a document table,
because no table carries a path as a number; what they change is that "the
worst path at seed 2" is now a row a reader can check rather than a claim
in prose. The other fitted trees in the ladder have no report left, so
their columns are empty, and that is the honest state: `--paths` fills
them for any directory that still holds its fit.

### The divider change, scoped (2026-12-02)

The probe above priced a stage between the divider's two adders at about
2.4 ns of slack. This is what building it would mean, and what it would be
worth.

**What the divider is.** `HSCAL` starts from `o_hacc * 256`, subtracts
`o_hsize * 256`, then adds or subtracts `o_hsize * {128, 64, 32, 16, 8, 4,
2}` back into the remainder, one quotient bit per step: eight steps for
`FRAC(8)`, collected in `dir_v(11 DOWNTO 4)`. Four stages do two of them
per clock and the intermediate remainders are registered in `o_div(0 TO
2)`, so a sample's direction word reaches `o_hfrac(1)` three clocks after
the sample enters.

**The change.** One step per clock: eight stages, one 21-bit conditional
add or subtract each, `o_div` grows from three registers to seven, and the
word reaches `o_hfrac(1)` seven clocks after the sample enters -- four
clocks later than today. The arithmetic on the path is the probe's: one
2.531 ns chain, 0.517 of route and 0.559 of setup is 3.607 of the 6.056
the relationship allows, so about 2.4 ns of slack under the same 0.476 of
skew. Whether a fit agrees is a separate question; this is arithmetic.

**What has to move with it.** The divider's latency is fixed against the
pixel path, not against itself. `o_hfrac` is a nine-stage delay line read
at (2) by the polyphase luminance mux, at (3) by `PolyFetch`'s coefficient
address, at (6) by the sharp-bilinear coefficient and at (7), (8) and (9)
by bilinear and bicubic. The pixel queues those pair with --
`o_hpixq(2 TO 8)`, `o_copyv`, `o_dcptv` -- are fed from the input
registers and keep their own latency, so four more clocks on the divider
means four more stages on the pixel side, or the earliest consumers have
no fraction to read. That is about 420 flops of arithmetic rather than a
fit: four stages of four 24-bit pixels (384) plus `o_copyv`'s and
`o_dcptv`'s shifts and the line-advance counter's own delay for the rest.

**What it buys.** Nothing that binds. At seed 2 the divider path already
clears at +0.170, and at seed 4 it is not in the worst eight at all: the
binding path there is the polyphase phase register at -0.118 with 6.476 ns
of data, which no divider stage touches. So the one change the probe
called "clears by a wide margin" clears a path no fitted tree fails on.
Against the policy it is a rung that removes its own path and leaves the
release where it was, which is the failure mode the ladder demonstrated
twice.

**What would revive it.** A fitted tree where `o_div` is red, or a seed
that loads 0.7 ns or more onto the divider path. Neither exists yet, so
the change stays in this paragraph rather than in the tree, and the next
fit is the one below.

**If it is ever built,** the bench is `check_ascal_stage`, which drives a
frame through the block: its runs today are 1:1 and gapped, where the
divider's quotient never has to be anything but zero. A run at a scaling
factor that moves the fraction every sample is part of the change, not an
extra.

### The seed-4 fit the patch tree already had (2026-12-02)

The cut tree's seed-4 fit finished: 4,181 LABs, 39,457 ALMs, 38,219
registers, `emu` -5.951 / TNS -39,583.643, hold +0.245, `pll_hdmi` -0.118 /
TNS -0.336, rbf 4,033,596 bytes, 1:04:45 of wall clock. Every column is
`nds-hcpt-s4`'s, and the two bitstreams are byte-identical
(`deeff463eb8af2dd3b4d5f06d8c04b98`). `--record` refuses the line for that
reason -- "nds-hcpt-s4 already holds these figures for tree 2467d6e5f1fe
... that is one capture, not two" -- which is the tool doing its job, and
the fit stays out of the ledger.

The tree ids say why. `nds-hcpt-s2`, `nds-hcpt-s4` and `nds-cut-s4` all
fingerprint as `2467d6e5f1fe`, and all three now hold the same `ascal.vhd`:
`o_hcpt_nx` present, `o_vcpt_nx` absent. That is the tree
`docs/line-collector.patch` builds -- the pixel successor with the
vertical one cut -- so the two rows recorded as `nds-hcpt` are the patch
tree's two seeds, +0.170 and -0.118, and the seed-4 number has now been
reproduced from a fresh map of it rather than taken from one fit.

What that corrects is the label, not the figures. The tree carrying both
successor registers exists in `/tmp/patch-all` and has never been fitted:
it has no `output_files` at all. So "the union at seed 4 reads -0.118" is
not what the directory holds, and a tree with both registers was not
measured at either seed. The patch tree is red at the release seed either
way, which is the verdict that decides the release; what changes is that
the ladder's last rung and the cut are one design rather than two, and
the union's price is unknown rather than negative.

The identical bitstream asks a second question: whether cutting a
registered successor changes anything at this seed at all. With
`PHYSICAL_SYNTHESIS_REGISTER_RETIMING` on -- as it is in both fits -- the
fitter may be putting the register back. A fit of `patch-all` at both
seeds is the only way to separate the two, and it is the next fit rather
than another rung.

### The union at both seeds (2026-12-03)

The tree `docs/line-collector.patch` builds carries the pixel counter's
retime and not the vertical one. The round before this one left the union
-- both successors in one tree -- fitted at neither seed, because
`/tmp/patch-all` had no `output_files` at all. Both fits exist now, from
one source tree (`43a128f5f074`):

| | seed 2 | seed 4 |
|---|---|---|
| LABs | 4,150 | 4,165 |
| ALMs | 38,498 | 38,541 |
| registers | 37,840 | 37,800 |
| `emu` setup | -5.414 | -5.811 |
| `pll_hdmi` | -0.014 | -0.060 |
| `pll_hdmi` TNS | -0.064 | -0.060 |
| hold | +0.254 | +0.249 |
| rbf bytes | 4,040,328 | 4,033,368 |

The comparison is single-difference: the cut tree and this one differ by
`o_vcpt_nx` and nothing else, so the deltas belong to that register.
*(Corrected 2026-12-04: this row's tree does not carry the OSD cut, so
"nothing else" holds only if the cut tree did not either; see *The union's
rows are a tree without the cut*, at the end.)*
Against `nds-hcpt-s2` and `nds-hcpt-s4` the union is smaller at both
seeds -- 480 ALMs and 225 registers fewer at seed 2, 916 and 419 fewer at
seed 4, 11 and 16 LABs fewer -- so a register that shortens a carry path
also leaves synthesis less to duplicate. And it moves the domain in
opposite directions: +0.058 at the release seed, -0.118 to -0.060, and
-0.184 at the confirmation seed, +0.170 to -0.014. Neither clears.

Breadth says more than the slack does, and less comfortably. At seed 4
the domain's TNS equals its worst slack, -0.060 and -0.060, so one
endpoint fails. At seed 2 the worst endpoint reads -0.014 and TNS reads
-0.064, and the count is six: five more between -0.007 and -0.012, all
launched from the same flop, `o_h_poly_t.g0[9]`, into six bits of
`o_h_poly_pix.g`. The seed-2 cell is not one path 0.05 short; it is one
register's fanout into six destinations 0.007 short, which is a different
shape of failure -- and the reason the path columns grew a count.

The bitstreams settle what the earlier identical pair could not. Two fits
of the cut tree hash the same (`deeff463eb8af2dd3b4d5f06d8c04b98` at seed
4), which says nothing about retiming. The union reads
`e9535e45a68357015f250073a75e6dd6` at seed 4, and
`0a87b84aad024741fed7a852fea3d83d` at seed 2 against the cut's
`7f4fc4f65182954897cf25e38236081a`. With
`PHYSICAL_SYNTHESIS_REGISTER_RETIMING` on in every one of these fits, the
fitter has not been rebuilding the register that was cut. The sizes are
weak evidence either way -- the cut tree's own two seeds differ by 49,872
bytes -- so the hashes are the evidence: `o_vcpt_nx` changes the netlist,
and the cut is a real cut rather than a comment.

Neither tree clears the release seed, so the ladder still has no ship in
it: `fpga/` stays on the tree it has and the collector work stays in
`docs/line-collector.patch`. What the fit adds is the price of the
vertical successor, +0.058 at seed 4 and -0.184 at seed 2, which is
inside the 0.288 one tree's two seeds already spread. The register is not
the lever the earlier rungs were looking for.

### Which path binds, seed by seed (2026-12-03)

`--paths` has now been run on 26 ledger rows, each writing the worst
`pll_hdmi` path's endpoints, skew and data into `fits.csv`. Twenty of
them start in `ascal`, three in a line-buffer memory read
(`altshift_taps`), three in `osd:hdmi_osd`. Skew runs -0.813 to -0.103,
mean -0.395; data runs 5.745 to 6.821, mean 6.240. The release seed's
binding path is not the median: 6.473 ns of data under 0.119 of skew.

Six trees have a filled row at more than one seed, and in five of them
the block that owns the worst path changes with the seed:

- `7059c744e534`, four seeds, four blocks: `o_b[4]` (-0.495) at seed 1,
  a frame-buffer read (-0.745) at 2, `o_hbcpt[2]` (-0.167) at 4 and
  `o_acpt4[3]` (-0.115) at 5.
- `dca8d3291a78`, seeds 2, 4 and 5: ascal, a frame-buffer read and
  `osd_de[2]`, with `pll_hdmi` spanning 0.564 across the three.
- `5a829423667b` and `43a128f5f074` both swap an ascal path at seed 2
  for an OSD one at seed 4.
- `2467d6e5f1fe` swaps the divider (`o_div[0][20]`) at seed 2 for the
  polyphase phase register at seed 4.

The exception is `3a2a3598c125`, ascal at both seeds but never the same
endpoint. So the previous round's reading -- that the binding path had
left `ascal` for the framework OSD -- holds at seed 4 and not at seed 2,
where the same tree's worst path is `o_h_poly_t.g0[9]` into
`o_h_poly_pix.g[4]` with 0.801 of skew. A block name taken from one fit
is a property of that seed.

Skew does not go away: all 26 paths carry it, and the three largest sit
on rows that are nearly failing -- `nds-union-s2` 0.801 at -0.014 and
`nds-cepipe-s2` 0.745 at -0.032, second and third of the twenty failing
rows, and `nds-ena` 0.813 at -0.097, eighth. The tightest of all is
`nds-psx` at -0.009 with 0.124. `nds-ena`'s path is 5.816 ns of data, so
by arithmetic it clears by about 0.7 ns if that skew came off, which is
more than any register moved the release seed's worst path -- 0.058 at
most, though the union's vertical successor moved its seed-2 cell by
0.184. At the release seed the binding path is data-bound instead (6.473
ns under 0.119 of skew), so a cut that works at one seed is not the
other's.

### Where the 0.8 ns of skew comes from (2026-12-03)

`nds-ena`'s worst path carries -0.813 of clock skew against 5.816 of data,
more skew than any other filled row, so it was worth asking where it comes
from. A full-path `report_timing` on the fit says it in one table: the
skew is the global clock's delivery to the two endpoints, and nothing else.

Both endpoints are on one clock. The path is
`ascal:ascal|o_v_poly_t.b1[15]` into `ascal:ascal|o_v_poly_pix.b[2]`, one
logic level, from a flop in `DSP_X32_Y79_N0` to one in `FF_X24_Y75_N26`.
Their clocks leave the same PLL, the same output counter and the same
`CLKCTRL_G7` buffer (fanout 3450), and then diverge for the last hop: the
launch side pays 2.327 ns of interconnect and 0.892 of cell delay to reach
the DSP's clock pin, the latch side 1.914 and 0.492 to reach the flop's.
3.219 against 2.406 is the whole -0.813.

The shared half is not what is left over. Launch and latch paths differ by
1.779 ns upstream of the split -- the same reference clock, PLL and buffer
modelled twice with the two edges' derating -- and 0.966 of that comes
back as clock pessimism removal, which leaves exactly the 0.813 of the two
branches.

**What it means for the next cut.** This is not two clock networks, not a
CDC and not the divider; it is where the fitter put the endpoint. Remove
the skew and the path clears by 0.716 (6.732 relationship, 5.816 data,
0.200 uncertainty); no register tried so far moved any path by more than
0.058. So a fit that places `o_v_poly_pix.b[2]` nearer the DSP column, or
a cut that keeps the flop out of a far column, is worth more than another
stage -- and neither is a code change that can be promised without a fit.

**What the data side is.** The same table shows why the path is long
anyway: `o_v_poly_t.b1[15]` leaves the DSP, crosses 1.541 ns of routing
to `LABCELL_X31_Y75_N21`, runs `Add235`'s carry through eight labs
(0.971 then seven hops of 0.045 to 0.057), crosses another 1.045 ns to the
destination, and lands on that flop's `sclr` -- an asynchronous clear, not
`d`. Two long interconnects and a carry chain on one clock: the skew sets
the total, and the structure sets the data.

### What the OSD path is made of (2026-12-03)

The release seed's binding path is `osd:hdmi_osd|h_cnt[15]~DUPLICATE` into
`osd:hdmi_osd|osd_hcnt2[5]`, and it is one of four OSD paths inside the
worst hundred: the other three read +0.168 (`h_cnt[15]~DUPLICATE` into
`osd_hcnt2[8]`), +0.161 (`h_cnt[14]`) and +0.218 (`h_cnt[10]`). No other
block appears above +0.015: the four worst `ascal` paths, `o_vacpt[3]`
into `o_vpixq_pre[2]`'s pixel bits, sit at +0.015 to +0.023.

Its full path is six logic levels and no routing surprise: 6.473 ns of
data, 3.592 of it interconnect and 2.881 cell, with 0.119 of skew. The
chain is `h_cnt[15]` into `Equal10~1` (a resynthesised comparator), then
`Equal10~11` with a fanout of 46 -- 0.562 of cell delay and 0.208 of route
on that one LUT -- then three stages of `osd_hcnt2`'s incrementer,
`osd_hcnt2[7]~5`, `~6` and `~7`, into the flop's `d`.

`fpga/sys/osd.v` says why they are in one cycle:

    if(~&osd_hcnt2) osd_hcnt2 <= osd_hcnt2 + 1'd1;
    if (h_cnt == h_osd_start) begin
        ...
        osd_hcnt2 <= 0;
        ...

The compare selects the incrementer's input, so the comparator's whole
cone and the carry chain share the clock. The cut is the one ascal
already uses twice: register the compare and let the incrementer read the
flop, `osd_start_now <= (h_cnt == h_osd_start)`. Two things go with it and
neither is free. The compare has to be against `h_osd_start - 1`, because
`h_cnt` advances with the register, and `osd_de[0]` is a pixel enable with
a fixed downstream latency, so the one-clock delay has to be taken out
there or the OSD starts a pixel late.

By arithmetic the split clears the domain: 6.413 allowed against 6.473
with six levels to divide, so each side lands near 3 ns. That is
arithmetic; the file is framework code (`fpga/sys/osd.v`), not a tree the
patch builds, so it is a change for `docs/line-collector.patch` and a
bench run, not a claim.


### How many endpoints a domain misses by (2026-12-03)

`--paths` now writes a fifth column, `path_count`: the distinct
destination nodes with negative slack among the paths its report asked
for. It is filled at `--depth 100` on 26 rows, and it reconciles with the
fit's own timing summary on all 27 staged directories it ran on -- summing
each counted endpoint's worst slack reproduces `pll_hdmi` TNS to within
3 ps. One of those directories, `nds-sh`, reproduces no distinct ledger
row, which is why 27 directories carry the check and 26 rows carry the
column. Each row records the depth beside the count, so a 1 from a
one-path report can be told from a one-endpoint measurement.

Six of the 26 rows miss on no endpoint, six on exactly one and
fourteen on more:

| endpoints | rows |
|---|---|
| 0 | 6 |
| 1 | 6 |
| 4 to 9 | 7 |
| 10 to 16 | 4 |
| 24 to 27 | 3 |

The widest are `nds-smwb` (27 endpoints under `pll_hdmi` -0.389) and
`nds-pev-s4` (26 under -0.127). The release seed is the narrowest kind of
failure -- one endpoint, -0.060 -- while trees whose TNS reads similar are
spread over tens of endpoints at a few picoseconds each.

That is what the column is for. `TNS / worst slack` is the cheap proxy and
it undercounts: on `nds-union-s2` it reads two (-0.064 over a worst
-0.014) against the six that are there. The two are different jobs -- a
tree whose margin is one path is a candidate for a register, and a tree
whose margin is 27 paths at 5 to 15 ps each is not -- and until this
column the ledger could not tell them apart.

### The OSD compare, registered (2026-12-03)

The cut the probe above proposed is built and fitted at the release seed.
`fpga/sys/osd.v` grows `h_osd_start_m1`, loaded beside `h_osd_start`,
registers `osd_start <= (h_cnt == h_osd_start_m1)`, and gates the
line-start branch on that flop instead of on the compare itself.
Comparing against one less keeps the pixel alignment: at cycle N the flop
holds `h_cnt(N-1) == start-1`, which is `h_cnt(N) == start` because
`h_cnt` advances by one per `ce_pix`, so `osd_de[0]` still rises on the
same pixel.

Tree `a800a794a79f`, seed 4: 4,185 LABs, 39,841 ALMs, 38,484 registers,
`emu` -5.826, `pll_hdmi` **+0.186** with TNS 0.000, rbf 4,014,616 bytes,
48:47 of wall clock. The tree without the hunk (`43a128f5f074`) read
-0.060 with one failing endpoint, and the two directories say it is the
same design apart from that hunk: `rtl/` and the other two `sys` files
are identical. It was fitted at `NUM_PARALLEL_PROCESSORS ALL` and this
one at four, so the 0.246 between them is the hunk plus whatever the
processor count is worth, and the processor count is the confound this
section is about. What is the hunk's on its own is the failing
endpoint: `--paths --depth 100` counts zero here, and the worst path is
ascal again -- `o_acpt4[3]` into `o_shift[107]`, 6.233 ns of data under
0.113 of skew.

**What it costs.** 1,300 ALMs (38,541 to 39,841) and 684 registers
(37,800 to 38,484) for one registered compare and a 22-bit subtract that
runs once a line. That is the fit rearranging a cone it can no longer
share across the two halves, not the two flops -- and like the slack it
is measured against a fit at another processor count, so it is the
price of the hunk on this host's setting, not the hunk's price.

**Why it is not a release-shaped pair.** This fit ran with
`NUM_PARALLEL_PROCESSORS 4`, and that `ALL` is not available is measured
rather than asserted: four attempts have been made on this tree, two on
2026-12-03 and two more at 3.9 GB free, and the guard killed every one
of them in analysis, before the fitter started -- 283, 268, 217 and
280 MB free. Commit headroom was never the limit (14.0 GB at the last
kill), so what `ALL` needs is physical memory the rest of the desktop is
holding. The pair stays a pair at four processors, and `fits.csv` now
carries a column that says so.

**What the bench says now.** The alignment argument above was arithmetic
on a counter; it has a trace behind it now. `tb/tb_osd_align.sv`, run by
`tools/check_osd_align.py`, loads a menu of ones, drives frames, and
prints per output line how many pixels the OSD covered and the column it
started on. The tree's file and the patched one draw the same 421 lines
at 512 and at 640 active pixels, 256 pixels on every drawn line, and the
edge follows the scaler's arithmetic: 128 more pixels move it from 129
to 193, which is the 64 `((dsp_width - osd_w) >> 1) - 2` asks for. Two
wrong cuts -- the compare a pixel late and a pixel early -- are built the
same way and both differ from the tree's trace, so agreeing with it is
not something every variant does.

The drawn edge is 129 where the formula names 125: the output pipeline
adds a constant of its own, and the bench asserts what it can justify --
256 pixels, one column on every line, and the 64 a wider line moves it --
rather than that constant. The bench also carries a finding the module
hides: `osd_en` and `f1` have no reset, so both are X in simulation and
no frame lights a pixel until a disable command has been sent, which is
why the checker applies the same power-up rewrite to every variant it
builds.

### The ellipse suite, both geometries (2026-12-03)

`check_ascal_stage` reads `docs/ladder.patch` and builds the stage from it,
so its runs are the patch tree's; it read `line-collector.patch` until that
patch was retired on 2026-12-04. The cross product had been
partly run -- the two hard muxes read 294 and 380 distinct samples -- and
the rest has now run: `--video nearest,bilinear,sharp,bicubic` at
`--modes plain,gapped`, with `--control`, once per geometry because
`--geometry` takes one value.

Both pass, twelve checks each: eight interpolator-and-clock combinations
and four controls, the shifted picture and the border one pixel out, at
both clocks. The up/plain figures reproduce the earlier pair exactly
(sharp 294, bicubic 380, nearest 59), which is what says this is the same
stage the earlier claim was about, and the rest of the table is new:
bilinear 403 up and 212 down, sharp 216 and bicubic 211 on the shrink
geometry, and every gapped variant above its plain one by a handful of
samples.

### The placement lever, and what this machine will host (2026-12-03)

The OSD compare closes the union tree, which leaves the ena tree as the
one that has to close by placement: `nds-ena` at seed 4 is `pll_hdmi`
-0.097 with its worst path on `ascal`'s interpolator output. Two
placement levers were tried on it and neither produced a measurement.

**A LogicLock region is not available.** The licence warning above is the
reason -- the fitter removes every region it is given -- and the three
attempts to write one here failed before reaching that point:
`quartus_sh -t` answered `Error (125018): Entity name missing or not
required` for `-to ascal|o_v_poly_pix`, `Error (125022): Section
identifier missing or not required` for `-entity ascal`, and eight errors
in one second for `-to ascal -section_id ascal_ll`. Correcting the
arguments would not have bought anything either: the target is one signal
inside one entity, and `Warning (292013)` says regions are a subscription
feature on this install.

**Placement effort 10 has no result.** The ena row is recorded at effort
8.0; raising the multiplier to 10 took four attempts and none reached a
timing report. One was killed by an agent restart partway through the
fitter; the other three by `bench_guard`, at 265 MB free with four
workers, then at 291 MB twelve seconds in and 297 MB forty-four seconds
in at two workers, every one of them against the same 300 MB floor. The
host is what fails these: free memory on this 8 GB machine swings from
1.2 GB to under 300 MB and back within
minutes, so a fit started at the wrong moment is killed before the
fitter reports anything. Four kills and no report leave the effort
question open, and the section records that instead of a partial figure.
The next attempt belongs in a window the machine is quiet in, with the
same guard and its floor left where it is.

**The lever is weak on this tree's own evidence.** *Effort is not a knob;
seeds are* in README.md rests on one tree fitted at 10 and 12: the same
3,707,004-byte bitstream and the same slacks. So an afternoon spent on
0.5 more of a multiplier the fitter already ran at 8.0 is an afternoon
not spent on the seed-2 fit the policy asks for, and the next placement
attempt should answer a question the record has not already answered.

### The OSD cut at seed 2: a pair (2026-12-03)

The seed policy asks the same tree at seed 2, and the tree that carries the
registered compare answers it. `nds-osd-s2` is tree `a800a794a79f`, the one
seed 4 was fitted from: 4,188 LABs, 39,776 ALMs, 38,424 registers, `emu`
-5.710, `pll_hdmi` **+0.145** with TNS 0.000, rbf 4,062,140 bytes. The tree
is green at both seeds -- +0.186 at 4 and +0.145 at 2 -- which is the first
tree in this ledger to meet the rule, and it misses at neither seed: the
worst path is the same one in both fits, `ascal`'s `o_acpt4[3]` into
`o_shift[107]`, 6.233 ns of data under 0.113 of skew, with no failing
endpoint in the hundred paths either report asked for.

**What the pair is a pair of.** Not the four patches, which is what this
document said until the build directories were read against `HEAD`.
`rtl/` is byte for byte `HEAD`'s in both fitted trees, so `wbank-bram`
is not in them; applying that patch to `HEAD` changes 151 lines of
`renderer_2d.sv`. `precise-snoop.patch` no longer applies at all:
`70689a7` shipped the exact snoop drop on 2026-11-25 in a later form.
`line-collector.patch` is the closest, and is the pre-`nx` variant --
its ascal writes `(o_vcpt_pre3+1)` inline where the fit reads
`o_vcpt_nx` -- and it adds 186 lines to `NDS.sv`, `main_bus.sv` and
`mem_arbiter.sv` that the fit does not have.

What the trees do carry is three files of rungs this document already
prices: `sys/ascal.vhd` with the counter successors, the border split
and the output stage, `sys/sys_top.v` with `scaler_out2` and the four
OSD input registers, and `sys/osd.v` with the cut. Of the four patches
only `osd-cut.patch` describes the fitted design, and it is the only
one that applies to `HEAD` cleanly. So the green pair is a measurement
of the ladder, not of a tree anyone can check out, and it says nothing
about the union of patches the earlier text named.

**What a shippable candidate would take.** Not this tree: its design
existed in three build directories and nowhere in the repository, which is
why 2026-12-04 put it in `docs/ladder.patch` (*The ladder, saved*, below),
and a row whose tree cannot be rebuilt is not evidence a release can use. The
part of it with a patch, a bench and a clean application is the OSD cut,
so the candidate is `HEAD` plus `docs/osd-cut.patch` at seeds 4 and 2,
four processors. Whether it closes is not known, and the ledger is
against it: `HEAD` at seed 2 fails twelve endpoints and its worst path
starts in `ascal`'s polyphase register, not in the OSD, so the cut
removes one of the twelve. Which tree to spend two fits on is the
decision this leaves.

### The thin path counts, re-asked (2026-12-03)

Twenty-eight ledger rows carry a `path_count`, and `path_depth` was
backfilled with 100 for the rows written before the column existed, so a
count could have been a floor that nothing on the row showed. They have been
re-read instead of argued about: for the twenty-three whose build directory
is still on disk, every report holds a hundred paths and the
distinct-destination count matches the ledger exactly -- so none of them was
thin, and none needs a second ask at a deeper setting.

The other five -- `nds-adap`, `nds-c4-s4`, `nds-cap32-s4`, `nds-col-s4`,
`nds-fairw-s4` -- have lost their build directories to a later fit or a
rename, and for those the depth column is the backfill rather than what the
run asked. Their counts stand as recorded and cannot be re-checked without
re-fitting their trees, which is the honest state of the column: twenty-three
verified, five unverifiable.
### The ladder, saved, and two patches retired (2026-12-04)

**Update (2026-12-24).** The shipped `ascal.vhd` now contains the border
split and registered wrap compares (`o_htotal_m1`, `o_vtotal_m1`), and it
no longer has the counter-successor registers. `docs/ladder.patch` lost
its `o_hcpt_nx`/`o_vcpt_nx` and border-split hunks to match. The patch
applies to the current `ascal.vhd` for the output-stage checks, but it no
longer rebuilds `a800a794a79f`. The paragraphs below record the
2026-12-04 state.

The green pair's design existed only in two build directories, which made
it a measurement of a tree nobody could check out. It was then
`docs/ladder.patch`: `HEAD` plus the four files the two fits actually
built, and nothing else.

    fpga/NDS.qsf        NUM_PARALLEL_PROCESSORS ALL -> 4
    fpga/sys/ascal.vhd  o_ce2, the counter successors, the border split
                        and the output stage (90 lines changed)
    fpga/sys/sys_top.v  scaler_out2, the o_ce2 port and the four OSD
                        input registers (25 lines changed)
    fpga/sys/osd.v      the registered compare (6 lines changed)

`rtl/`, `NDS.sdc`, `NDS.sv` and `files.qip` are `HEAD`'s in both fitted
trees and stay out of the patch, so it is the ladder and not a
re-import of the tree. Applied to `HEAD` it rebuilds tree
`a800a794a79f`, the id both `nds-osd-s4` and `nds-osd-s2` carry --
checked by fingerprint, not by eye. It sets four processors because the
fingerprint counts the processor count: the same design at `ALL` is a
different tree, and the pair's rows are evidence only for the tree they
were fitted from. The release setting stays `ALL`.

Two patches are gone. `docs/line-collector.patch` was the pre-`nx`
variant and did not rebuild the row it was named for: its ascal wrote
`(o_vcpt_pre3+1)` inline where the fits read `o_vcpt_nx`, and its
`NDS.sv`, `main_bus.sv` and `mem_arbiter.sv` hunks (188 changed
lines) are
not in the fitted tree at all. What it was kept for, `check_ascal_stage`
building ascal's output stage out of a patch, is now `ladder.patch`: the
tool reads it and passes on the same trace (`--modes plain --video
nearest`, 2000 ticks, 59 distinct samples). `docs/precise-snoop.patch`
has not applied since `70689a7` shipped the exact snoop drop in the form
the tag array has; it described a header that no longer exists and no
tool read it. Entries above that name either patch are the record of
those days, not instructions for this tree. `docs/osd-cut.patch`
remains: it is the one rung this pair's `HEAD`+cut candidate applies.
`docs/wbank-bram.patch` was retired on 2026-12-05 and is not in these
trees.

**The pair is reproducible, and still not release-shaped.** The pair's
rows were fitted at four processors and the release setting is `ALL`, so
`--check-shipped` refuses them on the processor count whatever their
slack. That is not a paperwork problem: `ALL` has been attempted four
times on this host on two trees and the guard killed every one in
analysis, and the `HEAD`+cut candidate's own attempts are recorded
below. Reproducing the tree makes the rows usable evidence about the
ladder; it does not make them a release row.
### HEAD plus the OSD cut: the cut alone does not close (2026-12-04)

`docs/ladder.patch` says what the green pair's tree is, and one rung in
it was the OSD cut, so the question was whether `HEAD` plus that patch
closes on its own. It does not, at either seed, at the four processors
the pair was fitted at.

| `HEAD` + `docs/osd-cut.patch`, procs 4 | LABs | ALMs | regs | `emu` setup | hold | `pll_hdmi` | endpoints | rbf |
|---|---|---|---|---|---|---|---|---|
| `nds-headcut-s4` | 4,163 | 39,054 | 37,770 | -5.518 | +0.250 | **-0.187** | 10 | 4,057,048 |
| `nds-headcut-s2` | 4,166 | 39,113 | 37,843 | -5.264 | +0.185 | **-0.114** | 2 | 4,072,388 |

Both are tree `7aee773a01cc`, fitted without a kill; the guard's lowest
reading was 329 MB and 425 MB free. `pll_hdmi` TNS is -1.652 at seed 4
and -0.217 at seed 2, and the `endpoints` column counts failing
endpoints in the hundred paths each report was asked for.

**What failed.** At seed 2 the four negative paths are `ascal`'s
`o_vcpt_pre2[0]` and `o_vcpt_pre2[3]` into `o_state.sDISP` and
`o_state.sREAD`, -0.114 at worst, and no shadowmask path appears: the
cut cleared the `sm_de2` endpoint it was aimed at at this seed. At seed
4 it did not. Twenty-seven of the hundred paths are negative, ten
endpoints, and one of them is the same shift-tap RAM output, `sm_de2`
into `osd|osd_en[1]`, at -0.126. The other nine are ascal's polyphase
registers: eight `o_h_poly_pix` bits off `o_h_poly_t.b0[11]` and
`b0[16]`, and `o_vpixq_pre[3].b[6]` off `o_vacpt[7]`, -0.187 at worst.
That seed-4 failure into the OSD is the one the ladder's `sys_top.v`
rung -- the four input registers -- exists for, and this tree does not
have it.

**What it prices.** The ladder's rows at the same processor count are
+0.186 and +0.145, and the trees differ only in `sys/ascal.vhd` and
`sys/sys_top.v`, the cut being in both. So the rungs in those two files
are worth 0.373 and 0.259 ns and cost 787 and 663 ALMs. Neither figure
is resolved: the ledger's seed spread is 0.564 ns, and two fits of two
different trees are not a paired measurement. What is resolved is the
sign of the whole -- the ladder is green at both seeds, this tree is red
at both, and the seed-4 report names the `sys_top` rung's own endpoint
among its ten.

**So the candidate is the ladder.** `HEAD` + `docs/osd-cut.patch` was
worth two fits because it was the only candidate the repository could
rebuild; the fits say it does not close, and the ladder -- which did,
at both seeds -- was then `docs/ladder.patch` and rebuilt from `HEAD`.
The current patch has moved on with the strict tree (see *The ladder,
saved*).
Its blocker is the processor count rather than the slack: the release
setting is `ALL`, the pair is at four, and `ALL` has been killed by the
guard four times.

### The control: `HEAD` at four processors (2026-12-04)

Every row this round compares against the ladder, and none of them had
`HEAD` itself fitted at the four processors the pair uses. Two fits close
that gap.

| `HEAD`, procs 4 | LABs | ALMs | regs | `emu` setup | hold | `pll_hdmi` | endpoints | rbf |
|---|---|---|---|---|---|---|---|---|
| `nds-headctl-s4` | 4,191 | 40,283 | 38,144 | -5.300 | +0.244 | +0.038 | 0 | 4,037,796 |
| `nds-headctl-s2` | 4,191 | 40,325 | 38,185 | -4.969 | +0.251 | **-0.526** | 12 | 4,079,660 |

Both are tree `5d080f83b5de`, and both finished without a kill: 66:06 and
73:22 elapsed, peak 4.6 GB. The seed-2 worst path is `ascal`'s
`o_poly_phase1.t1[0]` into `o_h_poly_phase.t1[0]`, 6.606 ns of data under
0.452 of skew, with twelve failing endpoints in the hundred paths that
report asked for.

**The count does not move the fit.** Both rows match `nds-hdr-s4` and
`nds-ship-s2` in every column -- LABs, ALMs, registers, `emu` setup, TNS,
hold, worst path, skew, data, endpoint count and the rbf bytes -- and the
only difference is the tree id, which carries the processor count.
`--record` refused them as a duplicate capture and they were written with
`--allow-duplicate`, which is the right shape for the finding: the two
builds are not one tree, but they are one fit. `ALL` and four differ in
how long the flow takes and in whether this host survives it, not in what
the fitter produces.

**What that prices.** With `HEAD` measured at both seeds, every rung has
a base at the same processor count:

| `pll_hdmi` | seed 4 | seed 2 |
|---|---|---|
| `HEAD` | +0.038 | -0.526 |
| `HEAD` + `docs/osd-cut.patch` | -0.187 | -0.114 |
| the ladder (`docs/ladder.patch`) | +0.186 | +0.145 |

The cut alone moves the release seed the wrong way, 0.038 to -0.187, and
the confirmation seed the right way, -0.526 to -0.114 -- still red, so it
is a partial fix rather than a fix. The ladder is green at both. Against
`HEAD` the ladder is worth +0.148 at seed 4 and +0.671 at seed 2: the
first is inside the 0.564 ns the ledger calls resolution and is not a
claim, the second is larger than it and is.

**What it leaves.** The release tree's red confirmation is not a
four-processor artifact -- it reproduces byte for byte at four -- so the
exception `--check-shipped` prints is the design's, and what the ladder
buys is a seed-2 fix. At the release seed the ladder is 0.148 better and
unresolved.

### Splitting the ladder: the enable pays, the parts do not add (2026-12-04)

`docs/ladder.patch` is three files, and the pair's +0.373 and +0.259 is one
number for all of them. With `HEAD` measured at the same count, four more
fits split it: three at seed 4, one of those confirmed at seed 2.

**The enable first.** `ascal`'s output stage cannot build without
`o_ce2`, and that port is the `sys_top` rung -- `scaler_out2`, a second
register carrying the same enable. A tree that ties `o_ce2` to `o_ce`
inside `ascal` therefore measures the stage with one enable net rather
than the rung the ladder has, which is the cheapest way to see what that
rung is worth.

| tree, procs 4 | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | endpoints | rbf |
|---|---|---|---|---|---|---|---|---|
| `HEAD` | 4 | 4,191 | 40,283 | 38,144 | -5.300 | +0.038 | 0 | 4,037,796 |
| `HEAD` | 2 | 4,191 | 40,325 | 38,185 | -4.969 | -0.526 | 12 | 4,079,660 |
| ascal, one enable | 4 | 4,185 | 40,552 | 38,369 | -5.531 | **-0.398** | 45 | 4,051,324 |
| ascal + the enable | 4 | 4,169 | 39,361 | 37,990 | -6.157 | **+0.139** | 0 | 3,992,032 |
| ascal + the enable | 2 | 4,171 | 39,217 | 38,072 | -5.350 | **+0.169** | 0 | 4,057,128 |
| the ladder | 4 | 4,185 | 39,841 | 38,484 | -5.826 | +0.186 | 0 | 4,014,616 |
| the ladder | 2 | 4,188 | 39,776 | 38,424 | -5.710 | +0.145 | 0 | 4,062,140 |
| `HEAD` + the cut | 4 | 4,163 | 39,054 | 37,770 | -5.518 | -0.187 | 10 | 4,057,048 |
| `HEAD` + the cut | 2 | 4,166 | 39,113 | 37,843 | -5.264 | -0.114 | 2 | 4,072,388 |

The ascal trees are `nds-ascal-s4` (tree `572a707c516c`, 52:34),
`nds-ascaldup-s4` and `nds-ascaldup-s2` (tree `dc62553cb275`, 52:34 and
49:28). The one-enable tree has no confirmation: it exists to price the
tie, not to be a candidate, so its row is seed 4 only and nothing below
rests on it alone.

**What the enable buys.** Two trees at seed 4 differ only in whether the
second process's enable comes from its own register: one net reads -0.398
with 45 failing endpoints, two read +0.139 with none. That 0.537 ns is
just under the 0.564 the ledger calls resolution, so its size is a
direction rather than a number; what is not in doubt is which side of
zero each tree is on, and that the failing endpoints go from 45 to none.

**A green pair that is not the ladder.** ascal plus the enable reads
+0.139 at seed 4 and +0.169 at seed 2 with no failing endpoint in either
report, at 4,169 LABs against `HEAD`'s 4,191. It meets the pair without
`docs/osd-cut.patch` and without the OSD input registers. It also loses
0.86 and 0.38 ns of `emu` setup at the two seeds, which is the part of
the ladder's bill this rung does not pay. What it does not say is whether
the overlay still lands on the same pixel: `osd.v`'s registered compare
is the rung that argues it does, and `check_osd_align` has not been run
on this tree.

**The parts do not add.** At seed 4 the two measured deltas against
`HEAD` -- ascal plus the enable at +0.101, the cut alone at -0.225 -- sum
to -0.124, and the ladder reads +0.148. At seed 2 they sum to +1.107
against the ladder's +0.671. The remainder is +0.272 at one seed and
-0.436 at the other: the OSD input registers and the placement they
change, which is the fitter's business rather than the rungs'. It is also
why none of the four rows above is added to the ladder's price, and why
the ladder stays the only one of them that is a measurement of the
ladder.

**Where that leaves the pair.** The ladder was still the tree to keep: it
was green at both seeds, and `docs/ladder.patch` rebuilt it from `HEAD`.
The current patch no longer rebuilds that tree (see *The ladder, saved*).
The split adds that its seed-2 fix is mostly ascal's stage with the
enable duplicate -- +0.695 over `HEAD` at that seed, against the ladder's
+0.671 -- and that the OSD rungs are not needed for the pair, only for
what the overlay does with the extra clock.

### The enable tree's patch, and the OSD bench's blind spot (2026-12-04)

`docs/enable-dup.patch` is `HEAD` to tree `dc62553cb275` -- the pair that
reads +0.139 and +0.169 -- and it is three files, with no `rtl/` in it:

    fpga/NDS.qsf        NUM_PARALLEL_PROCESSORS ALL -> 4
    fpga/sys/ascal.vhd  the same ascal hunks the ladder has (90 lines)
    fpga/sys/sys_top.v  scaler_out2 and .o_ce2 (3 lines)

`sys/osd.v` is `HEAD`'s in that tree and stays out of the patch. Applied
to `HEAD` it rebuilds `dc62553cb275`, checked by fingerprint, and the
three files match the fitted directory byte for byte once line endings
are normalised. `check_ascal_stage` still reads `ladder.patch`: the ascal
bytes are the same in both patches, so the bench's tree does not move.

**The OSD bench passes, for a reason worth writing down.**
`check_osd_align` builds `osd.v` two ways and compares the traces, and
this tree's `osd.v` *is* `HEAD`'s, so the bench's `head` variant is this
tree's OSD: 64 drawn lines out of 421 printed, edge 129 at 512 wide and
193 at 640, both
wrong cuts rejected. What it cannot say is whether the overlay and the
video still share a pixel once ascal delays one of them, because it
drives `osd` on its own. The argument that they do is
`check_ascal_stage`'s: `de hs vs vbl brd r g b` shift by exactly one
enabled clock together, so the sync the OSD counts from moves with the
data it overlays. That was a bench for each half and an argument for the
pair, not a bench of the combination; *A one-clock-late stream* is the
bench.

### Pricing the OSD input registers: they need the cut (2026-12-04)

The four registers in `sys_top` and the `osd.v` compare landed together, so
the ladder's green pair priced them together. Two fits separate them: the
ladder with `osd.v` put back to `HEAD`'s -- successors, the duplicated
enable and the four input registers, no cut -- is tree `0da152a467c2`,
`nds-regl-s4` and `nds-regl-s2` (51:15 and 48:46).

| procs 4 | seed | LABs | ALMs | regs | `emu` setup | `pll_hdmi` | endpoints | worst path |
|---|---|---|---|---|---|---|---|---|
| ascal + the enable | 4 | 4,169 | 39,361 | 37,990 | -6.157 | +0.139 | 0 | `osd` `h_cnt` -> `osd_de` |
| ascal + the enable | 2 | 4,171 | 39,217 | 38,072 | -5.350 | +0.169 | 0 | ascal `o_line0` -> `o_vpix_inner` |
| the four registers | 4 | 4,165 | 38,541 | 37,800 | -5.811 | **-0.060** | 1 | `osd` `h_cnt[15]` -> `osd_hcnt2[5]` |
| the four registers | 2 | 4,150 | 38,498 | 37,840 | -5.414 | **-0.014** | 6 | ascal `o_h_poly_t.g0[9]` -> `o_h_poly_pix.g[4]` |
| the registers and the cut | 4 | 4,185 | 39,841 | 38,484 | -5.826 | +0.186 | 0 | ascal `o_acpt4[3]` -> `o_shift[107]` |
| the registers and the cut | 2 | 4,188 | 39,776 | 38,424 | -5.710 | +0.145 | 0 | ascal `o_acpt4[3]` -> `o_shift[107]` |

**The registers alone do not pay.** Against ascal plus the enable they are
0.199 and 0.183 ns worse at the two seeds, and at the release seed the
failing endpoint moves into the OSD it was meant to help: `h_cnt[15]` into
`osd_hcnt2[5]`, one path, -0.060. The cut takes both back to zero endpoints
and 0.246 and 0.159 ns better than the registers without it. So the two
rungs are one change: the registers move the OSD's own mux path into
trouble, and the compare is what keeps it out -- which is what the comment
in the patch said when it was written, now measured at both seeds.

**And the ladder's margin over the cheapest green tree is not resolved.**
ascal plus the enable is green at both seeds; the ladder is +0.047 better at
seed 4 and 0.024 worse at seed 2, both inside the 0.564 spread. What the
ladder buys for that is the alignment arithmetic written down (`h_osd_start
- 1`) rather than argued, and a tree whose every source is in the
repository.

To rebuild that tree: apply the 2026-12-04 `docs/ladder.patch`, then
`git show HEAD:fpga/sys/osd.v` over `sys/osd.v`. The current patch no
longer rebuilds it (see *The ladder, saved*).

### The union's rows are a tree without the cut (2026-12-04)

`--record` refused `nds-regl-s4` as a duplicate of `nds-union-s4`, and the
two rows matched in every column, worst path included; seed 2 did the
same. Two trees that differ only in the processor count fit identically
-- the HEAD control earlier this round showed it to the byte -- so the
union's tree and this one share a design. This one is known: the ladder
with `sys/osd.v` restored from `HEAD`, its map report naming `osd_din_r`
and nothing named `h_osd_start_m1`. Of the trees still on disk, only
`nds-head-s2`, `nds-head-s4b`, `nds-osd-s2` and `nds-osd-s4` carry the
cut. So the union's rows are a measurement of the counter successors plus
the four OSD input registers, without the compare, at both seeds.

That falsifies one sentence in *The union at both seeds*: the union and
the tree it was compared with do not differ by `o_vcpt_nx` and nothing
else, unless that tree was also missing the cut. Which tree it was is no
longer checkable -- the directory is gone -- so the vertical successor's
price, +0.058 at seed 4 and -0.184 at seed 2, keeps its figures and loses
its claim.

What that costs, and what it does not. The figures are real measurements
of the design described above, and the ledger keeps them under the label
they were recorded with. The arithmetic in *Splitting the ladder* and
*Pricing the OSD input registers* does not use them: every tree there is
rebuilt from the repository -- `ladder.patch` and `enable-dup.patch` for
the ladder and the enable tree, `osd-cut.patch` for the cut, `HEAD` for
the base.

### A one-clock-late stream leaves the overlay where it was (2026-12-05)

`check_osd_align` compared two OSD sources and nothing else, so it could
not say what the ladder's output stage does to the pair: ascal delays
`de`, `hs`, `vs` and the data by one enabled clock, and the OSD counts
from that sync. The bench now runs its `head` tree a second time with a
register on all four inputs (`tb_osd_align`'s `DELAY`) and compares, per
line, what the overlay covered.

It covers the same 64 drawn lines at 129..384, out of 421 printed rows,
as the undelayed run. The comparison is on `(osd, first, last)` and not
on the whole row: where the overlay drew is the claim, and how many
clocks the harness counted to say so is not.

An equal trace is only evidence if the run was late, so the bench prints
the `clk_video` index of its first `de_out` rise and the checker requires
the delayed one to be one clock later, 18305 against 18306. Without that
witness the claim would hold for a `DELAY` that did nothing.

The control is not a skewed input, and the reason is worth keeping. One
register on `de` alone changes nothing either, because the module resets
`h_cnt` on the rising edge of `de_in`: a late line window is the same
thing to it as a wholly late stream. What the bench can see is a
one-pixel error, so the control is the same two wrong cuts behind the
same delay. Both are still rejected, one pixel late and one pixel early,
so the equal trace above is a measurement and not a tautology.

What it said nothing about is the picture under the overlay: every run
drives video in at zero, so the composite it measures is the overlay
alone. The bench drives a bar of white on black now and checks what the
module makes of it (*The overlay is drawn over the picture, not over
zero*); a moving picture is still `check_ascal_stage`'s trace, since this
bench holds it still.

### The ladder is the tree to ship, and its patch proves it (2026-12-05)

Two trees are green at both seeds. The ladder is 4,185 and 4,188 LABs at
+0.186 and +0.145; ascal plus the duplicated enable is 4,169 and 4,171
at +0.139 and +0.169. Neither is resolved against the other: 0.047 and
0.024 ns, both under the 0.564 spread, and the 16 LABs the enable tree
saves is not a claim about the release setting either. `emu` setup does
not separate them: -5.826 and -5.710 for the ladder against -6.157 and
-5.350 for the enable tree, 0.331 worse at seed 4 and 0.360 better at
seed 2, both inside the spread.

What decides it is reproducibility, and today's check is a fingerprint.
`patch -p2 < docs/ladder.patch` on a clean `HEAD` copy with
`NUM_PARALLEL_PROCESSORS 4` rebuilt tree `a800a794a79f`, the tree both
green rows were fitted from, to the hash; the current patch has moved on
with the strict tree and no longer rebuilds it (see *The ladder, saved*).
The enable tree rebuilds
`dc62553cb275` from `enable-dup.patch` the same way, so both are
checkable from the repository; the ladder is the one whose cut
`check_osd_align` builds and tests, one-clock-late stream included.

So the candidate for the release fit is the ladder, and the gate is the
one it has always been: no fit at `NUM_PARALLEL_PROCESSORS ALL` has
completed on this host, and `ALL` is the release setting. This is a
decision about which tree to take to that fit, not a release.

A fifth attempt on 2026-12-05 started the ladder at `ALL` with the machine
idle -- 3.7 GB free, the model server down to 14 MB -- and `bench_guard`
killed it after 169 s at 147 MB available, in analysis and before
placement. The run logged a 4.7 GB virtual peak before it went. That is
the same wall as the first four attempts at 217 to 283 MB, so the setting
needs a host with more memory, or one with nothing else running; it is
not a property of this tree.

### Why the audit's counts move: a directory that shadows a label (2026-12-05)

`--builds` does not only add reports. `audit()` starts from the ledger's
rows and lets a live build directory overwrite a row of the same name, so
a directory called like an old label replaces that label's figures with
whatever is in it now. Recording the registers without the cut staged two
fits in `%TEMP%/nds-regs` and `%TEMP%/nds-regs-s2`, and `nds-regs-s2` is
the label of a tree fitted on 2026-11-23 with 4,126 LABs. The live
directory held 4,150, so the archived row it shadowed stopped matching
the three tables that quote the old figure, and `no report` went from 1
to 4 while `matched` fell from 162 to 160.

Nothing in the design moved: the document at `HEAD` and at the top of
this round read the same against the same `--builds` root. Renaming the
directories after the labels they hold (`nds-regl-s4`, `nds-regl-s2`)
puts the counts back at 179 rows, 162 matched, 0 contradicted, 10
declared lost and 1 with no report.

The rule that follows: a build directory is named after the label it will
be recorded under. A reused or misnamed directory does not only risk
recording the wrong fit; it can silently retire a row that other tables
still cite, and the audit reports that as a missing report rather than as
the collision it is.

The tool names it now. `audit()` prints a `shadows` line for every live
directory whose name is a ledger label and whose figures differ from the
row's, and the summary carries the count, so the next occurrence reads as
a collision instead of as rows quietly going missing. It is a warning
rather than a failure on purpose: re-fitting a directory at another seed
is normal, and refusing the whole audit over it would cost more than the
line does. Two cases in `test_area_audit.py` hold it -- a directory that
replaced its row, and one that still holds it.

### The working bank's patch is retired (2026-12-05)

`docs/wbank-bram.patch` was kept for the granted-line headroom it was
fitted for. That project is not going ahead, so the patch has no reader:
nothing in `tools/` or `tb/` opens it. The row it names, `nds-wbank`, is
one seed-4 fit at `ALL` -- 4,071 LABs, 35,594 ALMs, 33,162 registers,
`pll_hdmi` -0.168 -- which the two-seed rule does not let anyone quote as
a claim.

So it is retired rather than resolved. The -0.168 is not explained by
anything measured since: the tree was never fitted at seed 2, and the 120
LABs it saves did not turn into slack. Its figures stay in the ledger
under `nds-wbank`; the patch is gone so that nothing in `docs/` reads as
a live candidate.

### The overlay is drawn over the picture, not over zero (2026-12-05)

`tb/tb_osd_align.sv` drove `din` at zero in every run, which is enough
for where the overlay lands and says nothing about what it does to the
picture. It drives a picture now: a 32-pixel bar of `24'hFFFFFF` on black
between columns 40 and 71, left of the overlay, and every line reports
what survived.

What the module does is not a fill. `nrdout1` is
`{osd_pixel, osd_pixel, OSD_COLOR[n], din[..]}` per channel: the overlay
keeps the top five bits of the picture, drops the low three and forces
the top two. So the bench checks:

- with the bar on black, the bar is still exactly 32 pixels, the rest of
  the line is still the background, and every overlay pixel carries one
  value, `24'hE0C0C0`, which `check_osd_align` computes from `OSD_COLOR`
  in `sys/osd.v` rather than copying a trace;
- with the whole line at `24'hFFFFFF`, every pixel outside the overlay is
  still `FFFFFF` and every pixel inside it is `FFDFDF` -- the low five
  bits of the picture survive and the top two belong to the overlay, on
  the tree's file and on the ladder's;
- the overlay covers the same 129..384 with a picture as with zero, and
  the cut leaves the picture 88 pixels from it exactly as the tree does,
  so the content does not move the overlay and the cut does not move the
  picture;
- a second bar starts at column 376, inside the overlay, so the two
  meet within one bar: the 8 columns the overlay covers are `E0C0C0`,
  the other 24 are still `FFFFFF`, and the overlay left of the bar is
  `E0C0C0` too, so the bar is the only place the composite changes
  value across the line;
- a band wholly inside the overlay (columns 200..231) loses all of it:
  there is no MARK pixel left in the line, `vary` counts the whole
  band, and every overlay pixel is the composite.

Which lines the overlay covers is asked as well. Each drawn frame
must carry one contiguous run starting at `(lines - height) >> 1`,
where `height` is the module's `OSD_HEIGHT` (64), half of it in a
frame no taller than twice that -- the `half` branch, where
`osd_vcnt` steps by two -- and `multiscan + 1` times it in a taller
one, where each OSD row is repeated over that many lines. So the
runs are 32 rows from line 14 in a 60-line frame, 32 from line 48
at 128, 64 from line 32 at 129, 64 from line 98 at 260, 64 from line
127 at 319, 128 from line 96 at 320, 128 from line 176 at 480, 128
from line 255 at 639, 192 from line 224 at 640, 256 from line 352 at
960, 256 from line 511 at 1279 and 320 from line 480 at 1280, which is
the module's own
`(v_cnt - osd_h) >> 1` read as a line index. The 128/129 pair pins
`v_cnt <= OSD_HEIGHT << 1`, 319/320 the next one, `v_cnt < 320`, and
639/640 the third, `v_cnt < 640`, so every comparison the module
makes has a frame on each side of it. The multiscan ladder itself is
climbed above them: 480 takes its first step at two lines per OSD
row, 640 the second at three, 960 the third at four, and 1280 the
branch above all four thresholds at five, with 1279 its last frame
below them. So the frames pin both comparisons and every multiscan
step, not only the states either side.

The rows depend on `v_cnt`, not on `dsp_width`, so the row runs use
a 320-pixel line: at 480 lines that is 25 s of simulation against
37 at 512, and the columns it draws (33..288) are not what the row
check asserts. The full set takes 5m33s here; `--quick`, which asks
the rows only at 60, 319 and 320 lines, takes 2m13s, and `--rows
--quick`, which asks nothing but the row frames, 43 s. The ladder's
file draws the same rows at 260 and at 128, the same straddling bar
and the same hidden band composite there as in the tree, and no line
outside a run carries the overlay.

Which frames draw is asserted too. The bench enables the OSD one
frame before its last four, the enable shifts through two flops,
and the overlay is drawn on the last two of the five frames -- 4
and 5 at every geometry measured. The reason is `f1`: it flips at
every frame end and the module shifts the enable only on the frames
where the old `f1` is low, so a command can reach the pixels on
every other frame at most. A second run with one settle frame more
draws exactly one frame (6), which is that parity showing itself;
without the second run the pair would be a coincidence of where the
command fell. Making that a check is what let the settle frames
drop from three to one: three was the old number, one plus the
four menu frames draws the same two frames in 5/7 of the simulation
time, and the frame check would say so if it stopped being true.

`OSD_COLOR` is swept too. Its three bits are one per channel, so all
eight values are built and asked for on a dark level (`080808`),
where each gives its own composite: `C1C1C1` through `E1E1E1`. A
white level cannot carry that check, because all three bits set
makes the composite the picture and the overlay disappears into it.

Two controls keep that from being a restatement of the RTL. A file whose
picture path masks the low nibble (`nrdout1 <= {din[23:4], 4'b0000}`) is
rejected. A picture one register late moves the bar one column against
the overlay, 88 to 87, and two and three registers move it two and
three (86, 85): a slip between the two is visible, and it is visible in
the right units. The same cut with the compare a pixel early draws the
overlay one column left of the tree's (128, not 129), which is what
keeps the ladder's cross-source comparison from being a run compared
with itself.

One number places the picture in every one of these checks: `PIC_LAG`
in the bench, printed once at the start of a run and read by the
checker, which is what stopped the row's width arithmetic and the
checker's fill expectation from being two constants that had to agree.

That ladder is in columns because the bench sets `din` up half a clock
before the edge that samples it. Driven on the edge -- which is what it
did until now -- the first register moved the bar two columns, not one
(39 to 41), and the second and third moved one each (42, 43): a
register both delayed the value and took away the alignment the direct
path had. The same capture decided `de_out`, which spanned 511 clocks a
line on the edge and 512 with setup. So 90, 88 and 511 were the
stimulus's numbers, not the module's.

The whole-stream delay is a claim now, not a report. With the stimulus
set up, ascal's shape -- every input one clock late -- leaves the bar 88
pixels from the overlay, and `de_out` still spans 512 clocks: the
picture and the sync move together, which is what the ladder needs.

### `--paths` refuses a row that belongs to another tree (2026-12-05)

`--paths <dir> --label <l>` fills row `l`'s path columns from whatever
fit the directory holds, and nothing checked that the directory was that
row's tree. A wrong directory writes another fit's worst path into the
row, and the audit cannot see it: it compares counts, slacks and the
bitstream, not the path columns.

The write is guarded now. `paths()` compares `tree_id(directory)` with the
row's `tree` and refuses with both ids when they differ, before it reads a
report, so the message names the two trees rather than only refusing. A
row recorded before the column existed is not guarded, because there is
nothing to compare it with. One case in `test_area_audit.py` covers it,
60 in all.

### The three performance settings, priced on the release tree (2026-12-18)

`NDS.qsf` sets three fitter speed knobs: `PHYSICAL_SYNTHESIS_COMBO_LOGIC`
(P), `PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION` (D) and
`PHYSICAL_SYNTHESIS_REGISTER_RETIMING` (R). On the 3D-in tree all three off
cut the LAB demand from 4,351 to 4,288 (-63), still 97 over the device, so
that tree never placed and those fits have no slack to read. The release
tree compiles the 3D path out, so the same six variants -- one or a pair
off, seed 4, one shared map -- fit and route and can be timed. Only
`NDS.qsf` differs between them and `NDS_NO_3D=1` stays. Each was fitted with
`quartus_fit` and timed with `quartus_sta`; `quartus_fit` alone writes no
rbf, so the `rbf` column of these rows is blank. The rows in `fits.csv` are
`nds-p-off`, `nds-d-off`, `nds-r-off`, `nds-pd-off`, `nds-pr-off` and
`nds-dr-off`; the ledger's `p` and `d` columns record each row's
`PHYSICAL_SYNTHESIS_COMBO_LOGIC` and
`PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION` setting, and these six carry the
states from their builds.

| settings off | LABs | delta | ALMs | regs | `emu` setup | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| none (shipped, `fpga`) | 4,191 | -- | 40,283 | 38,144 | -5.300 | +0.038 | +0.200 |
| P (`nds-p-off`) | 4,158 | -33 | 39,301 | 37,852 | -7.285 | -0.540 | +0.187 |
| D (`nds-d-off`) | 4,191 | -- | 40,283 | 38,144 | -5.300 | +0.038 | +0.200 |
| R (`nds-r-off`) | 4,115 | -76 | 37,391 | 35,930 | -5.511 | -0.009 | +0.183 |
| P + D (`nds-pd-off`) | 4,158 | -33 | 39,301 | 37,852 | -7.285 | -0.540 | +0.187 |
| P + R (`nds-pr-off`) | 4,093 | -98 | 36,890 | 35,869 | -6.574 | -0.308 | +0.249 |
| D + R (`nds-dr-off`) | 4,115 | -76 | 37,391 | 35,930 | -5.511 | -0.009 | +0.183 |

Setup slack per clock, in ns:

| clock | none | P off | D off | R off | P+D off | P+R off | D+R off |
|---|---:|---:|---:|---:|---:|---:|---:|
| `emu` | -5.300 | -7.285 | -5.300 | -5.511 | -7.285 | -6.574 | -5.511 |
| `pll_hdmi` | 0.038 | -0.540 | 0.038 | -0.009 | -0.540 | -0.308 | -0.009 |
| `pll_audio` | 14.662 | 15.262 | 14.662 | 13.889 | 15.262 | 15.910 | 13.889 |
| `h2f_user0_clk` | 3.476 | 3.070 | 3.476 | 4.282 | 3.070 | 2.895 | 4.282 |
| `FPGA_CLK1_50` | 6.568 | 7.404 | 6.568 | 6.555 | 7.404 | 6.689 | 6.555 |
| `FPGA_CLK2_50` | 10.337 | 12.059 | 10.337 | 10.827 | 12.059 | 9.094 | 10.827 |
| `FPGA_CLK3_50` | 18.802 | 18.521 | 18.802 | 18.790 | 18.521 | 17.695 | 18.790 |

Hold slack per clock, in ns:

| clock | none | P off | D off | R off | P+D off | P+R off | D+R off |
|---|---:|---:|---:|---:|---:|---:|---:|
| `emu` | 0.244 | 0.247 | 0.244 | 0.251 | 0.247 | 0.249 | 0.251 |
| `pll_hdmi` | 0.200 | 0.187 | 0.200 | 0.183 | 0.187 | 0.259 | 0.183 |
| `pll_audio` | 0.273 | 0.277 | 0.273 | 0.266 | 0.277 | 0.265 | 0.266 |
| `h2f_user0_clk` | 0.413 | 0.359 | 0.413 | 0.387 | 0.359 | 0.414 | 0.387 |
| `FPGA_CLK1_50` | 0.271 | 0.276 | 0.271 | 0.352 | 0.276 | 0.269 | 0.352 |
| `FPGA_CLK2_50` | 0.401 | 0.332 | 0.401 | 0.367 | 0.332 | 0.373 | 0.367 |
| `FPGA_CLK3_50` | 0.466 | 0.509 | 0.466 | 0.459 | 0.509 | 0.457 | 0.459 |

**D does nothing.** Every figure D off gives is the shipped row's -- 4,191
LABs, 40,283 ALMs, 38,144 registers, -5.300 ns of `emu` setup, +0.038 ns of
`pll_hdmi`, TNS -37,641.902 -- and P+D off equals P off and D+R off equals
R off to every column. Duplication for performance has no effect on this
design at either setting, so it stays ON for the same reason it could be
dropped: it costs nothing.

**P and R each cost the green.** P off loses 1.985 ns of `emu` setup and
0.578 ns of `pll_hdmi` (+0.038 to -0.540, red) for 33 LABs. R off loses
0.211 ns of `emu` setup and 0.047 ns of `pll_hdmi` (+0.038 to -0.009, the
same figures `nds-psx` recorded) for 76 LABs. Together they give the
largest saving, 98 LABs, and cost 1.274 ns of `emu` setup, 0.346 ns of
`pll_hdmi` (-0.308, red) and the worst clock's setup falls to -6.574;
hold stays positive in every clock of every variant, at +0.183 worst (R or
D+R) and +0.249 (P+R). The pairs are not additive -- P and R each turn the
video clock red alone and together too -- and the saving is not either:
33 + 76 is 109, not 98.

**What the 63-LAB saving costs.** The 3D-in tree's -63 came with no place
and no slack. On the release tree the same knobs save up to 98 LABs and the
price of the P+R change is the 1.274 ns of `emu` setup and the red
`pll_hdmi` above; the hold margin survives all six. P alone is the most
expensive per LAB saved; R alone keeps `pll_hdmi` within 0.047 ns and loses
0.211 ns of `emu` for 76 LABs. None of the three settings is in the tree to
buy LABs: all three stay ON.

### A seed sweep on the 3D-in all-off tree (2026-12-18)

The three performance settings off left the 3D-in tree at 4,288 LABs,
97 over the device, so seeds 1, 2, 3, 5, 6 and 7 were fitted against the
same mapped tree with P, D and R off (`NDS_NO_3D` absent). Seed 4 is the
earlier run. All seven stop in placement preparation with `Error (170012)`;
none fits, none routes, and `quartus_sta` refuses to run on a failed fit, so
there is no slack to record.

| SEED | LABs needed | over 4,191 | ALMs needed |
|---|---:|---:|---:|
| 1 | 4,282 | +91 | 42,325 |
| 2 | 4,278 | +87 | 42,316 |
| 3 | 4,286 | +95 | 42,402 |
| 4 | 4,288 | +97 | 42,377 |
| 5 | 4,284 | +93 | 42,366 |
| 6 | 4,286 | +95 | 42,399 |
| 7 | 4,289 | +98 | 42,392 |

The seed changes the demand by 11 LABs at most (4,278 to 4,289). The best
seed, seed 2, is still 87 LABs over the device limit. Each was fitted with
`quartus_fit --read_settings_files=on --write_settings_files=off` on a
scratch copy of the shared 3D-in map; all reports are in the scratch trees
`nds-3d-s1` to `nds-3d-s7` and `nds-3d-alloff` (seed 4). These fits write
`NDS.fit.rpt` but no `NDS.sta.summary`. On 2026-12-19 they were archived in
`fits.csv` as `nds-3d-s1` to `nds-3d-s7` (seed 4 from `nds-3d-alloff`)
with `status` `failed`, the counts above and blank slack columns, so
`area_audit.py` matches all seven rows from the ledger.

### Two design cuts on the 3D-in all-off tree (2026-12-18)

Two cuts were fitted at seed 2 on scratch copies of the 3D-in all-off
tree (`NDS_NO_3D` absent, P, D and R off). Neither cut is in the
repository RTL: both changes live only in the scratch trees `cand-audio`
and `cand-nodepth` under `%TEMP%`. The first cut silences the audio
path: it replaces the sample clock, filter, DC blockers and mixers in
`audio_out` with zero outputs, so the I2S, SPDIF and sigma-delta blocks
stay and carry zero. The second cut adds the raster depth-test removal,
so triangles draw in submission order. The uncut tree fails fit at seed
2 (4,278 LABs), so there is no uncut slack to compare.

| cut | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| audio only (`nds-3d-audio-s2`) | 4,190 | 41,387 | 40,665 | -23.270 | -183,010.548 | -0.531 | +0.188 |
| audio + depth test (`nds-3d-audio-nodepth-s2`) | 4,183 | 40,774 | 40,067 | -8.255 | -62,278.272 | -0.608 | +0.218 |

Setup slack per clock, in ns:

| clock | audio only | audio + depth test |
|---|---:|---:|
| `emu` | -23.270 | -8.255 |
| `pll_hdmi` | -0.531 | -0.608 |
| `pll_audio` | +30.188 | +31.243 |
| `h2f_user0_clk` | +2.808 | +2.921 |
| `FPGA_CLK1_50` | +6.093 | +5.374 |
| `FPGA_CLK2_50` | +8.886 | +10.625 |
| `FPGA_CLK3_50` | +17.305 | +18.315 |

Hold slack per clock, in ns:

| clock | audio only | audio + depth test |
|---|---:|---:|
| `emu` | +0.246 | +0.239 |
| `pll_hdmi` | +0.188 | +0.218 |
| `pll_audio` | +0.432 | +0.334 |
| `h2f_user0_clk` | +0.405 | +0.314 |
| `FPGA_CLK1_50` | +0.281 | +0.283 |
| `FPGA_CLK2_50` | +0.339 | +0.346 |
| `FPGA_CLK3_50` | +0.523 | +0.527 |

Both cuts fit: audio only leaves 1 LAB spare, the combined cut leaves 8.
Both fail setup on `emu` and `pll_hdmi`, and hold is positive in every
clock. Audio only uses 7 more LABs and 613 more ALMs than the combined
cut, and its `emu` setup is 15.015 ns worse. The rows in `fits.csv` are
`nds-3d-audio-s2` and `nds-3d-audio-nodepth-s2`; the `rbf` column is
blank because `quartus_fit` alone wrote no bitstream.

### A setup timing attempt on the combined cut (2026-12-19)

A third attempt ran on a scratch copy `cand-close` of the combined cut
(`NDS_NO_3D` absent, P, D and R off, seed 2), again outside the repository
RTL. It applies `docs/ladder.patch` to `sys/ascal.vhd`, `sys/osd.v` and
`sys/sys_top.v` (output-stage split and copy, registered OSD compare and
OSD input registers) and adds a second multiplier pipeline stage in
`rtl/video/geometry_engine.sv` for states `C_VTX`, `C_MMUL`, `C_SCALE` and
`C_TRANS`; `C_MAC` and the viewport states keep the combinational product.
`tb_geometry_engine` and `tb_3d_path` pass; vertex latency is 152 clocks
against the 200-clock limit.

Map, fit and TimeQuest all run to completion. The fit uses 4,187 of 4,191
LABs (4 spare), 40,818 ALMs, 40,293 registers and 84 DSP blocks; the map
estimate is 40,892 ALMs and 84 DSPs (40,889 and 78 on the cut alone).

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-s2` | 4,187 | 40,818 | 40,293 | -7.437 | -55,817.210 | -0.518 | +0.244 |

Setup slack per clock, in ns:

| clock | combined cut | `nds-3d-close-s2` |
|---|---:|---:|
| `emu` | -8.255 | -7.437 |
| `pll_hdmi` | -0.608 | -0.518 |
| `pll_audio` | +31.243 | +32.227 |
| `h2f_user0_clk` | +2.921 | +1.675 |
| `FPGA_CLK1_50` | +5.374 | +5.134 |
| `FPGA_CLK2_50` | +10.625 | +8.937 |
| `FPGA_CLK3_50` | +18.315 | +17.831 |

Setup is not closed. `emu` improves by 0.818 ns and its TNS by
6,461.062 ns; `pll_hdmi` improves by 0.090 ns and its TNS from -29.228
to -3.633. Worst hold is +0.244 ns on `pll_hdmi` (was +0.218). The worst
`emu` path is now `raster_engine` `ay[6]` to `by[15]` at -7.437 ns (11
logic levels, 21.535 ns data delay). A 5,000-path report is entirely
violated and ends at -6.274 ns: 4,572 pairs end in `raster_engine`, 427 in
`arm9_core` and 1 in `geometry_engine` (worst -6.331 ns). On `pll_hdmi`,
95 of the 500 reported paths fail across 12 destination nodes, worst
`ascal` `o_vpix_inner[1].g[6]` to `o_poly_lum[1]` at -0.518 ns; the
`osd_en` pair is -0.076 ns. The row in `fits.csv` is `nds-3d-close-s2`;
its `rbf` column is blank because `quartus_fit` alone wrote no bitstream.

### Closing the raster path on the combined cut (2026-12-19)

A follow-up scratch tree `cand-pipe2` adds a raster setup pipeline to the
same combined cut, ladder patch and geometry pipeline. The repository RTL
is unchanged: the raster changes live only in `cand-pipe2` under `%TEMP%`.
The first scratch step, `cand-pipe`, changed `rtl/video/raster_engine.sv`
to a three-phase setup and edge DDA; its worst `raster_engine` slack was
-3.365 ns (`cy[3]` to `erow2[24]`), and the overall `emu` slack was
-7.655 ns with TNS -53,116.150. `cand-pipe2` adds one more setup phase:
the six first-pixel edge offsets (`sy2-cy2`, `sx2-cx2` and the other four)
are registered before the edge multiplies. The equivalence bench against
the combined-cut base passes on 12 named cases and 40 random triangles,
with all emitted pixels equal.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses 4,188
of 4,191 LABs (3 spare), 41,065 ALMs, 40,523 registers and 72 DSP blocks.
The fit writes no bitstream, so the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-s2` | 4,187 | 40,818 | 40,293 | -7.437 | -55,817.210 | -0.518 | +0.244 |
| `nds-3d-close-pipe-s2` | 4,188 | 41,065 | 40,523 | -6.844 | -53,650.385 | -0.472 | +0.250 |

Setup slack per clock, in ns:

| clock | combined cut | `nds-3d-close-s2` | `nds-3d-close-pipe-s2` |
|---|---:|---:|---:|
| `emu` | -8.255 | -7.437 | -6.844 |
| `pll_hdmi` | -0.608 | -0.518 | -0.472 |
| `pll_audio` | +31.243 | +32.227 | +30.352 |
| `h2f_user0_clk` | +2.921 | +1.675 | +3.181 |
| `FPGA_CLK1_50` | +5.374 | +5.134 | +5.340 |
| `FPGA_CLK2_50` | +10.625 | +8.937 | +9.810 |
| `FPGA_CLK3_50` | +18.315 | +17.831 | +17.032 |

`raster_engine` setup is closed: its worst path is now `bx[7]` to
`bbox_x1[6]` at +0.074 ns, and a 2,000-path report has no violation. The
5,000 worst `emu` paths hold no `raster_engine` endpoint; the worst is
`arm9_core` `insn[25]` to `pw_val[27]~DUPLICATE` at -6.844 ns, and the
5,000-path report ends at -5.791 ns. Overall setup still fails on `emu`
and `pll_hdmi`. The new row in `fits.csv` is `nds-3d-close-pipe-s2`.

### A media pipeline attempt on the combined cut (2026-12-19)

A follow-up scratch attempt ran on `cand-pipe2-media`, a copy of
`cand-pipe2` with the ARMv5TE media multiplies moved into the existing
`S_ML1`/`S_ML2` states. The repository RTL is unchanged: this change
exists only in the scratch tree under `%TEMP%`. SMLAxy, SMULxy, SMLAWy
and SMULWy capture their operands in `S_EXEC`, form the product in
`S_ML1` and add and write the result in `S_ML2`, using new `ml_single`
and `ml_wy` flags. SMLALxy and the 64-bit long multiply are unchanged.
The ARM9 bench passes: 161 checks, 0 failures.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 40,887 ALMs, 40,554 registers and 71
DSP blocks. The fit writes no bitstream, so the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-s2` | 4,187 | 40,818 | 40,293 | -7.437 | -55,817.210 | -0.518 | +0.244 |
| `nds-3d-close-pipe-s2` | 4,188 | 41,065 | 40,523 | -6.844 | -53,650.385 | -0.472 | +0.250 |
| `nds-3d-close-pipe-media-s2` | 4,191 | 40,887 | 40,554 | -7.136 | -54,181.346 | -1.158 | +0.227 |

Setup slack per clock, in ns:

| clock | pipe baseline | media pipeline |
|---|---:|---:|
| `emu` | -6.844 | -7.136 |
| `pll_hdmi` | -0.472 | -1.158 |
| `pll_audio` | +30.352 | +29.960 |
| `h2f_user0_clk` | +3.181 | +3.455 |
| `FPGA_CLK1_50` | +5.340 | +6.436 |
| `FPGA_CLK2_50` | +9.810 | +6.667 |
| `FPGA_CLK3_50` | +17.032 | +18.060 |

Overall setup regresses. `emu` is -7.136 ns with TNS -54,181.346 ns,
0.292 ns and 530.961 ns TNS worse than `nds-3d-close-pipe-s2`.
`pll_hdmi` is -1.158 ns with TNS -9.930 ns, 0.686 ns and 3.917 ns TNS
worse than the pipe baseline. `raster_engine` setup falls from +0.074 ns
with 0 of 2,000 paths violated to -1.408 ns with 62 of 2,000 paths
violated. Worst hold is +0.227 ns on `emu` (was +0.250 ns);
`pll_hdmi` hold is +0.259 ns.

The requested cone improves: `insn[25]` to `pw_val[27]` moves from
-6.844 ns to -5.887 ns. The worst remaining `insn[25]` to `pw_val` path
is to `pw_val[20]` at -6.757 ns, and no `Mult1` or `ml_p` path is in the
5,000 worst `emu` paths. The worst `emu` path is now `bus_addr[12]` to
`i_cache_tag|t1[44][2]` at -7.136 ns; the same pair was -6.407 ns in the
baseline. Because overall timing is worse, the media pipeline is
dropped. The row in `fits.csv` is `nds-3d-close-pipe-media-s2`.

### A data-processing split attempt on the combined cut (2026-12-20)

A follow-up scratch attempt ran on `cand-pipe2-dp`, a copy of
`cand-pipe2` with the ARM9 data-processing shifter and ALU split into a
second clock cycle. The repository RTL is unchanged: this change exists
only in the scratch tree under `%TEMP%`. In `S_EXEC`, ARM data-processing
instructions capture their two operands and the shifter carry in the
`ml_a`, `ml_b` and new `dp_op2c_r` flops, then move to a new `S_DP`
state. `S_DP` computes the result and flags and writes the register with
the old data-processing result logic. The ARM9 bench passes: 161 checks,
0 failures.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,186 of 4,191 LABs (5 spare), 41,067 ALMs, 40,486 registers and 72 DSP
blocks. The fit writes no bitstream, so the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-s2` | 4,187 | 40,818 | 40,293 | -7.437 | -55,817.210 | -0.518 | +0.244 |
| `nds-3d-close-pipe-s2` | 4,188 | 41,065 | 40,523 | -6.844 | -53,650.385 | -0.472 | +0.250 |
| `nds-3d-close-pipe-dp-s2` | 4,186 | 41,067 | 40,486 | -7.564 | -50,472.413 | -0.407 | +0.241 |

Setup slack per clock, in ns:

| clock | pipe baseline | data-processing split |
|---|---:|---:|
| `emu` | -6.844 | -7.564 |
| `pll_hdmi` | -0.472 | -0.407 |
| `pll_audio` | +30.352 | +32.568 |
| `h2f_user0_clk` | +3.181 | +2.698 |
| `FPGA_CLK1_50` | +5.340 | +5.879 |
| `FPGA_CLK2_50` | +9.810 | +7.764 |
| `FPGA_CLK3_50` | +17.032 | +18.179 |

The worst `emu` slack regresses but TNS improves. `emu` is -7.564 ns,
0.720 ns worse than `nds-3d-close-pipe-s2`, with TNS -50,472.413 ns,
3,177.972 ns better. `pll_hdmi` improves to -0.407 ns with TNS -1.844 ns,
0.065 ns and 4.169 ns TNS better than the pipe baseline.
`raster_engine` setup improves from +0.074 ns to +0.949 ns with 0 of
2,000 paths violated; its worst path is now `bx[13]` to `bbox_x1[1]`.
Worst hold is +0.241 ns on `pll_hdmi` (was +0.250 ns); `emu` hold is
+0.243 ns.

The requested cone improves: the old data-processing shifter and ALU path
from `insn[25]` to `z` is gone. The worst remaining `insn[25]` to `z`
path is the single-cycle MUL/MLA path through `Mult1` at -6.614 ns; the
same pair was -6.706 ns in `nds-3d-close-pipe-s2`. The worst
`insn[25]` to `pw_val` path is to `pw_val[30]~DUPLICATE` at -7.362 ns.
The worst `emu` path is now `geometry_engine` `cn[1]` to
`ram_block1a0~porta_datain_reg38` at -7.564 ns. The worst `arm9_core`
path is `insn[4]~DUPLICATE` to `pw_val[30]~DUPLICATE` at -7.368 ns.
Overall setup still fails on `emu` and `pll_hdmi`. The row in `fits.csv`
is `nds-3d-close-pipe-dp-s2`.

### A composite-multiply pipeline attempt on the combined cut (2026-12-20)

A follow-up scratch attempt ran on `cand-pipe2-dp-mac`, a copy of
`cand-pipe2-dp` with the composite rebuild in `geometry_engine` moved
through the registered multiplier. The repository RTL is unchanged:
this change exists only in the scratch tree under `%TEMP%`. `C_MAC` now
latches the operands for `cn` into `mul_ar` and `mul_br`, registers the
product in `product_r`, and accumulates and stores it two clocks later
at a new counter `mac_wn`. The new flops are `mac_done`, `mac_wn[5:0]`
and `mac_v[1:0]`. The geometry bench passes with a vertex latency of 154
clocks (was 152; the limit is 200).

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,188 of 4,191 LABs (3 spare), 40,806 ALMs, 40,519 registers, 70 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-s2` | 4,187 | 40,818 | 40,293 | -7.437 | -55,817.210 | -0.518 | +0.244 |
| `nds-3d-close-pipe-s2` | 4,188 | 41,065 | 40,523 | -6.844 | -53,650.385 | -0.472 | +0.250 |
| `nds-3d-close-pipe-dp-s2` | 4,186 | 41,067 | 40,486 | -7.564 | -50,472.413 | -0.407 | +0.241 |
| `nds-3d-close-pipe-dp-mac-s2` | 4,188 | 40,806 | 40,519 | -6.298 | -44,181.037 | -0.178 | +0.248 |

Setup slack per clock, in ns:

| clock | data-processing split | composite pipeline |
|---|---:|---:|
| `emu` | -7.564 | -6.298 |
| `pll_hdmi` | -0.407 | -0.178 |
| `pll_audio` | +32.568 | +30.404 |
| `h2f_user0_clk` | +2.698 | +2.600 |
| `FPGA_CLK1_50` | +5.879 | +6.735 |
| `FPGA_CLK2_50` | +7.764 | +10.107 |
| `FPGA_CLK3_50` | +18.179 | +18.854 |

The requested path is closed. A timing report from `cn` to the `comp`
RAM input registers now returns nothing to report, and the worst path to
those registers is +1.343 ns. The worst path from `mac_wn` to them is
+10.422 ns. Overall setup improves on both failing clocks. `emu` is
-6.298 ns, 1.266 ns better than `nds-3d-close-pipe-dp-s2`, with TNS
-44,181.037 ns, 6,291.376 ns better. `pll_hdmi` is -0.178 ns with TNS
-0.354 ns, 0.229 ns and 1.490 ns TNS better than the split baseline;
3 of the 500 reported paths fail; the worst is the `sm_d1` RAM
`ram_block6a18` to the `vga_out` scaler RAM. Worst hold is +0.248 ns on
`emu` (was +0.241 ns); `pll_hdmi` hold is +0.263 ns.

The worst `emu` path is now `arm9_core` `insn[14]~DUPLICATE` to
`pw_val[24]` at -6.298 ns. The 5,000 worst `emu` paths hold no
`geometry_engine` endpoint and end at -5.260 ns; the worst
`geometry_engine` path is `sn[2]` to `sxr[26]` at -4.400 ns.
`raster_engine` setup regresses from +0.949 ns with 0 of 2,000 paths
violated to -1.063 ns with 276 of 2,000 paths violated; its worst path
is `by[12]~DUPLICATE` to `bbox_y0[0]~DUPLICATE`. Overall setup still
fails on `emu`, `pll_hdmi` and `raster_engine`. The row in `fits.csv`
is `nds-3d-close-pipe-dp-mac-s2`.

### A multiply-pipeline attempt on the combined cut (2026-12-20)

A further scratch attempt ran on `cand-pipe2-dp-mac-mul`, a copy of
`cand-pipe2-dp-mac` with the single-cycle MUL/MLA and media multiplies
moved into the same registered multiplier pipeline. The repository RTL
is unchanged: this change exists only in the scratch tree under
`%TEMP%`. A 2-bit `ml_res` field selects the long, MUL/MLA, half low or
word-by-half result. `S_EXEC` captures the operands into `ml_a`, `ml_b`,
`ml_al` and `ml_ah`, `S_ML1` forms the product in `ml_p`, and `S_ML2`
accumulates and writes through `WREG_P`. The ARM9 bench passes with 161
checks and 0 failures.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 40,927 ALMs, 40,596 registers, 67 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-pipe-dp-mac-s2` | 4,188 | 40,806 | 40,519 | -6.298 | -44,181.037 | -0.178 | +0.248 |
| `nds-3d-close-pipe-dp-mac-mul-s2` | 4,191 | 40,927 | 40,596 | -5.137 | -37,608.261 | -0.160 | +0.247 |

Setup slack per clock, in ns:

| clock | composite pipeline | multiply pipeline |
|---|---:|---:|
| `emu` | -6.298 | -5.137 |
| `pll_hdmi` | -0.178 | -0.160 |
| `pll_audio` | +30.404 | +30.826 |
| `h2f_user0_clk` | +2.600 | +2.169 |
| `FPGA_CLK1_50` | +6.735 | +5.892 |
| `FPGA_CLK2_50` | +10.107 | +7.250 |
| `FPGA_CLK3_50` | +18.854 | +18.511 |

The requested path moves. The old `arm9_core` `insn[14]~DUPLICATE` to
`pw_val[24]` path at -6.298 ns is gone: `pw_val[24]` does not appear in
the 5,000 worst `emu` paths, whose last slack is -4.239 ns. The old path
improves by at least 2.059 ns. The worst `insn` to `pw_val` path is now
`insn[13]~DUPLICATE` to `pw_val[12]` at -4.933 ns, 1.365 ns better than
the old worst `emu` path. `insn[14]` to `pw_val[12]` is -4.792 ns.

`emu` setup is -5.137 ns, 1.161 ns better than
`nds-3d-close-pipe-dp-mac-s2`, with TNS -37,608.261 ns, 6,572.776 ns
better. `pll_hdmi` is -0.160 ns, 0.018 ns better, but its TNS is
-0.414 ns, 0.060 ns worse than -0.354 ns; 5 of the 500 reported paths
fail (was 3). Its worst path is `ascal` `o_acpt4[2]` to `o_hpixs.b[5]`.
Worst hold is +0.247 ns on `emu` (was +0.248 ns); `pll_hdmi` hold is
+0.258 ns (was +0.263 ns).

The worst `emu` path is now `arm9_core` `cp9_itcm[19]` to
`i_cache_tag` `t3[23][10]` at -5.137 ns; next is
`bus_addr[12]~DUPLICATE` to the same register at -5.104 ns. The 5,000
worst `emu` paths include 25 `geometry_engine` paths; the worst is
`sn[1]~DUPLICATE` to `sxr[26]` at -4.631 ns. `raster_engine` setup
improves from -1.063 ns with 276 of 2,000 paths violated to -0.553 ns
with 60 of 2,000 violated; its worst path is `e2[20]` to
`cx[12]~DUPLICATE`. Overall setup still fails on `emu`, `pll_hdmi` and
`raster_engine`. The row in `fits.csv` is
`nds-3d-close-pipe-dp-mac-mul-s2`.

### A registered-snoop attempt on the combined cut (2026-12-20)

A further scratch attempt ran on `cand-pipe2-dp-mac-mul-snoop`, a copy of
`cand-pipe2-dp-mac-mul` with the SWI write snoop in `arm9_core` registered.
The repository RTL is unchanged: this change exists only in the scratch
tree under `%TEMP%`. `swi_sn` and `swi_sn_addr` capture the BIOS write
completion and its address, and `sn_wr` and `sn_addr` use them one cycle
later. This cuts the TCM `c_ready`/`bus_ready` path into the cache tag
maintenance port. The SWI snoop now lands one cycle later.

The ARM9 benches pass: `tb_arm9` 161 checks with 0 failures (553 bus
reads against the README's 563, because of the extra cycle), `tb_arm9_tcm`
20 checks, `tb_arm9_coherence` 7, `tb_arm9_snoop_cost` 7 and
`tb_arm9_cp15` 45.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 40,919 ALMs, 40,522 registers, 67 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-pipe-dp-mac-mul-s2` | 4,191 | 40,927 | 40,596 | -5.137 | -37,608.261 | -0.160 | +0.247 |
| `nds-3d-close-pipe-dp-mac-mul-snoop-s2` | 4,191 | 40,919 | 40,522 | -5.166 | -30,423.786 | +0.041 | +0.250 |

Setup slack per clock, in ns:

| clock | multiply pipeline | registered snoop |
|---|---:|---:|
| `emu` | -5.137 | -5.166 |
| `pll_hdmi` | -0.160 | +0.041 |
| `pll_audio` | +30.826 | +32.012 |
| `h2f_user0_clk` | +2.169 | +2.718 |
| `FPGA_CLK1_50` | +5.892 | +6.618 |
| `FPGA_CLK2_50` | +7.250 | +11.299 |
| `FPGA_CLK3_50` | +18.511 | +18.712 |

The requested path is closed: `cp9_itcm` and `i_cache_tag t3[23][10]` do
not appear in the 5,000 worst `emu` paths, whose last slack is -3.293 ns.
The worst `i_cache_tag` path is now -4.537 ns from `main_bus snoop_wr`.

`emu` TNS improves from -37,608.261 ns to -30,423.786 ns, 7,184.475 ns
better, but slack is -5.166 ns, 0.029 ns worse because a new worst path
appears: `arm7_core` `regs[14][2]` to `z` at -5.166 ns. Next come
`arm7_core` `insn[0]~DUPLICATE` to `n` at -5.060 ns and `main_bus`
`snoop_wr` to `arm9_core` `bus_addr[4]`, `bus_addr[2]` and `bus_addr[6]`
at -4.973 ns.

`pll_hdmi` closes: setup is +0.041 ns with TNS 0.000 ns, 0 of the 500
reported paths violated (was -0.160 ns). Its worst path is `ascal`
`o_v_poly_t.g1[14]` to `o_v_poly_pix.g[3]`.

`raster_engine` regresses from -0.553 ns with 60 of 2,000 paths violated
to -1.060 ns with 79 of 2,000 violated, 0.507 ns worse. Its worst path is
`ay[2]` to `bbox_y1[2]`. Worst hold is +0.250 ns on `emu` (was
+0.247 ns); `pll_hdmi` hold is +0.261 ns (was +0.258 ns).

Overall setup now fails on `emu` and `raster_engine`; `pll_hdmi` passes.
The row in `fits.csv` is `nds-3d-close-pipe-dp-mac-mul-snoop-s2`.

### An ARM7 data-processing split on the combined cut (2026-12-20)

A further scratch attempt ran on `cand-pipe2-dp-mac-mul-snoop-dp7`, a copy
of `cand-pipe2-dp-mac-mul-snoop` with ARM7 data processing split over two
cycles. The repository RTL is unchanged: this change exists only in the
scratch tree under `%TEMP%`. `S_EXEC` captures the operands and shifter
carry in `dp_a_r`, `dp_b_r` and `dp_c_r`, and a new state `S_DP` runs the
ALU, the flags and the write. The `tb_arm7` bench passes with 43 checks and
0 failures (177 bus reads against the baseline's 187).

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 39,990 ALMs, 40,655 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-pipe-dp-mac-mul-snoop-s2` | 4,191 | 40,919 | 40,522 | -5.166 | -30,423.786 | +0.041 | +0.250 |
| `nds-3d-close-pipe-dp-mac-mul-snoop-dp7-s2` | 4,191 | 39,990 | 40,655 | -4.211 | -26,087.230 | -0.777 | +0.177 |

Setup slack per clock, in ns:

| clock | registered snoop | ARM7 split |
|---|---:|---:|
| `emu` | -5.166 | -4.211 |
| `pll_hdmi` | +0.041 | -0.777 |
| `pll_audio` | +32.012 | +30.392 |
| `h2f_user0_clk` | +2.718 | +3.200 |
| `FPGA_CLK1_50` | +6.618 | +5.614 |
| `FPGA_CLK2_50` | +11.299 | +10.702 |
| `FPGA_CLK3_50` | +18.712 | +17.178 |

The requested path is closed: `arm7_core regs[14][2]` to `z` does not
appear in the 5,000 worst `emu` paths, whose last slack is -3.032 ns. The
worst ARM7 path is now `regs[2][30]` to `regs[14][30]` at -3.721 ns, at
least 1.445 ns better than the old -5.166 ns path.

`emu` setup is -4.211 ns, 0.955 ns better than the snoop tree, with TNS
-26,087.230 ns, 4,336.556 ns better. The worst `emu` path is now
`engine_a renderer_2d` `s_bpp8` to `wbank~2609` at -4.211 ns; the next
three are the same source to `wbank~2618`, `wbank~2625` and `wbank~2669`
at -4.204, -4.204 and -4.199 ns.

`raster_engine` closes: setup is +0.628 ns with 0 of 2,000 paths violated
(was -1.060 ns with 79 violated), 1.688 ns better. Its worst path is
`ax[15]` to `bbox_x1[10]`.

`pll_hdmi` regresses from +0.041 ns with TNS 0.000 ns and 0 of 500 paths
violated to -0.777 ns with TNS -5.643 ns and 111 of 500 violated, 0.818
ns worse. Its worst path is `ascal` `o_vpix_inner[1].g[2]` to
`o_poly_lum[2]`.

Worst hold is +0.177 ns on `h2f_user0_clk` (was +0.250 ns on `emu`);
`emu` hold is +0.248 ns and `pll_hdmi` hold is +0.261 ns.

Overall setup now fails on `emu` and `pll_hdmi`; `raster_engine` passes.
The row in `fits.csv` is `nds-3d-close-pipe-dp-mac-mul-snoop-dp7-s2`.

### A sprite pixel-write split on the combined cut (2026-12-20)

A further scratch attempt ran on `cand-pipe2-dp-mac-mul-snoop-dp7-rd`, a
copy of `cand-pipe2-dp-mac-mul-snoop-dp7` with the 2D sprite pixel write
split over two cycles. The repository RTL is unchanged: this change
exists only in the scratch tree under `%TEMP%`. `S_SPIXC` captures the
pixel address, priority and colour in `spx_xs`, `spx_np` and `spx_colr`
and a new state `S_SPIXW` (5'd29) runs `write_px` and advances the pixel.
The `tb_renderer_2d` bench passes; its line fetch is 1,055 clocks
(BG 425, OBJ 346, merge 284) with 35 VRAM grants and 100 beats.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 39,788 ALMs, 40,804 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `nds-3d-close-pipe-dp-mac-mul-snoop-dp7-s2` | 4,191 | 39,990 | 40,655 | -4.211 | -26,087.230 | -0.777 | +0.177 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd` | 4,191 | 39,788 | 40,804 | -3.885 | -19,589.339 | -0.319 | +0.245 |

Setup slack per clock, in ns:

| clock | dp7 | sprite write split |
|---|---:|---:|
| `emu` | -4.211 | -3.885 |
| `pll_hdmi` | -0.777 | -0.319 |
| `pll_audio` | +30.392 | +30.104 |
| `h2f_user0_clk` | +3.200 | +2.298 |
| `FPGA_CLK1_50` | +5.614 | +6.331 |
| `FPGA_CLK2_50` | +10.702 | +8.130 |
| `FPGA_CLK3_50` | +17.178 | +17.219 |

The requested path is closed: `renderer_2d s_bpp8` does not appear in the
5,000 worst `emu` paths, whose last slack is -2.513 ns. The old endpoint
`wbank~2609` is now -2.585 ns from `lk[0]`, at least 1.626 ns better than
the old -4.211 ns path; `wbank~2609` is no longer the worst renderer
endpoint. The worst renderer path is now `lk[0]` to `wbank~3664` at
-3.504 ns; next come `lk[0]` to `wbank~2992` at -3.503 ns and the two
`lk[1]~DUPLICATE` paths to the same endpoints at -3.444 and -3.443 ns.

`emu` setup is -3.885 ns, 0.326 ns better than dp7, with TNS
-19,589.339 ns, 6,497.891 ns better. New worst `emu` paths are
`arm9_core` `insn[15]` to `regs[11][14]` at -3.885 ns, `insn[13]` to
`regs[11][14]` at -3.881 ns, `arm7_core` `insn[0]~DUPLICATE` to
`regs[14][18]` at -3.843 ns, `arm9_core` `insn[14]~DUPLICATE` to
`regs[11][14]` at -3.816 ns and `arm9_core` `insn[15]` to `regs[10][17]`
at -3.780 ns.

`pll_hdmi` improves from -0.777 ns with TNS -5.643 ns and 111 of 500
paths violated to -0.319 ns with TNS -1.805 ns and 23 of 500 violated,
0.458 ns and 3.838 ns better. Its worst path is `osd` `h_cnt[13]` to
`osd_en[1]`, then `ascal` `o_vpix_inner[1].r[1]` to `o_poly_lum[7]` at
-0.241 ns.

`raster_engine` stays closed: setup is +0.863 ns with 0 of 2,000 paths
violated (was +0.628 ns with 0 violated), 0.235 ns better. Its worst
path is `by[13]~DUPLICATE` to `bbox_y0[0]`. Worst hold is +0.245 ns on
`emu` (was +0.177 ns on `h2f_user0_clk`); `pll_hdmi` hold is +0.251 ns.

Overall setup now fails on `emu` and `pll_hdmi`; `raster_engine` passes.
The row in `fits.csv` is `cand-pipe2-dp-mac-mul-snoop-dp7-rd`.

### An MSR split on the combined cut (2026-12-20)

A further scratch attempt ran on `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr`,
a copy of `cand-pipe2-dp-mac-mul-snoop-dp7-rd` with ARM9 `MSR` split over
two cycles. The repository RTL is unchanged: this change exists only in
the scratch tree under `%TEMP%`. `S_EXEC` captures the `MSR` value, mask
and SPSR bit in `psr_val`, `psr_mask` and `psr_spsr`, and `S_DP` runs
`psr_write` next cycle when `psr_pend` is set. The `tb_arm9` bench passes
with 161 checks and 0 failures (553 bus reads).

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,190 of 4,191 LABs (1 spare), 39,876 ALMs, 40,729 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd` | 4,191 | 39,788 | 40,804 | -3.885 | -19,589.339 | -0.319 | +0.245 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr` | 4,190 | 39,876 | 40,729 | -3.878 | -20,181.725 | -0.180 | +0.247 |

Setup slack per clock, in ns:

| clock | sprite write split | MSR split |
|---|---:|---:|
| `emu` | -3.885 | -3.878 |
| `pll_hdmi` | -0.319 | -0.180 |
| `pll_audio` | +30.104 | +31.791 |
| `h2f_user0_clk` | +2.298 | +2.263 |
| `FPGA_CLK1_50` | +6.331 | +6.538 |
| `FPGA_CLK2_50` | +8.130 | +8.450 |
| `FPGA_CLK3_50` | +17.219 | +18.300 |

The requested path is closed: `arm9_core insn[15]` to `regs[11][14]` and
all ARM9 paths to `regs[11][14]` do not appear in the 5,000 worst `emu`
paths, whose last slack is -2.455 ns. The old -3.885 ns path is at least
1.430 ns better; the only `regs[11][14]` paths left are ARM7 ones. The
worst ARM9 path to any `regs[11][14]` is gone; the worst ARM9 path to a
register is now `cp9_itcm[5]` to `regs[1][29]` at -2.925 ns.

`emu` setup is -3.878 ns, 0.007 ns better than the sprite write split,
but TNS is -20,181.725 ns, 592.386 ns worse than -19,589.339 ns. New
worst `emu` paths are `cp15_c7[7]` to `arm9_cache_tag d_cache_tag`
`t1[14][3]` (and eight other `t1[14]` bits) at -3.878 ns, `insn[26]` to
`ml_b[10]` at -3.858 ns, `cp15_c7[7]` to `d_cache_tag t1[10][2]` (and
other `t1[10]` bits) at -3.825 ns, `cp15_c7[7]` to the `d_cache_data`
RAM write port at -3.796 ns and `insn[26]` to `ml_b[7]` at -3.794 ns.

`pll_hdmi` improves from -0.319 ns with TNS -1.805 ns and 23 of 500 paths
violated to -0.180 ns with TNS -0.953 ns and 46 of 500 violated: 0.139 ns
and 0.852 ns better on the worst path and TNS, but 23 more paths violate.
Its worst path is `osd_hcnt[1]` to `osd_de[0]`, then `ascal`
`o_vpix_inner[1].g[0]` to `o_poly_lum[0]` at -0.172 ns.

`raster_engine` stays closed but its margin falls from +0.863 ns to
+0.006 ns with 0 of 2,000 paths violated (was 0 of 2,000), 0.857 ns
worse. Its worst path is still `by[13]~DUPLICATE` to `bbox_y0[0]`. Worst
hold is +0.247 ns on `emu` (was +0.245 ns on `emu`); `pll_hdmi` hold is
+0.261 ns.

Overall setup now fails on `emu` and `pll_hdmi`; `raster_engine` passes
with almost no margin. The row in `fits.csv` is
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr`.

### A predecoded c7 maintenance path on the MSR tree (2026-12-20)

A further scratch attempt ran on
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec`, a copy of
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr` with ARM9 CP15 c7 maintenance
predecoded at the MCR write. The repository RTL is unchanged: this change
exists only in the scratch tree under `%TEMP%`. The MCR c7 branch sets
`d_mnt_q`, `d_mnt_cmd_q` and `i_mnt_q`; the tag and snoop logic then use
those flops instead of the `cp15_c7` decode chain. The `tb_arm9` bench
passes with 161 checks and 0 failures (553 bus reads); `tb_arm9_cp15`,
`tb_arm9_tcm`, `tb_arm9_cache_path`, `tb_arm9_icache`,
`tb_arm9_coherence` and `tb_arm9_snoop_cost` also pass.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 39,834 ALMs, 40,689 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr` | 4,190 | 39,876 | 40,729 | -3.878 | -20,181.725 | -0.180 | +0.247 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec` | 4,191 | 39,834 | 40,689 | -3.814 | -20,591.277 | -0.285 | +0.249 |

Setup slack per clock, in ns:

| clock | MSR split | c7 predecode |
|---|---:|---:|
| `emu` | -3.878 | -3.814 |
| `pll_hdmi` | -0.180 | -0.285 |
| `pll_audio` | +31.791 | +32.898 |
| `h2f_user0_clk` | +2.263 | +2.822 |
| `FPGA_CLK1_50` | +6.538 | +7.454 |
| `FPGA_CLK2_50` | +8.450 | +9.499 |
| `FPGA_CLK3_50` | +18.300 | +17.949 |

The requested path is closed: `cp15_c7` and `d_cache_tag t1[14][3]` do
not appear in the 5,000 worst `emu` paths, whose last slack is -2.442 ns.
The old -3.878 ns path is at least 1.436 ns better. The worst remaining
`t1[14]` paths come from `ea[8]` to `t1[14][11]` and `t1[14][8]` at
-2.565 ns; next come `ea[8]` to `t1[14][5]` and `t1[14][7]` at -2.564 ns.

`emu` setup is -3.814 ns, 0.064 ns better than the MSR split, but TNS
is -20,591.277 ns, 409.552 ns worse than -20,181.725 ns. New worst `emu`
paths are `blk_list[7]~DUPLICATE` to `z` at -3.814 ns, `ea[8]` to
`d_cache_tag t0[4][1]` at -3.812 ns, `blk_list[10]` to `z` at -3.751 ns,
`blk_list[14]` to `z` at -3.742 ns, `blk_list[5]` to `z` at -3.710 ns,
`blk_list[6]` to `z` at -3.683 ns and `blk_list[11]~DUPLICATE` to `z` at
-3.662 ns. Next come `ea[7]~DUPLICATE` to `t0[4][1]` at -3.646 ns,
`ea[8]` to `t1[27][10]`, `t1[27][7]` and `t1[27][8]` at -3.645 ns, and
`main_bus` `snoop_wr` to `t0[4][1]` at -3.604 ns.

`pll_hdmi` is -0.285 ns with TNS -0.990 ns and 6 of 500 paths violated,
against -0.180 ns with TNS -0.953 ns and 46 of 500 violated: 0.105 ns
and 0.037 ns worse on the worst path and TNS, but 40 fewer paths violate.
Its worst path is `altshift_taps` `ram_block6a15` to `vga_scaler_out`
`ram_block5a0~porta_datain_reg18`; next is `ascal` `o_vcpt_pre2[4]` to
`o_state.sHSYNC` at -0.183 ns.

`raster_engine` fails setup now: -0.291 ns with 25 of 2,000 paths
violated, against +0.006 ns with 0 of 2,000 violated, 0.297 ns worse.
Its worst path is `by[15]` to `bbox_y1[2]`; next are `by[15]` to
`bbox_y1[3]` at -0.289 ns and `bbox_y1[1]` at -0.287 ns. Worst hold is
+0.249 ns on `emu` (was +0.247 ns on `emu`); `pll_hdmi` hold is +0.261 ns.

Overall setup now fails on `emu`, `pll_hdmi` and `raster_engine`. The row
in `fits.csv` is `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec`.

### A registered block-transfer index on the c7 tree (2026-12-20)

A further scratch attempt ran on
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx`, a copy of
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec` with the ARM9 block-transfer
index `blk_idx` registered. The repository RTL is unchanged: this change
exists only in the scratch tree under `%TEMP%`. A new `low_idx16` function
feeds `blk_idx` at each `blk_list` update, so the priority encoder no
longer sits in front of the shared read port. The `tb_arm9` bench passes
with 161 checks and 0 failures (553 bus reads); `tb_arm9_cp15`,
`tb_arm9_tcm`, `tb_arm9_cache_path`, `tb_arm9_icache`,
`tb_arm9_coherence` and `tb_arm9_snoop_cost` also pass.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 39,879 ALMs, 40,781 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec` | 4,191 | 39,834 | 40,689 | -3.814 | -20,591.277 | -0.285 | +0.249 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx` | 4,191 | 39,879 | 40,781 | -3.797 | -15,522.417 | -0.280 | +0.242 |

Setup slack per clock, in ns:

| clock | c7 predecode | blkidx |
|---|---:|---:|
| `emu` | -3.814 | -3.797 |
| `pll_hdmi` | -0.285 | -0.280 |
| `pll_audio` | +32.898 | +30.375 |
| `h2f_user0_clk` | +2.822 | +1.534 |
| `FPGA_CLK1_50` | +7.454 | +5.983 |
| `FPGA_CLK2_50` | +9.499 | +8.206 |
| `FPGA_CLK3_50` | +17.949 | +18.543 |

The requested path is closed: all `blk_list` sources do not appear in the
5,000 worst `emu` paths, whose last slack is -2.386 ns. The old
`blk_list[7]` to `z` path at -3.814 ns is at least 1.428 ns better. The
worst `z` path is now `insn[13]` to `z` at -3.225 ns.

`emu` setup is -3.797 ns, 0.017 ns better than the c7 predecode, with TNS
-15,522.417 ns, 5,068.860 ns better than -20,591.277 ns. New worst `emu`
paths are `d_mnt_q` to `d_cache_tag t1[9][9]` at -3.797 ns, `d_mnt_q` to
`t1[9][3]` at -3.795 ns, `cp15_tc[1]` to `t1[9][9]` at -3.793 ns,
`cp15_tc[1]` to `t1[9][3]` at -3.791 ns and `i_mnt_q` to `t1[9][9]` at
-3.784 ns. Next come `t1[9][9]` from `i_mnt_q` at -3.782 ns, `arm7_core`
`insn[1]` to `pw_val[7]` at -3.704 ns, and `t1[9]` from `swi_sn` and
`main_bus snoop_wr`. `t1[14][3]` returns at -3.640 ns from `d_mnt_q`.

`pll_hdmi` is -0.280 ns with TNS -0.987 ns and 14 of 500 paths violated,
against -0.285 ns with TNS -0.990 ns and 6 of 500 violated: 0.005 ns and
0.003 ns better on the worst path and TNS, but 8 more paths violate. Its
worst path is `ascal` `o_vpix_inner[1].g[2]` to `o_poly_lum[0]`; next is
`ascal` `o_vcpt_pre2[4]` to `o_state.sDISP` at -0.252 ns.

`raster_engine` is -0.370 ns with 19 of 2,000 paths violated, against
-0.291 ns with 25 of 2,000 violated: 0.079 ns worse on the worst path,
but 6 fewer paths violate. Its worst path is `by[14]` to `bbox_y1[0]`;
next are `by[14]` to `bbox_y1[0]` at -0.322 ns and `by[15]` to
`bbox_y1[0]` at -0.258 ns. Worst hold is +0.242 ns on `pll_hdmi` (was
+0.261 ns on `pll_hdmi`); `emu` hold is +0.243 ns.

Overall setup now fails on `emu`, `pll_hdmi` and `raster_engine`. The row
in `fits.csv` is `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx`.

### Direct tag maintenance muxes on the blkidx tree (2026-12-20)

A further scratch attempt ran on
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt`, a copy of
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx` with the tag
maintenance command and argument muxes driven directly by the active
source. The repository RTL is unchanged: this change exists only in the
scratch tree under `%TEMP%`. `d_tag_cmd`, `d_tag_arg` and `d_tag_mnt`
replace the `sn_now` muxes on the data tag port; `i_tag_cmd`, `i_tag_arg`
and `i_tag_mnt` do the same for the instruction tag port. The `tb_arm9`
bench passes with 161 checks and 0 failures (553 bus reads);
`tb_arm9_cp15`, `tb_arm9_tcm`, `tb_arm9_cache_path`, `tb_arm9_icache`,
`tb_arm9_coherence` and `tb_arm9_snoop_cost` also pass.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,188 of 4,191 LABs (3 spare), 40,766 ALMs, 40,797 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx` | 4,191 | 39,879 | 40,781 | -3.797 | -15,522.417 | -0.280 | +0.242 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt` | 4,188 | 40,766 | 40,797 | -4.019 | -16,037.357 | -0.515 | +0.179 |

Setup slack per clock, in ns:

| clock | blkidx | tagmnt |
|---|---:|---:|
| `emu` | -3.797 | -4.019 |
| `pll_hdmi` | -0.280 | -0.515 |
| `pll_audio` | +30.375 | +31.732 |
| `h2f_user0_clk` | +1.534 | +2.890 |
| `FPGA_CLK1_50` | +5.983 | +5.419 |
| `FPGA_CLK2_50` | +8.206 | +10.883 |
| `FPGA_CLK3_50` | +18.543 | +17.649 |

The requested path is closed: `d_mnt_q` to `d_cache_tag t1[9][9]` does
not appear in the 5,000 worst `emu` paths, whose last slack is -2.674 ns.
The worst `d_mnt_q` path is now `t1[24][5]` at -2.797 ns, at least
1.000 ns better than -3.797 ns. The only remaining `t1[9][9]` path is
from `main_bus snoop_addr[5]` at -2.930 ns.

`emu` setup is -4.019 ns, 0.222 ns worse than blkidx, and TNS is
-16,037.357 ns, 514.940 ns worse than -15,522.417 ns. New worst `emu`
paths are `main_bus snoop_addr[8]` to `arm9_core bus_addr[22]`, `[19]`,
`[17]~DUPLICATE`, `[16]~DUPLICATE`, `[15]`, `[31]` and `[23]` at
-4.019 ns. Next are `snoop_addr[9]` to the same `bus_addr` bits at
-4.014 ns, `arm7_core` `regs[13][28]` to `regs[14][23]` at -4.001 ns and
`arm7_core` `insn[1]~DUPLICATE` to `z` at -3.978 ns.

`pll_hdmi` is -0.515 ns with TNS -2.272 ns and 46 of 500 paths violated,
against -0.280 ns with TNS -0.987 ns and 14 of 500 violated: 0.235 ns and
1.285 ns worse on the worst path and TNS, with 32 more paths violated.
Its worst path is `ascal` `o_vcpt_pre2[8]` to `o_state.sREAD`; next are
`osd` `cnt[1]` to `pixsz[17]` at -0.391 ns and to `pixsz[18]` at
-0.376 ns.

`raster_engine` improves to +0.891 ns with 0 of 2,000 paths violated,
against -0.370 ns with 19 of 2,000 violated: 1.261 ns better on the worst
path and 19 fewer paths violate. Its worst path is `by[14]` to
`bbox_y1[0]`. Worst hold is +0.179 ns on `pll_hdmi` (was +0.242 ns on
`pll_hdmi`); `emu` hold is +0.251 ns.

Overall setup now fails on `emu` and `pll_hdmi`; `raster_engine` passes.
The row in `fits.csv` is
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt`.

### Unconditional fetch address loads on the tagmnt tree (2026-12-20)

A scratch attempt ran on
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb`, a copy
of `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt`. The
repository RTL is unchanged: this change exists only in the scratch tree
under `%TEMP%`. `bus_addr` and `bus_be` now load at the top of `S_FETCH`
instead of only in the miss branch. This makes the `bus_addr` enable
independent of the shared tag read and the fetch hit result. All seven
benches pass: `tb_arm9` 161 checks and 0 failures (553 bus reads),
`tb_arm9_cp15` 45, `tb_arm9_tcm` 20, `tb_arm9_cache_path` 22,
`tb_arm9_icache` 7, `tb_arm9_coherence` 7 and `tb_arm9_snoop_cost` 7.

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,183 of 4,191 LABs (8 spare), 40,633 ALMs, 40,715 registers, 69 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt` | 4,188 | 40,766 | 40,797 | -4.019 | -16,037.357 | -0.515 | +0.179 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb` | 4,183 | 40,633 | 40,715 | -4.776 | -18,331.394 | -0.388 | +0.246 |

Setup slack per clock, in ns:

| clock | tagmnt | snoopb |
|---|---:|---:|
| `emu` | -4.019 | -4.776 |
| `pll_hdmi` | -0.515 | -0.388 |
| `pll_audio` | +31.732 | +33.189 |
| `h2f_user0_clk` | +2.890 | +3.026 |
| `FPGA_CLK1_50` | +5.419 | +4.981 |
| `FPGA_CLK2_50` | +10.883 | +8.733 |
| `FPGA_CLK3_50` | +17.649 | +18.202 |

The requested path is closed: no `snoop_addr` to `bus_addr` path appears
in the 5,000 worst `emu` paths, whose last slack is -2.523 ns. The worst
`snoop_addr` path is now `snoop_addr[7]` to `i_cache_tag t2[13][6]` at
-3.247 ns.

`emu` setup is -4.776 ns, 0.757 ns worse than tagmnt, and TNS is
-18,331.394 ns, 2,294.037 ns worse than -16,037.357 ns. New worst `emu`
paths are `arm7_core regs[14][27]~DUPLICATE` to `n` at -4.776 ns, to
`n~DUPLICATE` at -4.770 ns, to `pw_val[31]` at -4.472 ns and to `z` at
-4.446 ns. Next are `arm7_core insn[1]~DUPLICATE` to `n` at -4.228 ns
and `regs[14][28]` to `n` at -4.142 ns.

`pll_hdmi` improves to -0.388 ns with TNS -0.388 ns and 1 of 500 paths
violated, against -0.515 ns with TNS -2.272 ns and 46 violated: 0.127 ns
and 1.884 ns better on the worst path and TNS, with 45 fewer paths
violated. Its worst path is `ascal` `o_vcpt_pre3[3]` to `o_bibu`.

`raster_engine` is -0.874 ns with 111 paths violated, against +0.891 ns
with 0 violated: 1.765 ns worse on the worst path and 111 more paths
violated. Its worst path is `by[0]` to `bbox_y0[5]`. Worst hold is
+0.246 ns on `emu` (was +0.179 ns on `pll_hdmi`); `pll_hdmi` hold is
+0.256 ns.

Overall setup fails on `emu`, `pll_hdmi` and `raster_engine`. The row in
`fits.csv` is
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb`.

### A split ARM7 multiply on the snoopb tree (2026-12-20)

A further scratch attempt ran on
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb-mul`, a
copy of `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb`.
The repository RTL is unchanged: this change exists only in the scratch
tree under `%TEMP%`. `S_EXEC` captures the multiply operands and
accumulator, a new `S_MP1` state registers the product in `mul_p`, and a
new `S_MP2` state adds the accumulator, sets the flags and writes the
result. The `tb_arm7` bench passes with 43 checks and 0 failures
(177 bus reads).

Map, fit and TimeQuest all run to completion at seed 2. The fit uses
4,191 of 4,191 LABs (0 spare), 41,420 ALMs, 40,919 registers, 67 DSP
blocks and 2,645,039 block memory bits. The fit writes no bitstream, so
the `rbf` column is blank.

| attempt | LABs | ALMs | regs | `emu` setup | TNS | `pll_hdmi` | worst hold |
|---|---:|---:|---:|---:|---:|---:|---:|
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb` | 4,183 | 40,633 | 40,715 | -4.776 | -18,331.394 | -0.388 | +0.246 |
| `cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb-mul` | 4,191 | 41,420 | 40,919 | -3.238 | -9,189.724 | -1.025 | +0.198 |

Setup slack per clock, in ns:

| clock | snoopb | mul |
|---|---:|---:|
| `emu` | -4.776 | -3.238 |
| `pll_hdmi` | -0.388 | -1.025 |
| `pll_audio` | +33.189 | +31.532 |
| `h2f_user0_clk` | +3.026 | +1.744 |
| `FPGA_CLK1_50` | +4.981 | +4.505 |
| `FPGA_CLK2_50` | +8.733 | +7.832 |
| `FPGA_CLK3_50` | +18.202 | +18.109 |

The requested path is closed: no `regs[14][27]` source path appears in
the 5,000 worst `emu` paths, whose last slack is -1.546 ns. The worst
ARM7 path to `n` is now `regs[6][17]~DUPLICATE` to `n` at -1.582 ns, at
least 3.194 ns better than -4.776 ns.

`emu` setup is -3.238 ns, 1.538 ns better than snoopb, and TNS is
-9,189.724 ns, 9,141.670 ns better than -18,331.394 ns. New worst `emu`
paths are `my3[5]` to `boot_menu rgb_o[10]` at -3.238 ns, to `rgb_o[12]`
at -3.235 ns, to `rgb_o[9]` at -3.234 ns and to `rgb_o[8]` at -3.232 ns.
Next are `my3[5]` to `rgb_o[2]` at -3.228 ns, `geometry_engine`
`sn[1]~DUPLICATE` to `sxr[27]` at -3.223 ns and `arm9_core`
`state.S_MEM~DUPLICATE` to `d_cache_tag t2[19][8]` at -3.210 ns.

`pll_hdmi` regresses to -1.025 ns with TNS -25.440 ns and 500 of 500
paths violated, against -0.388 ns with TNS -0.388 ns and 1 violated:
0.637 ns and 25.052 ns worse on the worst path and TNS, with 499 more
paths violated. Its worst path is `ascal` `o_hpix2.r[6]` to
`o_hpixq[2][1].r[6]`.

`raster_engine` improves to +1.562 ns with 0 paths violated, against
-0.874 ns with 111 violated: 2.436 ns better on the worst path and 111
fewer paths violate. Worst hold is +0.198 ns on `pll_hdmi` (was +0.246
ns on `emu`); `emu` hold is +0.245 ns.

Overall setup fails on `emu` and `pll_hdmi`; `raster_engine` passes. The
row in `fits.csv` is
`cand-pipe2-dp-mac-mul-snoop-dp7-rd-msr-c7dec-blkidx-tagmnt-snoopb-mul`.

### The DMA fix tree: seed 4 misses `pll_hdmi` by 1 ps (2026-12-21)

`a535f8a` splits DMA into per-CPU engines, fixes VRAM/WRAM mapping and
scroll/color handling, routes per-CPU display IRQs, keeps `NDS.sv`
declarations before use and adds top-level scanline/display/DMA benches.
The tree fingerprint is `7d0b9b9db743`. The shipped row below is the
release seed 4 fit; the seed 2 fit is its confirmation. Both ran the full
flow -- map, fit, TimeQuest and bitstream -- in the scratch copies
`nds-dmafix-s4` and `nds-dmafix-s2`, and both rows are in `fits.csv`.

`NDS.qsf` does not move: SEED 4, TDS off, effort 8.0, `ALL` processors,
retiming, P and D on. The seed 2 copy changes only `SEED` to 2.

| tree `7d0b9b9db743` | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---|---:|---:|---:|---:|---:|---:|
| both bank writes captured, before the BIOS ROM | 4,172 | 38,938 | 38,150 | -5.241 | -36,303.476 | +0.251 | -0.001 | 4,090,676 |
| `nds-dmafix-s2` | 4,179 | 38,934 | 38,190 | -5.960 | -43,568.883 | +0.254 | +0.448 | 4,030,788 |

Seed 4 uses 4,172 of 4,191 LABs (19 spare), 66 DSP blocks and 2,645,323
block memory bits, and takes 1:03:20. Seed 2 uses 4,179 of 4,191 LABs
(12 spare), the same 66 DSP blocks and 2,645,323 block memory bits, and
takes 1:06:07.

Setup slack per clock, in ns:

| clock | seed 4 | seed 2 |
|---|---:|---:|
| `emu` | -5.241 | -5.960 |
| `pll_hdmi` | -0.001 | +0.448 |
| `h2f_user0_clk` | +3.531 | +2.840 |
| `FPGA_CLK1_50` | +5.880 | +8.658 |
| `FPGA_CLK2_50` | +11.161 | +9.801 |
| `pll_audio` | +14.208 | +14.757 |
| `FPGA_CLK3_50` | +17.662 | +18.794 |

Hold slack per clock, in ns:

| clock | seed 4 | seed 2 |
|---|---:|---:|
| `emu` | +0.251 | +0.254 |
| `pll_hdmi` | +0.262 | +0.272 |
| `pll_audio` | +0.267 | +0.268 |
| `FPGA_CLK1_50` | +0.278 | +0.279 |
| `FPGA_CLK2_50` | +0.355 | +0.335 |
| `h2f_user0_clk` | +0.402 | +0.418 |
| `FPGA_CLK3_50` | +0.469 | +0.465 |

`emu` setup is red at both seeds, -5.241 at seed 4 and -5.960 at seed 2.
`pll_hdmi` is green at seed 2 (+0.448) and red at seed 4 by 0.001 ns,
with TNS -0.001 ns. Worst hold is +0.251 ns on `emu` at seed 4 and
+0.254 ns on `emu` at seed 2. The release therefore stands as the
recorded exception: the shipped row is red at the release seed, so
`area_audit.py --check-shipped` prints the exception beside the matching
row. `tb_nds_top` now also checks the NDS9 HBlank-triggered DMA channel
and passes.

### The real-BIOS tree: 32 M10K and 5 more LABs (2026-12-21)

The working tree after the BIOS ROM block (fingerprint `23f202a0f6b5`)
adds the 16 KB ARM7 and 16 KB ARM9 images, the F3/F4 loaders, per-CPU
BIOS decode, the reset-vector boot and the SWI HLE bypass. Both fits ran
the full flow -- map, fit, TimeQuest and bitstream -- in the scratch
copies `nds-bios-s4` and `nds-bios-s2`, and both rows are in `fits.csv`.
`NDS.qsf` stays at SEED 4, TDS off, effort 8.0, `ALL` processors,
retiming, P and D on. The seed 2 copy changes only `SEED`.

| tree `23f202a0f6b5` | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, BIOS tree | 4,177 | 39,077 | 38,300 | -5.209 | -35,366.224 | +0.249 | -0.088 | 4,110,312 |
| nds-bios-s2 | 4,182 | 39,077 | 38,241 | -5.322 | -39,242.899 | +0.251 | +0.104 | 4,092,920 |

Against the DMA fix tree `7d0b9b9db743` at seed 4, mapping moves as
follows: ALMs needed 38,883 -> 38,879, combinational ALUTs 56,379 ->
56,444 (+65), dedicated logic registers 35,836 -> 35,844 (+8) and block
memory bits 2,645,323 -> 2,907,467 (+262,144); DSP blocks stay at 66.
The `bios_rom` hierarchy itself is 19 ALUTs, 2 registers (the loaded
flags), 262,144 block memory bits and 32 M10K blocks: four 4096 x 16
arrays of 8 M10K each. The first map attempt failed with `Error (276003)`
because all four arrays were left as registers; one registered read per
image pair lets Quartus infer the 32 M10K.

At fit, the seed 4 row uses 4,177 of 4,191 LABs (14 spare), 39,077 ALMs
(93%), 38,300 registers and 375 of 553 RAM blocks (+32 M10K, 327,680
implementation bits). The bitstream grows by 19,636 bytes to 4,110,312.
The four arrays use 262,144 of those 327,680 implementation bits.

Seed 2 uses 4,182 of 4,191 LABs (9 spare), the same 39,077 ALMs, 38,241
registers, 375 RAM blocks and 2,907,467 block memory bits, and writes a
4,092,920-byte rbf; it takes 46:00.

Setup slack per clock, in ns:

| clock | DMA fix, seed 4 | BIOS, seed 4 | BIOS, seed 2 |
|---|---:|---:|---:|
| `emu` | -5.241 | -5.209 | -5.322 |
| `pll_hdmi` | -0.001 | -0.088 | +0.104 |
| `h2f_user0_clk` | +3.531 | +3.584 | +3.386 |
| `FPGA_CLK1_50` | +5.880 | +6.659 | +8.152 |
| `FPGA_CLK2_50` | +11.161 | +11.437 | +11.007 |
| `pll_audio` | +14.208 | +14.789 | +14.585 |
| `FPGA_CLK3_50` | +17.662 | +18.802 | +18.797 |

Hold slack per clock, in ns:

| clock | BIOS, seed 4 | BIOS, seed 2 |
|---|---:|---:|
| `emu` | +0.249 | +0.251 |
| `pll_hdmi` | +0.263 | +0.203 |
| `pll_audio` | +0.279 | +0.283 |
| `h2f_user0_clk` | +0.398 | +0.311 |
| `FPGA_CLK1_50` | +0.315 | +0.353 |
| `FPGA_CLK2_50` | +0.364 | +0.351 |
| `FPGA_CLK3_50` | +0.453 | +0.483 |

`emu` setup is -5.209 ns at seed 4, 0.032 ns better than -5.241, with
TNS -35,366.224 ns (937.252 ns better than -36,303.476); at seed 2 it is
-5.322 ns with TNS -39,242.899 ns. `pll_hdmi` is red at seed 4 by
0.088 ns (-0.088, TNS -0.101) and green at seed 2 (+0.104), so the
shipped row stands as the seed-policy exception: the release seed misses
by 0.088 ns. Worst hold is +0.249 ns on `emu` at seed 4 and +0.203 ns on
`pll_hdmi` at seed 2 (`emu` +0.251). The seed 4 flow takes 51:49 and seed
2 takes 46:00.

### The firmware flash tree: 4,191 of 4,191 LABs (2026-12-21)

The working tree after the 256 KB firmware flash image (fingerprint
`491a57bb1805`) adds `rtl/bus/fw_flash.sv`, the F5 loader, the SPI image
read path and the third requester in `ddr_arb`. Both fits ran the full
flow -- map, fit, TimeQuest and bitstream -- in the scratch copies
`nds-fw-s4` and `nds-fw-s2`, and both rows are in `fits.csv`. `NDS.qsf`
stays at SEED 4, TDS off, effort 8.0, `ALL` processors, retiming, P and
D on. The seed 2 copy changes only `SEED`.

| tree `491a57bb1805` | LABs | ALMs | regs | `emu` setup | TNS | hold | `pll_hdmi` | rbf |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, firmware tree | 4,191 | 41,523 | 39,822 | -6.517 | -23,687.312 | +0.245 | -0.338 | 4,137,856 |
| nds-fw-s2 | 4,191 | 41,538 | 39,810 | -6.663 | -27,370.081 | +0.248 | -0.581 | 4,174,324 |

Against the BIOS tree `23f202a0f6b5` at seed 4, mapping moves as
follows: ALMs needed 38,879 -> 39,096 (+217), combinational ALUTs
56,444 -> 56,686 (+242), dedicated logic registers 35,844 -> 36,076
(+232); block memory bits stay at 2,907,467 and DSP blocks at 66. The
`fw_flash` entity is 47 ALUTs and 227 registers; `ddr_arb` grows from
100 to 124 ALUTs and from 4 to 6 registers, and `nds_spi` from 410 to
426 ALUTs as its `fw_default` table falls from 36 to 25.

At fit, both seeds use 4,191 of 4,191 LABs (none spare), 375 of 553
RAM blocks and 2,907,467 block memory bits. Seed 4 uses 41,523 ALMs
(99%), 39,822 registers and writes a 4,137,856-byte rbf; it takes
48:50. Seed 2 uses 41,538 ALMs (99%), 39,810 registers and writes a
4,174,324-byte rbf; it takes 50:14.

Setup slack per clock, in ns:

| clock | BIOS, seed 4 | fw, seed 4 | fw, seed 2 |
|---|---:|---:|---:|
| `emu` | -5.209 | -6.517 | -6.663 |
| `pll_hdmi` | -0.088 | -0.338 | -0.581 |
| `h2f_user0_clk` | +3.584 | +2.677 | +3.166 |
| `FPGA_CLK1_50` | +6.659 | +7.379 | +7.073 |
| `FPGA_CLK2_50` | +11.437 | +9.844 | +8.491 |
| `pll_audio` | +14.789 | +14.337 | +14.380 |
| `FPGA_CLK3_50` | +18.802 | +17.785 | +18.700 |

Hold slack per clock, in ns:

| clock | fw, seed 4 | fw, seed 2 |
|---|---:|---:|
| `emu` | +0.245 | +0.248 |
| `pll_hdmi` | +0.260 | +0.262 |
| `pll_audio` | +0.419 | +0.361 |
| `FPGA_CLK1_50` | +0.272 | +0.279 |
| `FPGA_CLK2_50` | +0.362 | +0.314 |
| `h2f_user0_clk` | +0.337 | +0.411 |
| `FPGA_CLK3_50` | +0.465 | +0.457 |

`emu` setup is red at both seeds, -6.517 at seed 4 and -6.663 at
seed 2; TNS is -23,687.312 and -27,370.081. `pll_hdmi` is red at both
seeds: -0.338 with TNS -1.288 at seed 4, and -0.581 with TNS -13.400
at seed 2. Worst hold is +0.245 ns on `emu` at seed 4 and +0.248 ns on
`emu` at seed 2. The release therefore stands as the seed-policy
exception, now red at both seeds: it fits with no spare LABs and misses
`pll_hdmi` by 0.338 ns at the release seed. The bitstream grows by
27,544 bytes at seed 4 against the BIOS tree.

### The OSD pin and the ascal rungs (2026-12-22)

The seed-4 worst path had been `osd:hdmi_osd|de1` ->
`osd:hdmi_osd|de2`: 0 logic levels, 5.747 ns of 6.344 ns data
delay in one interconnect hop, skew -0.538 ns. A 27-bit vector
pipeline in `osd.v` gave the same netlist (identical figures at
both seeds), so that change and its bench marker were reverted.

One QSF pin, `FF_X29_Y38_N17`, on a middle stage of that delay
chain removes the path. The pin-only fits (`nds-ff-s2`,
`nds-ff-s4`, tree `629f6f15f542`) ran on the vector `osd.v` tree
with the pin on `rdout2[24]`. The pin was then moved to
`osd:hdmi_osd|de2`, the old RTL name of the same stage, and the
ascal section of `docs/ladder.patch` was applied to `ascal.vhd`
(`o_ce2` port, `o_hcpt_nx`/`o_vcpt_nx`, split `o_pev`, VSCAL on
`o_ce2`, `p_*` output stage; the current patch has since lost the
counter-successor and border-split hunks, see *The ladder, saved*), with
`scaler_out2` wired to `o_ce2`
in `sys_top.v`. The other ladder items (4-processor QSF, `osd.v`
compare cut, OSD input registers) were not applied. The rung fits
(`nds-asc-s2`, `nds-asc-s4`, tree `02174914edc7`) ran on that
tree. All four fits ran the full flow in scratch copies at SEED 4
or SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P and
D on; rows `nds-pin-s2`, `nds-pin-s4`, `nds-rung-s2`, `nds-rung-s4`
are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-pin-s4 | 4,147 | 37,965 | 35,936 | -4.762 | -34,665.190 | +0.249 | +0.249 | -0.220 | 4,087,640 |
| nds-pin-s2 | 4,141 | 37,939 | 35,882 | -5.524 | -40,761.924 | +0.246 | +0.246 | -0.001 | 4,111,136 |
| nds-rung-s4 | 4,190 | 40,315 | 37,430 | -5.141 | -41,753.846 | +0.253 | +0.253 | -0.469 | 4,166,144 |
| nds-rung-s2 | 4,189 | 40,280 | 37,353 | -7.454 | -56,049.190 | +0.247 | +0.214 | -0.433 | 4,128,676 |

The pin-only fits remove the OSD path at both seeds. `pll_hdmi`
TNS is -0.610 at seed 4 (worst path `ascal:ascal|o_acpt4[3]` ->
`ascal:ascal|o_shift[116]`, -0.220 ns) and -0.001 at seed 2
(`ascal:ascal|o_vcpt_pre3[3]` -> `ascal:ascal|o_fload[0]`).
Against the same tree before the pin (seed 4: 4,138 LABs,
`pll_hdmi` -0.350; seed 2: 4,148 LABs, -0.299), the pin adds 9
LABs at seed 4 and saves 7 at seed 2, and cuts the `pll_hdmi` miss
at both seeds.

The rungs make timing worse at both seeds and fill the device:
4,190 of 4,191 LABs at seed 4 (1 free) and 4,189 at seed 2 (2
free), against 4,147 and 4,141 for pin only. ALMs rise 37,965 ->
40,315 at seed 4 and 37,939 -> 40,280 at seed 2; registers rise
35,936 -> 37,430 and 35,882 -> 37,353. `pll_hdmi` falls to -0.469
ns at seed 4 (TNS -0.469, one failing endpoint
`ascal:ascal|o_poly_lum[7]_OTERM11`, worst source
`ascal:ascal|o_vpix_inner[1].r[3]`) and to -0.433 ns at seed 2
(TNS -5.759, `ascal:ascal|o_vsv[0]` -> `ascal:ascal|o_ivsize[8]`).
`emu` setup also regresses: -4.762 -> -5.141 at seed 4 and -5.524
-> -7.454 at seed 2. Hold passes at all clocks at both seeds; the
worst hold is +0.214 ns on `pll_hdmi` at seed 2. Seed 4 takes 46:27
(pin) and 49:16 (rung); seed 2 takes 46:24 and 46:58. The rbf grows
by 78,504 bytes at seed 4 and 17,540 bytes at seed 2.

The ascal rungs were then reverted; `ascal.vhd`, `sys_top.v`,
`osd.v` and `check_osd_align.py` match HEAD. `NDS.qsf` keeps the
pin on `osd:hdmi_osd|de2`. The fits of that reverted tree follow.

### The reverted tree with the pin on `osd:hdmi_osd|de2` (2026-12-23)

After the rungs were reverted, the tree was fitted at both seeds in
scratch copies `nds-cur-s4` and `nds-cur-s2` (tree `9fe7988a766d`),
full flow, SEED 4 or SEED 2, TDS off, effort 8.0, `ALL` processors,
retiming, P and D on. The rows `nds-de2-s4` and `nds-de2-s2` are in
`fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-de2-s4 | 4,147 | 37,965 | 35,936 | -4.762 | -34,665.190 | +0.249 | +0.249 | -0.220 | 4,087,640 |
| nds-de2-s2 | 4,141 | 37,939 | 35,882 | -5.524 | -40,761.924 | +0.246 | +0.246 | -0.001 | 4,111,136 |

The figures match the pin-only rows `nds-pin-s4` and `nds-pin-s2`
in every column. The vector `osd.v` change was a no-op, and the pin
on `de2` is on the same middle stage as the pin on `rdout2[24]`
under the vector RTL, so the netlist is the same. The tree
fingerprint differs because `osd.v` and the pin name differ.

Seed 4 uses 4,147 of 4,191 LABs (44 free), 37,965 ALMs (91%),
35,936 registers and a 4,087,640-byte rbf, in 47:05. Seed 2 uses
4,141 LABs (50 free), 37,939 ALMs (91%), 35,882 registers and a
4,111,136-byte rbf, in 45:17. Worst `pll_hdmi` paths: seed 4
`ascal:ascal|o_acpt4[3]` -> `ascal:ascal|o_shift[116]` at -0.220 ns
(TNS -0.610); seed 2 `ascal:ascal|o_vcpt_pre3[3]` ->
`ascal:ascal|o_fload[0]` at -0.001 ns (TNS -0.001). `emu` setup is
red at both seeds (-4.762 and -5.524); hold passes at all clocks,
worst +0.249 ns at seed 4 and +0.246 at seed 2.

### M4 workarounds: erase row, capture registers, alpha test (2026-12-24)

The tree after the three M4 workarounds was fitted at both seeds from
scratch copies `nds-m4-s4` and `nds-m4-s2` (tree `15d73ee825da`), full
flow, SEED 4 or SEED 2, TDS off, effort 8.0, `ALL` processors, retiming,
P and D on. The rows `nds-m4-s4` and `nds-m4-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-m4-s4 | 4,152 | 38,106 | 36,104 | -4.940 | -36,340.387 | +0.246 | +0.246 | +0.110 | 4,112,012 |
| nds-m4-s2 | 4,101 | 37,987 | 36,073 | -4.345 | -33,129.139 | +0.250 | +0.250 | +0.129 | 4,087,692 |

Seed 4 uses 4,152 of 4,191 LABs (39 free), 38,106 ALMs (91%), 36,104
registers and a 4,112,012-byte rbf, in 57:43. Seed 2 uses 4,101 LABs
(90 free), 37,987 ALMs (91%), 36,073 registers and a 4,087,692-byte
rbf, in 50:07. `pll_hdmi` passes at both seeds (+0.110 ns and +0.129
ns), while `emu` setup is still red (-4.940 and -4.345); hold passes at
all clocks with worst +0.246 ns at seed 4 and +0.250 at seed 2. Against
`nds-de2-s4` and `nds-de2-s2` the workarounds add 141 and 48 ALMs and
168 and 191 registers; seed 4 adds 5 LABs and seed 2 frees 40.

### Strict 1:1 rewrite: SPU capture, alpha wireframe, real erase (2026-12-24)

The working tree after the strict capture, alpha/wireframe and SPI erase
rewrites (tree `0ae86a4d799c`) was fitted at both seeds from scratch
copies `nds-strict2-s4` and `nds-strict2-s2`. Both ran the full flow --
map, fit, TimeQuest and bitstream -- with SEED 4 or SEED 2, TDS off,
effort 8.0, `ALL` processors, retiming, P and D on. The rows
`nds-strict-s4` and `nds-strict-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, strict2 | 4,188 | 39,943 | 38,078 | -5.328 | -24,071.976 | +0.250 | +0.250 | -0.194 | 4,142,076 |
| nds-strict-s2 | 4,183 | 39,970 | 38,051 | -5.988 | -25,621.176 | +0.249 | +0.249 | -0.483 | 4,156,568 |

Seed 4 uses 4,188 of 4,191 LABs (3 free), 39,943 ALMs (95%), 38,078
registers, 61,354 combinational ALUTs and a 4,142,076-byte rbf, in
48:20. Seed 2 uses 4,183 LABs (8 free), 39,970 ALMs (95%), 38,051
registers, 61,356 combinational ALUTs and a 4,156,568-byte rbf, in
47:44. Both keep 66 DSP blocks and 2,910,955 block memory bits.

Setup slack per clock, in ns:

| clock | strict, seed 4 | strict, seed 2 |
|---|---:|---:|
| `emu` | -5.328 | -5.988 |
| `pll_hdmi` | -0.194 | -0.483 |
| `h2f_user0_clk` | +3.275 | +3.043 |
| `FPGA_CLK1_50` | +6.403 | +6.710 |
| `FPGA_CLK2_50` | +7.130 | +10.308 |
| `pll_audio` | +13.578 | +12.267 |
| `FPGA_CLK3_50` | +18.889 | +17.693 |

Hold slack per clock, in ns:

| clock | strict, seed 4 | strict, seed 2 |
|---|---:|---:|
| `emu` | +0.250 | +0.249 |
| `pll_hdmi` | +0.262 | +0.268 |
| `pll_audio` | +0.263 | +0.263 |
| `FPGA_CLK1_50` | +0.404 | +0.366 |
| `FPGA_CLK2_50` | +0.308 | +0.344 |
| `h2f_user0_clk` | +0.414 | +0.415 |
| `FPGA_CLK3_50` | +0.464 | +0.505 |

Against the M4 workarounds tree `15d73ee825da` at seed 4, mapping moves
as follows: ALMs needed 37,991 -> 37,878 (-113), combinational ALUTs
55,381 -> 55,522 (+141), registers 34,177 -> 34,222 (+45); block memory
bits stay at 2,910,955 and DSP blocks at 66. The logic is confined to
`cart_slot` and `main_bus`: `cart_slot` 1,382 -> 1,429 ALUTs and
1,698 -> 1,730 registers; `main_bus` 4,356 -> 4,372 ALUTs and
2,649 -> 2,662 registers; `arm9_core` is 17,231 -> 17,241 ALUTs with
8,158 registers unchanged, `arm7_core` 8,784 -> 8,782 and `engine_a`
8,334 -> 8,323.

At fit the shift is larger: ALMs 38,106 -> 39,943 (+1,837), registers
36,104 -> 38,078 (+1,974), LABs 4,152 -> 4,188 (+36) and
combinational ALUTs 56,631 -> 61,354 (+4,723). Physical synthesis did
far more retiming: 13,085 retimed-register actions against 973 at M4,
100 register duplicates against 14, and an estimated 4,156 ps slack
improvement against 2,397 ps. Most of it lands in `arm9_core` (fit
ALMs 12,859.7 -> 14,647.9, ALUTs 17,968 -> 22,356, registers
8,962 -> 10,519), with smaller growth in `cart_slot` (1,434 -> 1,708
ALUTs, 1,682 -> 1,716 registers), `arm7_core` (2,337 -> 2,667
registers) and `main_bus` (4,365 -> 4,384 ALUTs, 2,960 -> 2,961
registers).

Both seeds fit the device but miss `pll_hdmi`: seed 4 at -0.194 ns
(TNS -1.675, 22 failing endpoints in 100 paths) and seed 2 at -0.483
(TNS -1.096, 3 in 100). `emu` setup is red at both (-5.328 and
-5.988). Hold passes at all clocks with worst +0.250 ns at seed 4 and
+0.249 at seed 2, both on `emu`. Worst `pll_hdmi` paths: seed 4
`ascal:ascal|o_hcpt[2]` -> `ascal:ascal|o_vcpt_pre[8]` (skew -0.476,
data 6.250); seed 2 `ascal:ascal|o_vcpt_pre3[7]` ->
`ascal:ascal|o_fload[1]` (skew -0.472, data 6.543). The release
therefore stands as the seed-policy exception: the shipped seed 4 row
misses `pll_hdmi` and the seed 2 confirmation misses it too.

The label `both bank writes captured` moved to the seed 4 row of that
round; the firmware tree row is `both bank writes captured, firmware
tree`, and the strict5 seed 4 row is `both bank writes captured, ascal
timing`.

### Strict 1:1 rewrite: capture, wireframe and ascal timing (2026-12-24)

The working tree after the DISP3DCNT one-owner model, the SPU capture
FIFO, the span-edge wireframe rule and the ascal timing cleanup (tree
`939c1dae0ca4`) was fitted at both seeds from scratch copies
`nds-strict5-s4` and `nds-strict5-s2`. Both ran the full flow -- map,
fit, TimeQuest and bitstream -- with SEED 4 or SEED 2, TDS off, effort
8.0, `ALL` processors, retiming, P and D on. The rows `nds-strict5-s4`
and `nds-strict5-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, ascal timing | 4,147 | 38,763 | 36,853 | -6.242 | -43,926.189 | +0.257 | +0.257 | -0.288 | 4,142,812 |
| nds-strict5-s2 | 4,143 | 38,854 | 36,945 | -4.860 | -37,597.609 | +0.246 | +0.246 | -0.094 | 4,135,056 |

Seed 4 uses 4,147 of 4,191 LABs (44 free), 38,763 ALMs (92%), 36,853
registers and a 4,142,812-byte rbf, in 48:01. Seed 2 uses 4,143 LABs
(48 free), 38,854 ALMs (93%), 36,945 registers and a 4,135,056-byte
rbf, in 46:28. Both keep 66 DSP blocks and 2,911,012 block memory bits.
Mapping is identical at both seeds: 37,898 ALMs needed, 55,499
combinational ALUTs and 34,178 dedicated logic registers.

Setup slack per clock, in ns:

| clock | strict5, seed 4 | strict5, seed 2 |
|---|---:|---:|
| `emu` | -6.242 | -4.860 |
| `pll_hdmi` | -0.288 | -0.094 |
| `h2f_user0_clk` | +2.658 | +3.079 |
| `FPGA_CLK1_50` | +6.329 | +7.199 |
| `FPGA_CLK2_50` | +7.746 | +10.392 |
| `pll_audio` | +13.220 | +14.282 |
| `FPGA_CLK3_50` | +18.743 | +18.198 |

Hold slack per clock, in ns:

| clock | strict5, seed 4 | strict5, seed 2 |
|---|---:|---:|
| `emu` | +0.257 | +0.246 |
| `pll_hdmi` | +0.257 | +0.258 |
| `pll_audio` | +0.283 | +0.284 |
| `FPGA_CLK1_50` | +0.310 | +0.272 |
| `FPGA_CLK2_50` | +0.269 | +0.311 |
| `h2f_user0_clk` | +0.342 | +0.412 |
| `FPGA_CLK3_50` | +0.474 | +0.458 |

Both seeds fit the device but miss `pll_hdmi`: seed 4 at -0.288 ns
(TNS -4.944, 26 failing endpoints in 100 paths) and seed 2 at -0.094
(TNS -0.496, 6 in 100). `emu` setup is red at both (-6.242 and
-4.860). Hold passes at all clocks. Worst `pll_hdmi` paths: seed 4
`ascal:ascal|o_v_poly_t.g1[17]` -> `ascal:ascal|o_v_poly_pix.g[3]`
(skew -0.824, data 5.996); seed 2 `ascal:ascal|o_h_poly_t.g0[15]` ->
`ascal:ascal|o_h_poly_pix.g[0]` (skew -0.436, data 6.190). The
release therefore stands as the seed-policy exception: the shipped
seed 4 row misses `pll_hdmi` and the seed 2 confirmation misses it too.

Against the strict2 tree `0ae86a4d799c`, seed 4 moves from 4,188 to
4,147 LABs, 39,943 to 38,763 ALMs and 38,078 to 36,853 registers, with
a 736-byte larger rbf; `pll_hdmi` moves from -0.194 to -0.288 and `emu`
from -5.328 to -6.242. Seed 2 moves from 4,183 to 4,143 LABs, 39,970 to
38,854 ALMs and 38,051 to 36,945 registers, with a 21,512-byte smaller
rbf; `pll_hdmi` moves from -0.483 to -0.094 and `emu` from -5.988 to
-4.860.

### Strict ascal timing: both seeds green (2026-12-24)

The working tree after the ascal timing cleanup (fingerprint
`bf13f5f9cef2`) splits the polyphase sum from the bound, makes the
luminance maximum parallel and precomputes the minimum-line flags from
raw `vmin` without an extra register. Both fits ran the full flow --
map, fit, TimeQuest and bitstream -- from fresh scratch copies
`nds-strict6c-s4` and `nds-strict6c-s2`. `NDS.qsf` stays at SEED 4,
TDS off, effort 8.0, `ALL` processors, retiming, P and D on; the seed 2
copy changes only `SEED`. The rows `nds-strict6c-s4` and
`nds-strict6c-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, strict6c | 4,188 | 40,226 | 37,677 | -5.309 | -26,839.174 | +0.251 | +0.251 | +0.279 | 4,077,028 |
| nds-strict6c-s2 | 4,181 | 39,778 | 36,867 | -6.432 | -45,065.626 | +0.246 | +0.162 | +0.027 | 4,103,964 |

Seed 4 uses 4,188 of 4,191 LABs (3 free), 40,226 ALMs (96%), 37,677
registers and a 4,077,028-byte rbf, in 53:16. Seed 2 uses 4,181 LABs
(10 free), 39,778 ALMs (95%), 36,867 registers and a 4,103,964-byte
rbf, in 51:55. Both keep 381 RAM blocks, 66 DSP blocks and 2,911,012
block memory bits. Mapping is identical at both seeds: 37,909 ALMs
needed, 55,459 combinational ALUTs and 34,202 dedicated logic
registers. Against the strict5 tree `939c1dae0ca4`, mapping adds 11
ALMs, removes 40 ALUTs and adds 24 registers.

Setup slack per clock, in ns:

| clock | strict6c, seed 4 | strict6c, seed 2 |
|---|---:|---:|
| `emu` | -5.309 | -6.432 |
| `pll_hdmi` | +0.279 | +0.027 |
| `h2f_user0_clk` | +3.198 | +2.952 |
| `FPGA_CLK1_50` | +5.809 | +7.177 |
| `FPGA_CLK2_50` | +12.030 | +8.982 |
| `pll_audio` | +13.101 | +15.141 |
| `FPGA_CLK3_50` | +18.702 | +18.793 |

Hold slack per clock, in ns:

| clock | strict6c, seed 4 | strict6c, seed 2 |
|---|---:|---:|
| `emu` | +0.251 | +0.246 |
| `pll_hdmi` | +0.256 | +0.162 |
| `pll_audio` | +0.262 | +0.269 |
| `FPGA_CLK1_50` | +0.306 | +0.284 |
| `FPGA_CLK2_50` | +0.373 | +0.400 |
| `h2f_user0_clk` | +0.342 | +0.416 |
| `FPGA_CLK3_50` | +0.460 | +0.463 |

Both seeds close `pll_hdmi`: seed 4 at +0.279 ns and seed 2 at
+0.027 ns, each with TNS 0.000 and 0 failing endpoints in the 100 paths
asked for. `emu` setup is red at both (-5.309 and -6.432). Hold passes
at all clocks; worst hold is +0.251 ns on `emu` at seed 4 and +0.162 ns
on `pll_hdmi` at seed 2. The worst `pll_hdmi` paths in the 100-path
report are:

```text
seed 4  ascal:ascal|altsyncram:o_linf2[0].r[7]__8|altsyncram_m6n1:auto_generated|ram_block1a0~PORT_B_WRITE_ENABLE_REG
     -> ascal:ascal|o_vpix_inner[0].g[6] (skew -2.004, data 4.249)
seed 2  ascal:ascal|o_v_poly_use_adaptive
     -> ascal:ascal|o_h_poly_phase.t1[14] (skew -0.245, data 6.260)
```

The release therefore meets the seed policy at both seeds, with no
exception.

The label `both bank writes captured` moved from the strict5 seed 4 row
to the seed 4 row of this round, then to the strict6f seed 4 row; the
strict5 row is `both bank writes captured, ascal timing` and this row is
`both bank writes captured, strict6c`.

### Rejected 9-bit polyphase sum encoding (2026-12-24)

The next ascal attempt packed each polyphase channel into nine bits before
the sum register (`r,g,b : unsigned(8 DOWNTO 0)`): bit 8 marked the high
clip and bits 7..0 held the data, zeroed on the low clip. The eight-bit
result then needed only the high-clip test. The encoding is exact against
the 12-bit `bits 18 DOWNTO 7` form, and old-vs-new traces match for nearest
and poly. Both fits ran from fresh scratch copies `nds-strict6d-s4` and
`nds-strict6d-s2`; the rows are in `fits.csv`.

It did not recover LAB headroom and it broke `pll_hdmi` at both seeds:

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-strict6d-s4 | 4,189 | 40,156 | 37,793 | -5.740 | -21,161.710 | +0.250 | +0.160 | -0.039 | 4,160,292 |
| nds-strict6d-s2 | 4,191 | 40,232 | 37,777 | -5.302 | -21,839.161 | +0.246 | +0.246 | -0.035 | 4,163,276 |

Seed 4 uses 4,189 of 4,191 LABs (2 free), 40,156 ALMs (96%), 37,793
registers and a 4,160,292-byte rbf, in 51:54. Seed 2 uses all 4,191 LABs,
40,232 ALMs (96%), 37,777 registers and a 4,163,276-byte rbf, in 52:16.
Mapping is identical at both seeds: 37,818 ALMs needed, 55,510
combinational ALUTs and 34,184 dedicated logic registers. Against the
strict6c tree `bf13f5f9cef2`, mapping removes 91 ALMs and 18 registers but
adds 51 ALUTs. Fitting is not better either: seed 4 is one LAB site up
(4,188 to 4,189) and seed 2 ten up (4,181 to 4,191); seed 4 removes 70
ALMs and adds 116 registers, seed 2 adds 454 ALMs and 910 registers. The
rbf grows by 83,264 bytes at seed 4 and 59,312 bytes at seed 2.

Setup `pll_hdmi` is -0.039 ns at seed 4 (TNS -0.039, 1 failing endpoint
in 100 paths) and -0.035 ns at seed 2 (TNS -0.277, 9 in 100). `emu` setup
is red at both (-5.740 and -5.302). Hold passes at all clocks; worst hold
is +0.160 ns on `pll_hdmi` at seed 4 and +0.246 ns on `emu` at seed 2.
The worst `pll_hdmi` paths are the new work after the sum adder and before
the sum register:

```text
seed 4  ascal:ascal|o_h_poly_t.r0[19] -> ascal:ascal|o_h_poly_sum.r[6]
        (skew -0.775, data 5.796)
seed 2  ascal:ascal|o_v_poly_t.g0[17] -> ascal:ascal|o_v_poly_sum.g[0]
        (skew -0.426, data 6.141)
```

The 18 flops saved are not enough to pay for that pre-register clip logic.
The attempt is rejected: ascal is back at `bf13f5f9cef2`, and both strict6c
seeds remain green on `pll_hdmi`.

### Strict6f: 2048-wide scaler line buffers (2026-12-24)

The next ascal-tree change (fingerprint `9f6adf7b032d`) sets the NDS
`ascal` instance's `OHRES` generic to 2048 in `fpga/sys/sys_top.v`. The
old value was 2304, which built four extra 256 x 24-bit line-buffer
tails (`o_linf0` to `o_linf3`) beside the 2048-deep main lines. The new
value removes those tails and their read mux, and drops block memory
from 2,911,012 to 2,886,436 bits and RAM blocks from 381 to 377. The
ascal RTL is unchanged.

This caps the NDS output width at 2048 columns (was 2304). `sys_top`
defaults `WIDTH` to 1920, and the scaler's 2048-wide line buffer covers
active columns 0 to 2047. A requested width above 2048 columns is no
longer supported. The ascal stage bench now takes an `OHRES` generic and
the tool adds `wide1920` and `wide2048` geometries with `OHRES => 2048`;
`python tools/check_ascal_stage.py --modes plain,gapped --geometry
wide1920,wide2048 --stall` runs both widths in a 1:1 clock and a gapped
one, with the frame-buffer stub holding every fourth burst, and requires
an exact active line of that width with moving pixels at both ends, with
synthetic controls that reject a line one tick short or long and a
repeated-edge picture, plus the one-enabled-clock stage delay. No hardware
test drives `OHRES(2048)`.

Both fits ran from fresh scratch copies `nds-strict6f-s4` and
`nds-strict6f-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-strict6f-s4` and
`nds-strict6f-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, strict6f | 4,127 | 38,531 | 36,830 | -6.201 | -41,674.991 | +0.244 | +0.202 | +0.360 | 4,070,500 |
| nds-strict6f-s2 | 4,121 | 38,439 | 36,885 | -5.702 | -41,297.945 | +0.248 | +0.248 | +0.399 | 4,050,860 |

Seed 4 uses 4,127 of 4,191 LABs (64 free), 38,531 ALMs (92%), 36,830
registers and a 4,070,500-byte rbf, in 48:01. Seed 2 uses 4,121 LABs
(70 free), 38,439 ALMs (92%), 36,885 registers and a 4,050,860-byte
rbf, in 49:42. Both keep 377 RAM blocks, 66 DSP blocks and 2,886,436
block memory bits. Mapping is identical at both seeds: 37,853 ALMs
needed, 55,426 combinational ALUTs and 34,188 dedicated logic
registers. Against the strict6c tree `bf13f5f9cef2`, mapping removes 56
ALMs, 33 ALUTs and 14 registers, and removes 24,576 block memory bits.

Setup slack per clock, in ns:

| clock | strict6f, seed 4 | strict6f, seed 2 |
|---|---:|---:|
| `emu` | -6.201 | -5.702 |
| `pll_hdmi` | +0.360 | +0.399 |
| `h2f_user0_clk` | +3.629 | +3.711 |
| `FPGA_CLK1_50` | +6.236 | +6.995 |
| `FPGA_CLK2_50` | +9.490 | +8.772 |
| `pll_audio` | +14.610 | +14.754 |
| `FPGA_CLK3_50` | +18.604 | +18.879 |

Hold slack per clock, in ns:

| clock | strict6f, seed 4 | strict6f, seed 2 |
|---|---:|---:|
| `emu` | +0.244 | +0.248 |
| `pll_hdmi` | +0.202 | +0.256 |
| `pll_audio` | +0.278 | +0.271 |
| `FPGA_CLK1_50` | +0.269 | +0.273 |
| `FPGA_CLK2_50` | +0.335 | +0.318 |
| `h2f_user0_clk` | +0.373 | +0.374 |
| `FPGA_CLK3_50` | +0.461 | +0.449 |

Both seeds close `pll_hdmi`: seed 4 at +0.360 ns and seed 2 at
+0.399 ns, each with TNS 0.000 and 0 failing endpoints in the 100 paths
asked for. `emu` setup is red at both (-6.201 and -5.702). Hold passes
at all clocks; worst hold is +0.202 ns on `pll_hdmi` at seed 4 and
+0.248 ns on `emu` at seed 2. The worst `pll_hdmi` paths in the 100-path
report are:

```text
seed 4  ascal:ascal|o_hpix2.b[2] -> ascal:ascal|o_h_lum_q[4]
        (skew -0.113, data 6.059)
seed 2  ascal:ascal|o_v_poly_use_adaptive
     -> ascal:ascal|o_h_poly_phase.t1[12] (skew -0.255, data 5.878)
```

Against the strict6c tree `bf13f5f9cef2`, seed 4 moves from 4,188 to
4,127 LABs (-61), 40,226 to 38,531 ALMs (-1,695), 37,677 to 36,830
registers (-847) and 4,077,028 to 4,070,500 rbf bytes (-6,528);
`pll_hdmi` moves from +0.279 to +0.360 and `emu` from -5.309 to -6.201.
Seed 2 moves from 4,181 to 4,121 LABs (-60), 39,778 to 38,439 ALMs
(-1,339), 36,867 to 36,885 registers (+18) and 4,103,964 to 4,050,860
rbf bytes (-53,104); `pll_hdmi` moves from +0.027 to +0.399 and `emu`
from -6.432 to -5.702. The extra 61 and 60 free LAB sites are the
headroom recovered this round.

The label `both bank writes captured` moves from the strict6c seed 4 row
to the strict6f seed 4 row. The strict6c row is `both bank writes
captured, strict6c`.


### RTC command bytes and hour format fix (2026-12-25)

The RTC fix tree (fingerprint `18e46a8ff2bb`) makes `nds_rtc` decode the
command bytes real DS software sends and keep the hour register in the
part's own format (GBATEK, melonDS). Command field bits 6:4 use the
forward values: status 1 = 0, alarm 1 = 1, date and time = 2, clock
adjustment = 3, status 2 = 4, alarm 2 = 5, time = 6 and free = 7. Reads
are `0x86`, `0x96`, `0xA6`, `0xB6`, `0xC6`, `0xD6`, `0xE6` and `0xF6`;
writes clear bit 7. Command 1 is three alarm 1 bytes only while status 2
bit 2 is set, and the one-byte shared frequency register (the alarm 1
minute byte) otherwise. Bit 6 of the hour register is PM in both modes:
read-only and set for 12..23 in 24-hour mode, read/write with 12 o'clock
as `00h` in 12-hour mode. A mode switch converts the BCD hour, and the
second tick counts and wraps in the selected mode. No other design input
changed.

Both fits ran from fresh scratch copies `nds-rtcfix-s4` and
`nds-rtcfix-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-rtcfix-s4` and
`nds-rtcfix-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, rtcfix | 4,178 | 39,745 | 37,920 | -5.405 | -19,698.312 | +0.250 | +0.250 | +0.058 | 4,151,432 |
| nds-rtcfix-s2 | 4,176 | 39,511 | 36,764 | -5.284 | -36,878.459 | +0.249 | +0.249 | +0.209 | 4,121,192 |

Seed 4 uses 4,178 of 4,191 LABs (13 free), 39,745 ALMs, 37,920
registers and a 4,151,432-byte rbf, in 54:53. Seed 2 uses 4,176 LABs
(15 free), 39,511 ALMs, 36,764 registers and a 4,121,192-byte rbf, in
52:21. Both keep 377 RAM blocks, 66 DSP blocks and 2,886,436 block
memory bits.

Setup slack per clock, in ns:

| clock | RTC fix, seed 4 | RTC fix, seed 2 |
|---|---:|---:|
| `emu` | -5.405 | -5.284 |
| `pll_hdmi` | +0.058 | +0.209 |
| `h2f_user0_clk` | +2.734 | +3.198 |
| `FPGA_CLK1_50` | +6.861 | +6.804 |
| `FPGA_CLK2_50` | +6.230 | +9.772 |
| `pll_audio` | +14.604 | +14.602 |
| `FPGA_CLK3_50` | +18.814 | +18.482 |

Hold slack per clock, in ns:

| clock | RTC fix, seed 4 | RTC fix, seed 2 |
|---|---:|---:|
| `emu` | +0.250 | +0.249 |
| `pll_hdmi` | +0.260 | +0.251 |
| `pll_audio` | +0.264 | +0.348 |
| `FPGA_CLK1_50` | +0.278 | +0.322 |
| `FPGA_CLK2_50` | +0.394 | +0.338 |
| `h2f_user0_clk` | +0.336 | +0.420 |
| `FPGA_CLK3_50` | +0.461 | +0.457 |

Both seeds close `pll_hdmi`: seed 4 at +0.058 ns and seed 2 at
+0.209 ns. `emu` setup is red at both (-5.405 and -5.284). Hold passes
at all clocks; the worst hold is +0.250 ns on `emu` at seed 4 and
+0.249 ns on `emu` at seed 2. The RTC fix costs 51 LABs at seed 4 and
55 at seed 2 against the strict6f tree `9f6adf7b032d` (4,127 and
4,121).

The label `both bank writes captured` moves from the strict6f seed 4 row
to the RTC fix seed 4 row. The strict6f row is `both bank writes
captured, strict6f`.

### Firmware default touch calibration fix (2026-12-26)

The firmware default tree (fingerprint `46a654006bef`) fixes the
synthesised user-settings data in `fw_default` (generated by
`tools/gen_fw_default.py`). The second touch calibration point now stores
screen X2 = 254 and ADC Y2 = `0x0B64` (pixel 190) instead of screen X2 =
190 and ADC Y2 = `0x0EE4`; the header comments give the real values
(`0x010E` at pixel 1, `0x0EE4` and `0x0B64` at pixel 254 and 190). The
extended area `0x74..0xFF` stays erased: the CRC at `0xFE` over the
FF-filled area is gone. `tb_spi` reads both calibration points in full
and checks that all 140 extended-area bytes stay `FFh`. No logic outside
`fw_default`'s constants changed.

Both fits ran from fresh scratch copies `nds-fwcal-s4` and `nds-fwcal-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-fwcal-s4` and `nds-fwcal-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, fwcal | 4,176 | 40,137 | 37,828 | -5.257 | -25,929.171 | +0.249 | +0.200 | +0.163 | 4,147,492 |
| nds-fwcal-s2 | 4,184 | 40,087 | 37,690 | -5.241 | -23,276.332 | +0.248 | +0.242 | +0.262 | 4,130,328 |

Seed 4 uses 4,176 of 4,191 LABs (15 free), 40,137 ALMs, 37,828 registers
and a 4,147,492-byte rbf, in 51:54. Seed 2 uses 4,184 LABs (7 free),
40,087 ALMs, 37,690 registers and a 4,130,328-byte rbf, in 52:16. Both
keep 377 RAM blocks, 66 DSP blocks and 2,886,436 block memory bits.

Setup slack per clock, in ns:

| clock | calibration fix, seed 4 | calibration fix, seed 2 |
|---|---:|---:|
| `emu` | -5.257 | -5.241 |
| `pll_hdmi` | +0.163 | +0.262 |
| `h2f_user0_clk` | +3.169 | +3.484 |
| `FPGA_CLK1_50` | +6.115 | +5.991 |
| `FPGA_CLK2_50` | +11.780 | +9.702 |
| `pll_audio` | +13.339 | +14.013 |
| `FPGA_CLK3_50` | +18.246 | +17.448 |

Hold slack per clock, in ns:

| clock | calibration fix, seed 4 | calibration fix, seed 2 |
|---|---:|---:|
| `emu` | +0.249 | +0.248 |
| `pll_hdmi` | +0.200 | +0.263 |
| `pll_audio` | +0.269 | +0.257 |
| `FPGA_CLK1_50` | +0.278 | +0.268 |
| `FPGA_CLK2_50` | +0.271 | +0.242 |
| `h2f_user0_clk` | +0.354 | +0.341 |
| `FPGA_CLK3_50` | +0.517 | +0.516 |

Both seeds close `pll_hdmi`: seed 4 at +0.163 ns and seed 2 at +0.262
ns. `emu` setup is red at both (-5.257 and -5.241). Hold passes at all
clocks; the worst hold is +0.200 ns on `pll_hdmi` at seed 4 and +0.242
ns on `FPGA_CLK2_50` at seed 2. Against the RTC fix tree `18e46a8ff2bb`
(4,178 LABs at seed 4, 4,176 at seed 2), seed 4 gives up 2 LABs and seed
2 gains 8; the changed ROM constants move the ALM count by +392 and
+576.

The label `both bank writes captured` moves from the RTC fix seed 4 row
to the calibration fix seed 4 row. The RTC fix row is `both bank writes
captured, rtcfix`.

### TSC2046 conversion mode and temperature channels (2026-12-26)

The TSC2046 tree (fingerprint `d8b5dcca5377`) decodes command bit 3
(conversion mode) and bit 2 (reference select) in `spi.sv`. An 8-bit
conversion returns the top 8 bits of the 12-bit word with the low nibble
zeroed, so the 8-bit result sits right after the dummy bit in the same
16-bit reply stream. Differential mode defines only channels 1, 3, 4 and
5 (Y, Z1, Z2, X); the single-ended-only channels (temperature 0 and 7,
battery, AUX) read `FFFh` in differential mode. The temperature channels
now model a 25 C diode pair: TEMP0 = `2E9h` (600 mV against the DS's
3.3 V reference) and TEMP1 = `378h` (the same diode at 91x current; the
143-LSB gap reads about 300 K by GBATEK's uncalibrated formula). `tb_spi`
checks the temperature readings, differential gating and 8-bit replies.
The README touchscreen paragraph is updated to match.

Both fits ran from fresh scratch copies `nds-tsc-s4` and `nds-tsc-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-tsc-s4` and `nds-tsc-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, tsc | 4,186 | 40,189 | 37,559 | -4.901 | -31,411.267 | +0.245 | +0.245 | +0.078 | 4,110,924 |
| nds-tsc-s2 | 4,184 | 40,163 | 37,443 | -5.573 | -33,417.899 | +0.163 | +0.163 | +0.345 | 4,136,476 |

Seed 4 uses 4,186 of 4,191 LABs (5 free), 40,189 ALMs, 37,559 registers
and a 4,110,924-byte rbf, in 50:45. Seed 2 uses 4,184 LABs (7 free),
40,163 ALMs, 37,443 registers and a 4,136,476-byte rbf, in 50:22. Both
keep 377 RAM blocks, 66 DSP blocks and 2,886,436 block memory bits.

Setup slack per clock, in ns:

| clock | TSC2046 fix, seed 4 | TSC2046 fix, seed 2 |
|---|---:|---:|
| `emu` | -4.901 | -5.573 |
| `pll_hdmi` | +0.078 | +0.345 |
| `h2f_user0_clk` | +3.658 | +3.484 |
| `FPGA_CLK1_50` | +6.976 | +6.729 |
| `FPGA_CLK2_50` | +11.388 | +10.854 |
| `pll_audio` | +12.914 | +13.259 |
| `FPGA_CLK3_50` | +18.459 | +18.523 |

Hold slack per clock, in ns:

| clock | TSC2046 fix, seed 4 | TSC2046 fix, seed 2 |
|---|---:|---:|
| `emu` | +0.245 | +0.163 |
| `pll_hdmi` | +0.254 | +0.163 |
| `pll_audio` | +0.298 | +0.293 |
| `FPGA_CLK1_50` | +0.270 | +0.339 |
| `FPGA_CLK2_50` | +0.341 | +0.273 |
| `h2f_user0_clk` | +0.417 | +0.380 |
| `FPGA_CLK3_50` | +0.515 | +0.474 |

Both seeds close `pll_hdmi`: seed 4 at +0.078 ns and seed 2 at +0.345
ns. `emu` setup is red at both (-4.901 and -5.573). Hold passes at all
clocks; the worst hold is +0.245 ns on `emu` at seed 4 and +0.163 ns on
`emu` and `pll_hdmi` at seed 2. Against the calibration fix tree
`46a654006bef` (4,176 LABs at seed 4, 4,184 at seed 2), seed 4 grows by
10 LABs and seed 2 keeps the same count; the ALM counts move by +52 and
+76.

The label `both bank writes captured` moves from the calibration fix seed
4 row to the TSC2046 fix seed 4 row. The calibration fix row is `both
bank writes captured, fwcal`.

### Save families, real-BIOS doc and clock constants (2026-12-26)

The save families tree (fingerprint `674d21193271`) adds the missing
save chips to the model, probe and erase engine, widens the OSD save row
to 12 entries, refreshes `docs/real-bios-boot.md` to the fitted tree,
and corrects the clock constants to the GBATEK rates and dividers. The
`save_spi` rewrite, the 4-bit probe and the 4-bit save records are
smaller than the 7-entry version they replace, so the fit drops.

Both fits ran from fresh scratch copies `nds-save-s4` and `nds-save-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-save-s4` and `nds-save-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, save families | 4,126 | 38,430 | 36,117 | -5.185 | -39,285.714 | +0.244 | +0.183 | +0.171 | 4,086,560 |
| nds-save-s2 | 4,112 | 38,390 | 36,088 | -5.298 | -36,846.917 | +0.249 | +0.249 | +0.311 | 4,090,008 |

Seed 4 uses 4,126 of 4,191 LABs (65 free), 38,430 ALMs, 36,117
registers and a 4,086,560-byte rbf, in 47:43. Seed 2 uses 4,112 LABs
(79 free), 38,390 ALMs, 36,088 registers and a 4,090,008-byte rbf, in
48:49. Both keep 377 RAM blocks, 66 DSP blocks and 2,886,436 block
memory bits.

Setup slack per clock, in ns:

| clock | save families, seed 4 | save families, seed 2 |
|---|---:|---:|
| `emu` | -5.185 | -5.298 |
| `pll_hdmi` | +0.171 | +0.311 |
| `h2f_user0_clk` | +3.803 | +2.831 |
| `FPGA_CLK1_50` | +6.078 | +6.862 |
| `FPGA_CLK2_50` | +10.578 | +10.417 |
| `pll_audio` | +14.292 | +14.414 |
| `FPGA_CLK3_50` | +18.810 | +18.485 |

Hold slack per clock, in ns:

| clock | save families, seed 4 | save families, seed 2 |
|---|---:|---:|
| `emu` | +0.244 | +0.249 |
| `pll_hdmi` | +0.183 | +0.254 |
| `pll_audio` | +0.269 | +0.274 |
| `FPGA_CLK1_50` | +0.344 | +0.368 |
| `FPGA_CLK2_50` | +0.338 | +0.353 |
| `h2f_user0_clk` | +0.416 | +0.419 |
| `FPGA_CLK3_50` | +0.387 | +0.502 |

Both seeds close `pll_hdmi`: seed 4 at +0.171 ns and seed 2 at +0.311
ns. `emu` setup is red at both (-5.185 and -5.298). Hold passes at all
clocks; the worst hold is +0.183 ns on `pll_hdmi` at seed 4 and +0.249
ns on `emu` at seed 2. Against the TSC2046 fix tree `d8b5dcca5377`
(4,186 LABs at seed 4, 4,184 at seed 2), seed 4 drops 60 LABs and seed 2
drops 72; the ALM counts move by -1,759 and -1,773.

The label `both bank writes captured` moves from the TSC2046 fix seed 4
row to the save families seed 4 row. The TSC2046 fix row is `both bank
writes captured, tsc`.

### OSD save-type mapping (2026-12-26)

The save-type mapping tree (fingerprint `93c8bed0e803`) adds
`rtl/cart/save_type_map.sv` and wires the OSD row's option index into the
internal chip code. Until now the 12-entry menu order was read as the
internal code order, so most choices seeded the wrong part. Both save
benches now drive the real OSD option indices, and `tb_save_probe` sweeps
all 12 options through the mapping, chip and probe.

Both fits ran from fresh scratch copies `nds-map-s4` and `nds-map-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-map-s4` and `nds-map-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, save-type mapping | 4,183 | 39,908 | 37,100 | -5.359 | -31,891.937 | +0.253 | +0.253 | +0.202 | 4,105,804 |
| nds-map-s2 | 4,187 | 39,982 | 37,173 | -5.602 | -34,210.071 | +0.244 | +0.244 | +0.128 | 4,126,040 |

Seed 4 uses 4,183 of 4,191 LABs (8 free), 39,908 ALMs, 37,100
registers and a 4,105,804-byte rbf, in 1:02:44. Seed 2 uses 4,187 LABs
(4 free), 39,982 ALMs, 37,173 registers and a 4,126,040-byte rbf, in
0:55:39. Both keep 377 RAM blocks, 66 DSP blocks and 2,886,436 block
memory bits.

Setup slack per clock, in ns:

| clock | save-type mapping, seed 4 | save-type mapping, seed 2 |
|---|---:|---:|
| `emu` | -5.359 | -5.602 |
| `pll_hdmi` | +0.202 | +0.128 |
| `h2f_user0_clk` | +2.980 | +4.078 |
| `FPGA_CLK1_50` | +6.923 | +5.903 |
| `FPGA_CLK2_50` | +9.132 | +11.081 |
| `pll_audio` | +15.099 | +15.079 |
| `FPGA_CLK3_50` | +18.482 | +18.009 |

Hold slack per clock, in ns:

| clock | save-type mapping, seed 4 | save-type mapping, seed 2 |
|---|---:|---:|
| `emu` | +0.253 | +0.244 |
| `pll_hdmi` | +0.259 | +0.256 |
| `pll_audio` | +0.263 | +0.260 |
| `FPGA_CLK1_50` | +0.276 | +0.343 |
| `FPGA_CLK2_50` | +0.325 | +0.348 |
| `h2f_user0_clk` | +0.396 | +0.388 |
| `FPGA_CLK3_50` | +0.469 | +0.513 |

Both seeds close `pll_hdmi`: seed 4 at +0.202 ns and seed 2 at +0.128
ns. `emu` setup is red at both (-5.359 and -5.602). Hold passes at all
clocks; the worst hold is +0.253 ns on `emu` at seed 4 and +0.244 ns on
`emu` at seed 2. Against the save families tree `674d21193271` (4,126
LABs at seed 4, 4,112 at seed 2), seed 4 grows by 57 LABs and seed 2 by
75; the ALM counts move by +1,478 and +1,592. The fit is much fuller:
8 free LABs at seed 4 and 4 at seed 2, against 65 and 79 before.

The label `both bank writes captured` moves from the save-type mapping
seed 4 row to the SD save-image seed 4 row. The save-type mapping row is
`both bank writes captured, save-type mapping`.

### SD save-image write-back (2026-12-27)

The SD save-image tree (fingerprint `45aa07392c6d`) replaces the upload
request experiment with the stock SD save-image path:
`saves/NDS/<rom>.sav` is mounted on slot 0 (`P1FS1,NDS;`), the first
64 KB loads into the chip on mount, and **Save save data** (status 122)
writes all 128 512-byte sectors back through `sd_*`. `save_file` keeps a
256 x 16 sector buffer that infers as one 4,096-bit block RAM (`sec_buf`),
and `cart_slot` stops probe, erase and a new save while the file engine
is busy.

Both fits ran from fresh scratch copies `nds-sd-s4` and `nds-sd-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-sd-s4` and `nds-sd-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, SD save image | 4,162 | 39,152 | 36,975 | -5.357 | -41,249.714 | +0.249 | +0.246 | +0.197 | 4,130,400 |
| nds-sd-s2 | 4,162 | 39,202 | 37,211 | -5.382 | -38,693.152 | +0.250 | +0.250 | +0.424 | 4,104,208 |

Seed 4 uses 4,162 of 4,191 LABs (29 free), 39,152 ALMs, 36,975
registers and a 4,130,400-byte rbf, in 1:05:37. Seed 2 uses 4,162 LABs
(29 free), 39,202 ALMs, 37,211 registers and a 4,104,208-byte rbf, in
1:07:13. Both keep 378 RAM blocks, 66 DSP blocks and 2,890,532 block
memory bits.

Setup slack per clock, in ns:

| clock | SD save image, seed 4 | SD save image, seed 2 |
|---|---:|---:|
| `emu` | -5.357 | -5.382 |
| `pll_hdmi` | +0.197 | +0.424 |
| `h2f_user0_clk` | +2.916 | +3.784 |
| `FPGA_CLK1_50` | +6.747 | +5.920 |
| `FPGA_CLK2_50` | +9.987 | +10.773 |
| `pll_audio` | +16.020 | +15.346 |
| `FPGA_CLK3_50` | +18.823 | +18.793 |

Hold slack per clock, in ns:

| clock | SD save image, seed 4 | SD save image, seed 2 |
|---|---:|---:|
| `emu` | +0.249 | +0.250 |
| `pll_hdmi` | +0.246 | +0.257 |
| `pll_audio` | +0.265 | +0.275 |
| `FPGA_CLK1_50` | +0.276 | +0.300 |
| `FPGA_CLK2_50` | +0.313 | +0.321 |
| `h2f_user0_clk` | +0.362 | +0.418 |
| `FPGA_CLK3_50` | +0.456 | +0.447 |

Both seeds close `pll_hdmi`: seed 4 at +0.197 ns and seed 2 at +0.424
ns. `emu` setup is red at both (-5.357 and -5.382). Hold passes at all
clocks; the worst hold is +0.246 ns on `pll_hdmi` at seed 4 and +0.250
ns on `emu` at seed 2. Against the save-type mapping tree `93c8bed0e803`
(4,183 LABs at seed 4, 4,187 at seed 2), seed 4 drops 21 LABs and seed 2
drops 25; the ALM counts move by -756 and -780. The sector buffer adds
one RAM block and 4,096 block memory bits at both seeds.

### Save write-back reset, slot guard and word prime (2026-12-27)

The write-back fix tree (fingerprint `34158831125e`) keeps the SD
save-image path and fixes three issues found in review. `save_file` keeps
the mounted image and its ready state across a core reset, because Main
does not remount it, and a reset during a load restarts the copy from
sector 0. `cart_slot` blocks **Save save data** while `boot_slot` differs
from `wr_slot`, the slot of the most recent F1 load, so a boot-menu slot
switch cannot write into another game's `.sav`. `save_file` holds the
sector buffer read on word 0 while a save request is offered, so word 0
is on `sd_buff_din` before the host answers with `sd_ack`.

Both fits ran from fresh scratch copies `nds-fix-s4` and `nds-fix-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-fix-s4` and `nds-fix-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, write-back fix | 4,161 | 38,975 | 37,103 | -5.010 | -35,807.583 | +0.251 | +0.239 | +0.232 | 4,108,824 |
| nds-fix-s2 | 4,138 | 38,928 | 37,076 | -5.094 | -33,682.628 | +0.240 | +0.209 | +0.455 | 4,105,876 |

Seed 4 uses 4,161 of 4,191 LABs (30 free), 38,975 ALMs, 37,103
registers and a 4,108,824-byte rbf, in 1:07:05. Seed 2 uses 4,138 LABs
(53 free), 38,928 ALMs, 37,076 registers and a 4,105,876-byte rbf, in
1:05:14. Both keep 378 RAM blocks, 66 DSP blocks and 2,890,532 block
memory bits.

Setup slack per clock, in ns:

| clock | write-back fix, seed 4 | write-back fix, seed 2 |
|---|---:|---:|
| `emu` | -5.010 | -5.094 |
| `pll_hdmi` | +0.232 | +0.455 |
| `h2f_user0_clk` | +3.501 | +4.059 |
| `FPGA_CLK1_50` | +6.128 | +4.688 |
| `FPGA_CLK2_50` | +11.302 | +12.182 |
| `pll_audio` | +14.378 | +13.780 |
| `FPGA_CLK3_50` | +17.818 | +15.542 |

Hold slack per clock, in ns:

| clock | write-back fix, seed 4 | write-back fix, seed 2 |
|---|---:|---:|
| `emu` | +0.251 | +0.240 |
| `pll_hdmi` | +0.253 | +0.209 |
| `pll_audio` | +0.277 | +0.259 |
| `FPGA_CLK1_50` | +0.361 | +0.280 |
| `FPGA_CLK2_50` | +0.239 | +0.363 |
| `h2f_user0_clk` | +0.410 | +0.382 |
| `FPGA_CLK3_50` | +0.523 | +0.466 |

Both seeds close `pll_hdmi`: seed 4 at +0.232 ns and seed 2 at +0.455
ns. `emu` setup is red at both (-5.010 and -5.094). Hold passes at all
clocks; the worst hold is +0.239 ns on `FPGA_CLK2_50` at seed 4 and
+0.209 ns on `pll_hdmi` at seed 2. Against the SD save-image tree
`45aa07392c6d` (4,162 LABs at both seeds), seed 4 drops 1 LAB and 177
ALMs; seed 2 drops 24 LABs and 274 ALMs.

The label `both bank writes captured` moves from the SD save-image
seed 4 row to the write-back fix seed 4 row. The SD save-image row is
`both bank writes captured, SD save image`; the write-back row keeps the
write-back fix label below when the read-only guard takes the label.

### Read-only save guard and hps_io timing bench (2026-12-27)

The read-only guard tree (fingerprint `d8aa4442ae73`) latches
`img_readonly` with the mount pulse in `save_file`, so a read-only mounted
image still loads into the chip but refuses `save_go`; `cart_slot` also
blocks `save_ready` while the flag is set. The flag survives a core reset
and clears on a writable remount. A new bench, `tb_hps_io_sd`, copies the
`hps_io` SD mailbox decode and its 3-cycle `b_wr` write pipeline, the
registered `sd_buff_din` read, and `sys_top`'s GPIO synchronizer and
acknowledge handshake to exercise the 0x17 load and 0x18 save paths with
the real `save_file` and `save_spi`.

Both fits ran from fresh scratch copies `nds-ro-s4` and `nds-ro-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-ro-s4` and `nds-ro-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, read-only guard | 4,139 | 39,019 | 37,277 | -5.109 | -34,593.620 | +0.252 | +0.160 | -0.165 | 4,134,220 |
| nds-ro-s2 | 4,135 | 39,068 | 37,240 | -5.323 | -32,370.615 | +0.250 | +0.250 | +0.081 | 4,091,968 |

Seed 4 uses 4,139 of 4,191 LABs (52 free), 39,019 ALMs, 37,277
registers and a 4,134,220-byte rbf, in 1:14:26. Seed 2 uses 4,135 LABs
(56 free), 39,068 ALMs, 37,240 registers and a 4,091,968-byte rbf, in
1:14:28. Both keep 378 RAM blocks, 66 DSP blocks and 2,890,532 block
memory bits.

Setup slack per clock, in ns:

| clock | read-only guard, seed 4 | read-only guard, seed 2 |
|---|---:|---:|
| `emu` | -5.109 | -5.323 |
| `pll_hdmi` | -0.165 | +0.081 |
| `h2f_user0_clk` | +2.483 | +3.613 |
| `FPGA_CLK1_50` | +7.758 | +7.579 |
| `FPGA_CLK2_50` | +9.505 | +11.647 |
| `pll_audio` | +13.932 | +14.466 |
| `FPGA_CLK3_50` | +18.815 | +18.458 |

Hold slack per clock, in ns:

| clock | read-only guard, seed 4 | read-only guard, seed 2 |
|---|---:|---:|
| `emu` | +0.252 | +0.250 |
| `pll_hdmi` | +0.160 | +0.256 |
| `pll_audio` | +0.271 | +0.266 |
| `FPGA_CLK1_50` | +0.279 | +0.304 |
| `FPGA_CLK2_50` | +0.276 | +0.356 |
| `h2f_user0_clk` | +0.415 | +0.409 |
| `FPGA_CLK3_50` | +0.490 | +0.499 |

Seed 4 leaves `pll_hdmi` red at -0.165 ns; seed 2 closes it at +0.081
ns, so the seed confirmation is red and the gate records the standing
exception. `emu` setup is red at both (-5.109 and -5.323). Hold passes at
all clocks; the worst hold is +0.160 ns on `pll_hdmi` at seed 4 and
+0.250 ns on `emu` at seed 2. Against the write-back fix tree
`34158831125e` (4,161 LABs at seed 4, 4,138 at seed 2), seed 4 drops 22
LABs and adds 44 ALMs; seed 2 drops 3 LABs and adds 140 ALMs. The label
`both bank writes captured` moves from the write-back fix row to this
read-only guard seed 4 row; it moves again to the split-luminance row
below, and this row is `both bank writes captured, read-only guard`.

### Split horizontal luminance (2026-12-27)

The split-luminance tree (fingerprint `ecf9029839e8`) keeps the read-only
save guard and changes how `ascal` computes the horizontal polyphase
luminance with `ADAPTIVE => true`. `o_h_lum_q` now stores `max(r,g)` of
the selected pixel at C2; `PolyFetch` finishes
`max(o_h_lum_q, selected_b_from_o_hpixq(2))` into the existing
`o_poly_lum`, and the select uses `o_hfrac(3)(left)` at the next stage.
The change adds no flops. A first attempt retimed `o_hpix_sel` through a
24-bit register; it added about 46 LABs and failed both seeds, so it was
reverted and removed from the ledger.

Both fits ran from fresh scratch copies `nds-lum-s4` and `nds-lum2-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on). The rows `nds-lum-s4` and `nds-lum2-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured, split luminance | 4,191 | 40,350 | 37,675 | -5.271 | -35,270.626 | +0.247 | +0.247 | +0.171 | 4,082,684 |
| nds-lum-s2 | 4,191 | 40,425 | 37,735 | -4.954 | -33,828.799 | +0.247 | +0.247 | +0.365 | 4,194,344 |

Seed 4 uses 4,191 of 4,191 LABs (0 free), 40,350 ALMs, 37,675
registers and a 4,082,684-byte rbf, in 1:09:40. Seed 2 uses 4,191 LABs
(0 free), 40,425 ALMs, 37,735 registers and a 4,194,344-byte rbf, in
1:16:29. Both keep 378 RAM blocks, 66 DSP blocks and 2,890,532 block
memory bits.

Setup slack per clock, in ns:

| clock | split luminance, seed 4 | split luminance, seed 2 |
|---|---:|---:|
| `emu` | -5.271 | -4.954 |
| `pll_hdmi` | +0.171 | +0.365 |
| `h2f_user0_clk` | +3.271 | +3.094 |
| `FPGA_CLK1_50` | +6.184 | +6.425 |
| `FPGA_CLK2_50` | +10.128 | +8.810 |
| `pll_audio` | +14.427 | +14.471 |
| `FPGA_CLK3_50` | +17.616 | +16.305 |

Hold slack per clock, in ns:

| clock | split luminance, seed 4 | split luminance, seed 2 |
|---|---:|---:|
| `emu` | +0.247 | +0.247 |
| `pll_hdmi` | +0.257 | +0.249 |
| `pll_audio` | +0.277 | +0.255 |
| `FPGA_CLK1_50` | +0.307 | +0.334 |
| `FPGA_CLK2_50` | +0.352 | +0.398 |
| `h2f_user0_clk` | +0.417 | +0.379 |
| `FPGA_CLK3_50` | +0.609 | +0.534 |

Both seeds close `pll_hdmi`: seed 4 at +0.171 ns and seed 2 at +0.365
ns, so the seed confirmation is green. `emu` setup is red at both
(-5.271 and -4.954). Hold passes at all clocks; the worst hold is
+0.247 ns on `emu` at both seeds. Against the read-only guard tree
`d8aa4442ae73` (4,139 LABs at seed 4, 4,135 at seed 2), both seeds fill
the device at 4,191 LABs: seed 4 grows by 52 LABs and seed 2 by 56,
and the ALM counts move by +1,331 and +1,357. The worst `pll_hdmi` path
at seed 4 runs from a shift-taps `ram_block5a0` block to
`osd:hdmi_osd|osd_en[1]`, with 0 failing endpoints in 100 paths; seed
2 runs from `osd:hdmi_osd|osd_de[2]` to `osd:hdmi_osd|osd_mux`, also 0
failing endpoints in 100 paths. The label `both bank writes captured`
moves from the read-only guard seed 4 row to this split-luminance seed
4 row, and then to the RTC audit row below; this row is
`both bank writes captured, split luminance`.

### RTC audit and timing closure (2026-12-30)

The RTC audit tree (fingerprint `2f90f73dbecc`) completes the S-35180
model against GBATEK and closes timing at both seeds. `nds_rtc` now
takes the BCD tens digit into the leap-year test, so 2030 is not leap
and 2032 is; 2099 wraps to 2000. It checks the command's fixed nibble
0110 and ignores a bad command until chip select drops. The port
returns its direction and unused latches `[7:3]` as written. A
software reset returns the chip to 2000-01-01 00:00:00 and keeps the
mode and general-purpose bits of that write. Alarms 1 and 2 compare
day, hour and minute when bit 7 of each field is set (clear is a
wildcard); a match on a minute change sets status 1 bit 4 or 5 and
pulls the shared `/INT` low for that minute. INT1's per-minute edge and
steady 1/2 modes are modelled at one-second resolution, with steady 2
stretched to its first second. Status 1 reads return and clear the
auto-cleared flags. The selected-frequency and 32 kHz outputs are not
modelled. `tb_rtc` checks these cases and passes.

The same tree carries the CPU, cache and bus fixes found while closing
timing. The ARM9 now handles an immediate carry rotate by zero and the
high-word read through `rp_id`/`dw_hi`; SWP and long multiply writes
use deferred slots (`pw2_*`, `WREG_P2`). Low-register operand muxes
(`rp_a_lo`, `rp_b_lo`) and equality compares in the Thumb ALU and
high-register compare shorten the zero-flag cone, and a `dont_merge`
guard keeps the `z` net from being retimed. The Thumb conditional
branch and `S_FETCH` `bus_rd` assignments sit at the end of the `ce`
block. `NDS.sdc` marks the state-exclusive `sdt_base`/`sdt_off` paths
into `d_cache_tag` as false paths. The cache tag installs on the clock
after the probe and cancels a pending install on invalidation; the
snoop is captured on the write cycle and presented on the next free
cycle. `main_bus` registers the granted request and the response, the
boot menu character lookup and OBJ pixel write are retimed, and
`ascal`'s `o_vacpt_gt`/`o_vacpt_eq` use direct independent unsigned
comparisons against `ivsize_v`, with `o_vacpt` and `ivsize_v` fed
through variables. A first ascal attempt that precomputed both current
and incremented comparisons was fitted and rejected: it missed
`pll_hdmi` at both seeds (-0.279 ns at seed 4 from `o_vsv[0]` to
`o_vacpt_eq`, -0.006 ns at seed 2 in the OSD), so it was reverted and
not recorded.

Both fits ran from fresh scratch copies `nds-emu-rtc10-s4` and
`nds-emu-rtc10-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-rtc-s4` and
`nds-rtc-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-rtc-s4 | 4,147 | 37,602 | 37,058 | +0.152 | 0.000 | +0.248 | +0.248 | +0.436 | 4,019,448 |
| nds-rtc-s2 | 4,143 | 37,651 | 37,070 | +0.072 | 0.000 | +0.251 | +0.251 | +0.299 | 4,049,216 |

Seed 4 uses 4,147 of 4,191 LABs (44 free), 37,602 ALMs, 37,058
registers and a 4,019,448-byte rbf, in 1:15:06. Seed 2 uses 4,143 LABs
(48 free), 37,651 ALMs, 37,070 registers and a 4,049,216-byte rbf, in
1:14:48. Both keep 378 RAM blocks, 59 DSP blocks and 2,890,532 block
memory bits.

Setup slack per clock, in ns:

| clock | RTC audit, seed 4 | RTC audit, seed 2 |
|---|---:|---:|
| `emu` | +0.152 | +0.072 |
| `pll_hdmi` | +0.436 | +0.299 |
| `h2f_user0_clk` | +3.635 | +4.332 |
| `FPGA_CLK1_50` | +6.928 | +7.036 |
| `FPGA_CLK2_50` | +11.182 | +10.459 |
| `pll_audio` | +14.506 | +13.581 |
| `FPGA_CLK3_50` | +18.349 | +18.806 |

Hold slack per clock, in ns:

| clock | RTC audit, seed 4 | RTC audit, seed 2 |
|---|---:|---:|
| `emu` | +0.248 | +0.251 |
| `pll_hdmi` | +0.254 | +0.259 |
| `pll_audio` | +0.283 | +0.277 |
| `FPGA_CLK1_50` | +0.300 | +0.390 |
| `FPGA_CLK2_50` | +0.348 | +0.261 |
| `h2f_user0_clk` | +0.325 | +0.410 |
| `FPGA_CLK3_50` | +0.453 | +0.318 |

Both seeds close every clock: `emu` at +0.152 and +0.072 ns and
`pll_hdmi` at +0.436 and +0.299 ns, so the pair is green on setup as
well as hold. Hold passes at all clocks; the worst hold is +0.248 ns on
`emu` at seed 4 and +0.251 ns on `emu` at seed 2. Against the
split-luminance tree `ecf9029839e8` (4,191 LABs at both seeds), seed 4
drops 44 LABs and 2,748 ALMs, seed 2 drops 48 LABs and 2,774 ALMs. The
worst `pll_hdmi` path at both seeds runs from `ascal:ascal|o_vacc_next[1]`
to `ascal:ascal|o_vacpt_gt`, with 0 failing endpoints in 100 paths;
skew is -0.070 ns and data 6.026 ns at seed 4, -0.044 ns and 6.189 ns
at seed 2. The label `both bank writes captured` moves from the
split-luminance seed 4 row to this RTC audit seed 4 row.

### Cache maintenance and ARM9 write timing closure (2026-12-31)

The timing-closure tree (fingerprint `3874ead52685`) closes both seeds on
every clock. The ARM9 now captures `pw_val` unconditionally in the Thumb
high-register ADD and MOV branches and gates only the write enable
through the new `WREG_WE(sel)` macro, which removes the `tidx == 15`
compare from the `pw_val` value mux. The ARM7 splits the SDT address,
and the screen composer applies blanking after brightness. `NDS.qsf`
turns automatic shift-register recognition off for `vga_out`, so the
fitter no longer builds the shift-tap chain that missed `pll_hdmi` at
seed 4. `NDS.sdc` marks the path from `emu:emu|arm9_core:arm9|i_mnt_q`
to `emu:emu|arm9_core:arm9|bus_rd` as a false path: when `i_mnt_q` is
set it forces fetch_go low, so the fetch term of `bus_rd` is zero. A
fit of the same RTL without that false path missed `emu` at seed 4 by
-0.063 ns on that path and was not recorded.

Both fits ran from fresh scratch copies `nds-emu-rtc15-s4` and
`nds-emu-rtc15-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-rtc2-s4` and
`nds-rtc2-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-rtc2-s4 | 4,146 | 37,514 | 37,427 | +0.292 | 0.000 | +0.249 | +0.186 | +0.399 | 4,065,808 |
| nds-rtc2-s2 | 4,138 | 37,453 | 37,503 | +0.385 | 0.000 | +0.243 | +0.243 | +0.454 | 4,056,752 |

Seed 4 uses 4,146 of 4,191 LABs (45 free), 37,514 ALMs, 37,427
registers and a 4,065,808-byte rbf, in 43:39. Seed 2 uses 4,138 LABs
(53 free), 37,453 ALMs, 37,503 registers and a 4,056,752-byte rbf, in
45:22. Both keep 378 RAM blocks, 59 DSP blocks and 2,890,514 block
memory bits.

Setup slack per clock, in ns:

| clock | timing closure, seed 4 | timing closure, seed 2 |
|---|---:|---:|
| `emu` | +0.292 | +0.385 |
| `pll_hdmi` | +0.399 | +0.454 |
| `h2f_user0_clk` | +3.352 | +3.991 |
| `FPGA_CLK1_50` | +7.885 | +7.179 |
| `FPGA_CLK2_50` | +10.358 | +11.149 |
| `pll_audio` | +14.538 | +14.940 |
| `FPGA_CLK3_50` | +18.798 | +18.821 |

Hold slack per clock, in ns:

| clock | timing closure, seed 4 | timing closure, seed 2 |
|---|---:|---:|
| `emu` | +0.249 | +0.243 |
| `pll_hdmi` | +0.186 | +0.248 |
| `pll_audio` | +0.269 | +0.284 |
| `FPGA_CLK1_50` | +0.348 | +0.294 |
| `FPGA_CLK2_50` | +0.359 | +0.357 |
| `h2f_user0_clk` | +0.313 | +0.344 |
| `FPGA_CLK3_50` | +0.439 | +0.350 |

Both seeds close every clock: `emu` at +0.292 and +0.385 ns and
`pll_hdmi` at +0.399 and +0.454 ns, so the pair is green on setup as
well as hold. Hold passes at all clocks; the worst hold is +0.186 ns on
`pll_hdmi` at seed 4 and +0.243 ns on `emu` at seed 2. Against the RTC
audit tree `2f90f73dbecc` (4,147 and 4,143 LABs at seeds 4 and 2), seed
4 drops 1 LAB and 88 ALMs, seed 2 drops 5 LABs and 198 ALMs. The worst
`pll_hdmi` path at seed 4 runs from `ascal:ascal|o_vsv[0]` to
`ascal:ascal|o_vacpt_gt`, with 0 failing endpoints in 100 paths; skew
is -0.501 ns and data 5.632 ns. At seed 2 it runs from
`ascal:ascal|o_hpixq[2][1].b[0]` to `ascal:ascal|o_poly_lum[0]`, with 0
failing endpoints in 100 paths; skew is -0.195 ns and data 5.883 ns.
The label `both bank writes captured` moves from the RTC audit seed 4
row to this timing-closure seed 4 row.

### ascal output and accumulator timing closure (2027-01-01)

The timing-closure tree (fingerprint `b77ee3b33dbf`) fixes the seed 4
`pll_hdmi` failure on the ascal path from `o_acpt4[0]` to
`o_hpixs.b[2]`. The delayed natural `o_acpt4` counter is replaced by a
registered predecoded flag vector `o_acpt4_sel(7 downto 0)` built from
`acpt_flags(o_acpt3)` with `preserve` and `dont_retime` attributes.
`shift_opack` takes those registered flags and keeps the exact conditions
for every format and `N_DW` width. The first fit of that change made seed
2 miss `pll_hdmi` by -0.165 ns on the path from `o_vacc_next[12]` to
`o_vacpt_gt`. `vacpt_v` is removed and the compare uses the flops
directly: the pre2 compare is `1` against `ivsize_v`; `vcarry` compares
`o_vacpt /= 4095` and `o_vacpt >= ivsize_v`; equality uses
`o_vacpt = (ivsize_v + 4095) MOD 4096`; the default compare uses
`o_vacpt >/= ivsize_v`.

A GHDL trace check compares the old and new ascal output. It covers a
full frame at 16bpp (startup, plain and downscale, 11,200 ticks each)
and 24bpp, 32bpp, 16bpp 1555 and 8bpp palette cases (2,000 ticks each).
Every sample in every case matches; the differing count is 0.

Both fits ran from fresh scratch copies `nds-vacfix-s4` and
`nds-vacfix-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-vacfix-s4` and
`nds-vacfix-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-vacfix-s4 | 4,130 | 37,459 | 37,445 | +0.504 | 0.000 | +0.253 | +0.253 | +0.418 | 4,060,828 |
| nds-vacfix-s2 | 4,136 | 37,487 | 37,320 | +0.734 | 0.000 | +0.246 | +0.199 | +0.751 | 4,049,308 |

Seed 4 uses 4,130 of 4,191 LABs (61 free), 37,459 ALMs, 37,445
registers and a 4,060,828-byte rbf, in 59:28. Seed 2 uses 4,136 LABs
(55 free), 37,487 ALMs, 37,320 registers and a 4,049,308-byte rbf, in
57:53. Both keep 378 RAM blocks, 59 DSP blocks and 2,890,514 block
memory bits.

Setup slack per clock, in ns:

| clock | timing closure, seed 4 | timing closure, seed 2 |
|---|---:|---:|
| `emu` | +0.504 | +0.734 |
| `pll_hdmi` | +0.418 | +0.751 |
| `h2f_user0_clk` | +3.874 | +3.563 |
| `FPGA_CLK1_50` | +7.064 | +7.639 |
| `FPGA_CLK2_50` | +9.426 | +11.700 |
| `pll_audio` | +15.378 | +13.961 |
| `FPGA_CLK3_50` | +18.807 | +18.093 |

Hold slack per clock, in ns:

| clock | timing closure, seed 4 | timing closure, seed 2 |
|---|---:|---:|
| `emu` | +0.253 | +0.246 |
| `pll_hdmi` | +0.263 | +0.199 |
| `pll_audio` | +0.276 | +0.282 |
| `FPGA_CLK1_50` | +0.280 | +0.274 |
| `FPGA_CLK2_50` | +0.389 | +0.347 |
| `h2f_user0_clk` | +0.414 | +0.316 |
| `FPGA_CLK3_50` | +0.461 | +0.464 |

Both seeds close every clock: `emu` at +0.504 and +0.734 ns and
`pll_hdmi` at +0.418 and +0.751 ns, so the pair is green on setup as
well as hold. Hold passes at all clocks; the worst hold is +0.253 ns on
`emu` at seed 4 and +0.199 ns on `pll_hdmi` at seed 2. Against the
previous timing-closure tree `3874ead52685` (4,146 and 4,138 LABs at
seeds 4 and 2), seed 4 drops 16 LABs and 55 ALMs, seed 2 drops 2 LABs
and adds 34 ALMs. The worst `pll_hdmi` path at seed 4 runs from
`ascal:ascal|o_vpix_inner[0].r[1]` to `ascal:ascal|o_v_lum_q[4]`, with 0
failing endpoints in 100 paths; skew is -0.486 ns and data 5.628 ns. At
seed 2 it runs from `ascal:ascal|o_hacc[0]` to `ascal:ascal|o_div[0][20]`,
with 0 failing endpoints in 100 paths; skew is -0.136 ns and data
5.645 ns. The label `both bank writes captured` moves from the previous
timing-closure seed 4 row to this seed 4 row.

### Core name NDS sets the standard folders (2027-01-02)

MiSTer takes a core's game folder and save folder from the first line of
`CONF_STR`, its core name. The core name was `NDS MiSTer Test`, so MiSTer
looked in `/media/fat/games/NDS MiSTer Test` and
`/media/fat/saves/NDS MiSTer Test`. The first line is now `NDS`, which
points MiSTer at `/media/fat/games/NDS` and `/media/fat/saves/NDS`; the
`.rbf` file can stay in `/media/fat/_Console`. No logic changes: the
string shrinks by 12 bytes, from 2,780 to 2,768, and the vector width
from `[22239:0]` to `[22143:0]`.

Both fits ran from fresh scratch copies `nds-name-s4` and
`nds-name-s2` (SEED 4 and SEED 2, TDS off, effort 8.0, `ALL`
processors, retiming, P and D on). The rows `nds-name-s4` and
`nds-name-s2` are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nds-name-s4 | 4,129 | 37,430 | 37,521 | +0.374 | 0.000 | +0.247 | +0.185 | +0.525 | 4,040,520 |
| nds-name-s2 | 4,152 | 37,485 | 37,459 | +0.491 | 0.000 | +0.242 | +0.187 | +0.830 | 4,010,016 |

Seed 4 uses 4,129 of 4,191 LABs (62 free), 37,430 ALMs, 37,521
registers and a 4,040,520-byte rbf, in 42:00. Seed 2 uses 4,152 LABs
(39 free), 37,485 ALMs, 37,459 registers and a 4,010,016-byte rbf, in
41:28. Both keep 378 RAM blocks, 59 DSP blocks and 2,890,514 block
memory bits.

Setup slack per clock, in ns:

| clock | core name NDS, seed 4 | core name NDS, seed 2 |
|---|---:|---:|
| `emu` | +0.374 | +0.491 |
| `pll_hdmi` | +0.525 | +0.830 |
| `h2f_user0_clk` | +4.083 | +3.659 |
| `FPGA_CLK1_50` | +7.608 | +6.459 |
| `FPGA_CLK2_50` | +10.315 | +10.059 |
| `pll_audio` | +15.578 | +14.738 |
| `FPGA_CLK3_50` | +18.837 | +18.840 |

Hold slack per clock, in ns:

| clock | core name NDS, seed 4 | core name NDS, seed 2 |
|---|---:|---:|
| `emu` | +0.247 | +0.242 |
| `pll_hdmi` | +0.185 | +0.187 |
| `pll_audio` | +0.279 | +0.273 |
| `FPGA_CLK1_50` | +0.293 | +0.289 |
| `FPGA_CLK2_50` | +0.263 | +0.392 |
| `h2f_user0_clk` | +0.349 | +0.311 |
| `FPGA_CLK3_50` | +0.450 | +0.461 |

Both seeds close every clock: `emu` at +0.374 and +0.491 ns and
`pll_hdmi` at +0.525 and +0.830 ns, so the pair is green on setup as
well as hold. Hold passes at all clocks; the worst hold is +0.185 ns on
`pll_hdmi` at seed 4 and +0.187 ns on `pll_hdmi` at seed 2. Against the
previous timing-closure tree `b77ee3b33dbf` (4,130 and 4,136 LABs at
seeds 4 and 2), seed 4 drops 1 LAB and 29 ALMs, seed 2 adds 16 LABs and
drops 2 ALMs. The worst `pll_hdmi` path at seed 4 runs from
`ascal:ascal|o_div[2][20]` to `ascal:ascal|o_hfrac[1][4]`, with 0
failing endpoints in 100 paths; skew is -0.141 ns and data 5.866 ns. At
seed 2 it runs from `osd:hdmi_osd|h_cnt[15]` to
`osd:hdmi_osd|osd_en[1]`, with 0 failing endpoints in 100 paths; skew
is -0.157 ns and data 5.545 ns. The label `both bank writes captured`
moves from the `nds-vacfix-s4` row to the `nds-name-s4` row.

### OSD rotation is 0 and 180 only, with an ascal compare fix (2027-01-02)

MiSTer expects the menu to fit a small number of pages, so the OSD is
reorganized into eight pages in this order: Slot-1 Card, Screens, Sound,
Touch & Pad, Firmware, System, Diagnostics, MIDI. Related rows sit
together, separated by blank lines. The **Rotation** row offers only 0
and 180 for now: `"P2O[9:8],Rotation,0,180;"`. A stale non-zero value in
`status[9:8]` maps to code 2 (180), so option 1 and old 90/270 settings
show 180. `CONF_STR` is 22,432 bits (2,804 bytes), `[22431:0]`.

`screen_composer` now handles only code 0 (identity) and code 2 (180);
the 90/270 remap branches and `rot_ok` are removed. `renderer_2d` notes
that 90/270 need the M3 scaler path later. `input_mapper` keeps the
correct 90/270 transform code for future use, but the OSD cannot select
it. The stylus cursor follows the rotation: at 180 both pointer deltas
and the absolute touchpad point take the same axis flip, so the pen
matches the rotated picture without another setting. `tb_composer`
replaces the rotation tests with `rot180 bottom` and `rot180 backdrop`,
and `tb_input_mapper` passes its rotation tests. The menu outline
`docs/osd-menu.svg` is regenerated and the website OSD Lab lists rotation
as `0°` and `180°`.

Seed 4 of the OSD experiment tree `277914303476` (`nds-osd2-s4`) read
`pll_hdmi` -0.107 ns. The failing path ran from `ascal:ascal|o_vacpt[3]`
to `o_vacpt_gt` in `ascal`. In `ascal.vhd`, `o_vacpt_gt` is the compare
of the 12-bit `o_vacpt` with `ivsize_v` after `o_vacpt` updates. The fix
adds a registered flag `o_vacpt_max` that tracks `o_vacpt = 4095`, one
clock aligned with `o_vacpt`, and selects the compare result through
`c1`/`c2` so the 12-bit compare feeds only one LUT: `vgt_cur_v :=
`o_vacpt > ivsize_v`, `veq_cur_v := o_vacpt = ivsize_v`; pre2 uses
`c1 = (ivsize_v = 0)`, `c2 = '1'`; vcarry uses `c1 = NOT o_vacpt_max`,
`c2 = o_vacpt_max`; the other phases use `c1 = c2 = '0'`. Then
`o_vacpt_gt <= (c1 AND c2) OR (NOT c2 AND (vgt_cur_v OR (c1 AND
veq_cur_v)))`. `o_vacpt_max` updates to `'0'` in pre2, to `o_vacpt = 4094`
in vcarry, and to `o_vacpt = 4095` otherwise. `o_vacpt_eq` is unchanged.
A Python model checked the new compare against the old one over all
sequences and boundary grids. A GHDL trace check compares old and new
ascal output in seven cases: full-frame 16bpp startup, plain and
downscale (11,200 ticks each) plus 24bpp, 32bpp, 16bpp 1555 and 8bpp
palette (2,000 ticks each). Every sample matches in all seven cases
(0 differing ticks).

Both fits ran from fresh scratch copies `nds-rot-s4` and `nds-rot-s2`
(SEED 4 and SEED 2, TDS off, effort 8.0, `ALL` processors, retiming, P
and D on; tree `de555cc49353`). The rows `nds-rot-s4` and `nds-rot-s2`
are in `fits.csv`.

| fit | LABs | ALMs | regs | `emu` setup | TNS | hold | worst hold | `pll_hdmi` | rbf |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| both bank writes captured | 4,121 | 37,419 | 37,356 | +0.089 | 0.000 | +0.232 | +0.199 | +0.123 | 4,077,456 |
| nds-rot-s2 | 4,149 | 37,382 | 37,384 | +0.491 | 0.000 | +0.250 | +0.230 | +0.437 | 4,079,380 |

Seed 4 uses 4,121 of 4,191 LABs (70 free), 37,419 ALMs, 37,356
registers and a 4,077,456-byte rbf, in 02:07:43. Seed 2 uses 4,149 LABs
(42 free), 37,382 ALMs, 37,384 registers and a 4,079,380-byte rbf, in
02:02:24. Both flows ran cleanly while another compile shared the
machine. Both keep 378 RAM blocks, 59 DSP blocks and 2,890,514 block
memory bits.

Setup slack per clock, in ns:

| clock | OSD rotation and ascal fix, seed 4 | OSD rotation and ascal fix, seed 2 |
|---|---:|---:|
| `emu` | +0.089 | +0.491 |
| `pll_hdmi` | +0.123 | +0.437 |
| `h2f_user0_clk` | +3.895 | +3.232 |
| `FPGA_CLK1_50` | +6.989 | +6.932 |
| `FPGA_CLK2_50` | +9.023 | +10.237 |
| `pll_audio` | +14.821 | +13.952 |
| `FPGA_CLK3_50` | +18.807 | +18.823 |

Hold slack per clock, in ns:

| clock | OSD rotation and ascal fix, seed 4 | OSD rotation and ascal fix, seed 2 |
|---|---:|---:|
| `emu` | +0.232 | +0.250 |
| `pll_hdmi` | +0.199 | +0.260 |
| `pll_audio` | +0.279 | +0.283 |
| `FPGA_CLK1_50` | +0.355 | +0.410 |
| `FPGA_CLK2_50` | +0.322 | +0.353 |
| `h2f_user0_clk` | +0.287 | +0.230 |
| `FPGA_CLK3_50` | +0.471 | +0.471 |

Both seeds close every clock: `emu` at +0.089 and +0.491 ns and
`pll_hdmi` at +0.123 and +0.437 ns, so the pair is green on setup as
well as hold. Hold passes at all clocks; the worst hold is +0.199 ns on
`pll_hdmi` at seed 4 and +0.230 ns on `h2f_user0_clk` at seed 2. Against
the previous shipped tree `7bf3c4cfb98d` (4,129 and 4,152 LABs), seed 4
drops 8 LABs, 11 ALMs and 165 registers, and seed 2 drops 3 LABs, 103
ALMs and 75 registers. The rbf grows by 36,936 bytes at seed 4 and
39,364 bytes at seed 2. Seed 4 is 0.402 ns lower on `pll_hdmi` than
`7bf3c4cfb98d` (+0.525) but remains green; seed 2 is 0.393 ns lower
than +0.830. Against the red seed 4 row `nds-osd2-s4` (4,141 LABs,
37,520 ALMs, 37,407 registers, `emu` +0.464, `pll_hdmi` -0.107,
4,060,088-byte rbf), seed 4 saves 20 LABs and 101 ALMs, adds 17,368
bytes, and moves `pll_hdmi` by +0.230 ns to +0.123. The worst
`pll_hdmi` path at seed 4 runs from `ascal:ascal|o_hfrac[3][11]` to
`ascal:ascal|o_poly_lum[6]`, with 0 failing endpoints in 100 paths;
skew is -0.191 ns and data 6.218 ns. At seed 2 it runs from
`ascal:ascal|o_div[0][20]` to `ascal:ascal|o_div[1][20]`, with 0
failing endpoints in 100 paths; skew is -0.139 ns and data 5.956 ns.
The old seed 4 failing path `o_vacpt[3]` to `o_vacpt_gt` is no longer
the worst path. The label `both bank writes captured` moves from the
`nds-name-s4` row to the `nds-rot-s4` seed 4 row.
