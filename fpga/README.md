# NDS MiSTer Test — the core

A Nintendo DS core for the MiSTer FPGA platform, written in SystemVerilog.
Goal: the full library — every region, every cartridge — running at the
console's native 59.826 Hz with cycle-timed CPUs, both 2D engines, the 3D
rasterizer and a complete OSD menu.

This directory is the hardware. The website in this repository (landing
page + OSD Lab) is the **menu prototype and specification** for the OSD
below — the two are intentionally kept in step.

## Status

Honest state: **M1 and M2 complete, M3, M4 and M5 working, M6 partial** —
and "working" here means the list below, with nothing implied. Every block
named is implemented and has a testbench that exercises it; what is not there
is written down rather than left to be discovered:

- **M2, the 2D path** — `renderer_2d` draws text BG0-3 and regular OBJ
  with burst fetches and the pipelined OAM scan; VRAMCNT banking and the
  four DMA channels are in. The parts of the renderer that are not built
  are listed under M3.
- **M3, the 3D path and the rest of 2D** — the GXFIFO stream, the
  serialised matrix multiplier, the perspective divide, triangle and quad
  assembly, a flat RGB555 rasteriser with a 256x192 W-buffer depth test
  and the 3D alpha test, the VRAM write-back and the 3D layer's
  compositing over engine A are in and measured. The alpha test latches
  `POLYGON_ATTR` bits 20:16 at `BEGIN_VTXS` and keeps a pixel only when
  the polygon's alpha is above `ALPHA_TEST_REF` (`DISP3DCNT` bit 2 set) or
  above zero (bit clear). Alpha zero is wireframe: the interior is dropped
  and the edge pixels draw with the fixed alpha 31, so a reference of 31
  hides them too. The edge set uses the GBATEK/melonDS span-edge rule:
  the triangle's own top and bottom rows draw as full spans, and other
  spans end in a horizontal run: one pixel on a Y-major edge and
  `ceil(|dx|/|dy|)` pixels on an X-major edge; a screen-clipped row is not
  a top or bottom row unless it is the triangle's own. A quad's diagonal
  draws; this is GBATEK's line rule, not the hardware line rasteriser.
  `ALPHA_TEST_REF` is write-only and reads zero; `DISP3DCNT` (0x4000060)
  has one owner and stores bits 0-14. Bits 12 and 13 are sticky status and
  clear when written with 1; bit 13 sets on geometry RAM overflow; bit 14
  is a plain control bit; bit 0 enables the 3D layer; bit 2 enables the
  alpha test, as GBATEK specifies. Missing: affine BG
  (`BG2`/`BG3` in mode 1),
  bitmap BG modes (`3`-`5`), affine and bitmap OBJ, mosaic and blending;
  fog, edge marking, toon shading, textures, lighting, matrix
  store/restore and a deeper matrix stack; the polygon clip that splits a
  triangle at a view-volume edge (a triangle with a corner outside is
  dropped whole today); and the span fill — the rasteriser walks the
  bounding box a pixel per cycle, and a divided vertex takes about 120
  clocks, so a dense mesh still overruns the hardware's per-vertex budget.
- **M4, sound, saves and the cartridge** — the sixteen SPU channels, the AUXSPI
  probe with the emulated chip behind it (EEPROM, FRAM and FLASH parts read
  *and* write),
  the MT-32-pi MIDI link and the system I/O a firmware boot needs are in.
  The SPU's sound-capture block (`0x4000508`..`0x400051F`) is in:
  `SNDCAP0CNT`/`SNDCAP1CNT`, both DAD registers and the write-only LEN
  registers. Capture 0 is clocked by channel 1's timer and capture 1 by
  channel 3's; a unit writes PCM16 halfwords or PCM8 bytes to the DAD/LEN
  buffer in main RAM, loops or stops (clearing bit 7), and takes its
  source from the mixer (either side, clamped) or channel 0/2 pre-pan,
  with the hardware addition mode and its overflow behaviour. The channel
  path carries 16.8 fractional precision and the mixer clamps its 20.8-bit
  sum to 16.8, so capture has the fractional sample bits GBATEK describes.
  A 16-byte FIFO per unit buffers samples and drains four-byte words as two
  halfword bus writes when full or at the buffer end; a tick that arrives
  with the FIFO full is dropped. Capture events
  need `SOUNDCNT` bit 15 set. The erase
  row runs the chip's own SPI commands: WREN plus chip erase (60h) for
  FLASH, and WREN plus page WR of `FFh` with WIP waits for EEPROM/FRAM.
  The save image loads from SD slot 0 (`saves/NDS/<rom>.sav`) on mount
  and writes back through **Save save data**.
  Missing: the address space above 64 KB on the parts larger than that
  (they carry data below 64 KB — see `tb_flash_save` — and read `FFh`
  above it), NAND saves (the OSD row exists, but the probe finds no chip),
  and the `0x0555`/`0x0AAA` cart unlock sequence.
- **M5, sensors** — the microphone is Off / R3 button / Host device. Host
  device is the board's LTC2308 converter, one channel at 48 kHz, which is the
  only input path there is: the HPS has no audio capture, so a USB microphone
  (including one on a controller's headset jack) cannot reach the core — the
  microphone has to be wired to the ADC pins. The rumble pak answers its
  open-bus pattern and drives the pad's motors from the slot-2 latch; the lid
  is a chord on `EXTKEYIN`. The motion pak row answers the retail Motion
  Pack's byte sequence on the sticks, and `tb_main_bus` verifies that
  sequence, but it stays unverified against real hardware: the protocol is
  not vendor-documented and the accessory itself was never available to
  check it. Missing: local DS-to-DS wireless.
- **M6, the front end** — the cheat engine, the DS-native menu and the input
  replay log, with the status strip that shows what the log is doing, are
  in; save states and a true (per-frame) rewind are rows in that menu whose
  hardware does not exist yet.

Underneath that: the framework wiring, the OSD menu, the memory map, the
SDRAM controller, the complete video path, the input path (DS keys, stylus,
mic) and the DDR3 cartridge path for 256 Mbit+ games are real and simulate
correctly. The rebuilt system bus
is complete and simulated: `main_bus` decodes the DS memory map,
serves both CPUs and the DMA engines from private WRAM/IO/BIOS regions
with round-robin arbitration, sequences 32-bit accesses over SDRAM
halfwords through `mem_arbiter`, bridges the cart window, and patches
RAM reads through the Action-Replay parser in `cheat_engine` (GBATEK
type table). M2 added the first real 2D path: `renderer_2d` renders
text BG0-3, OBJ sprites and the backdrop through a double-buffered
line pipeline fed by VRAM, wrapped by `engine_a` / `engine_b`;
`vram_arbiter` implements the VRAMCNT bank map with per-master
(CPU / engine A / engine B) window decode on the third SDRAM master;
`dma_engine` implements all four GBATEK DMA channels with
immediate/vblank/hblank triggers, repeat and completion IRQs, and
`sdram_ctrl` keeps a row open per bank (precharging before a new row and
before each refresh) so scanline traffic does not pay ACT + tRCD per
access. On top
of that, the video/audio filter layer (`video_filter`, `palette`,
`audio_filter`) is wired into the output chains. M3's 3D path:
`geometry_engine` decodes the GXFIFO command stream, holds the
projection and modelview matrices with a push/pop stack, maps vertices
through the viewport and feeds `raster_engine`. Every multiply in that
path — the 4x4 composite, the vertex transform, the viewport map and the
MTX_SCALE/MTX_TRANS products and now the MTX_MULT ones — is one
time-multiplexed 64x32 multiplier: 10 clocks a vertex, 64 to rebuild the
composite, 64 for an MTX_MULT, 12 and 9 for the two matrix commands.
That took the engine from 22,433 ALUTs and 106 DSP
blocks to 4,319 and 6 (AREA.md item 1). The vertex transform is four
columns now, x, y, z and w, so it is 16 products; a 33-step restoring
divider beside the multiplier turns w into 1/w, and one vertex takes about
120 clocks end to end (tb_geometry_engine measures it). Vertices arrive
in all six formats (`VTX_16`, `VTX_10`, `VTX_XY`, `VTX_XZ`, `VTX_YZ`,
`VTX_DIFF`) and share the vertex registers the DS keeps, so a partial
command changes only its own axes. `raster_engine` then assembles
triangles (and strips, and quads as two triangles each), clips them to
the 256x192 screen, fills them with a flat RGB555 colour and hands each
pixel to `vram_arbiter` through
a request/acknowledge handshake. A vertex behind the camera or past the
far edge is marked outside the view volume, and a triangle with a marked
corner is dropped, which is GBATEK's rule that a polygon fully outside is
not stored; splitting one that straddles an edge is later work. Its depth
test is a 256x192 buffer of 16-bit depths, cleared to the far value at
reset: the depth is a plane over each triangle, so setup divides once (1/S
from the doubled signed area) and keeps the depth at the first fill pixel
plus its two steps in a 16.16 accumulator. The fill adds one step per
pixel and, on a row wrap, returns to the row start plus one step down, so
no divider sits in the pixel loop. The stored word is W in 12.3, as GBATEK
gives the 15-bit W-buffer entry (0 = closest, 7FFFh = most distant), so
one 12.3 LSB is sixteen accumulator LSBs. A covered pixel is drawn only
when it is nearer than, or as near as, the one already there, then writes
its depth back — at the same depth it still draws, so coplanar geometry
does not fall out. The depth comes from the geometry engine, which divides
the vertex by its own w (screen_x = (xx+ww)*width/(2*ww) + x1, per GBATEK)
and carries W out on its own port; `tb_raster_engine` reads the buffer
back for a slope down the rows, a plane with both slopes, a slope that is
not a whole 4.12 step, a start off the left edge, the second triangle of
a quad, depths either side of zero, a slope across all 256 columns and a
W plane in 12.3, and it checks that a quad with a clipped corner keeps its
first triangle. `tb_3d_path` checks the same quad at w = 1.0, w = 2.0 and
w = 0.5 and a triangle behind the camera that draws nothing. The depth
buffer is cleared by a counter, not a loop: the frame-start pulse starts a
sweep that writes the far value into all 49,152 entries one a cycle, so the
path goes through synthesis, and a triangle submitted while the sweep runs
waits in the vertex queue and is drawn when it ends. `tb_raster_engine`
checks that a quad the last frame hid draws again after the pulse, that the
sweep is 49,152 clocks and that the first and last entries come back. It
also fills the screen with 6,144 4x4 triangles, one quad to a 4x4 cell,
and prints the clocks a triangle costs: 83, with 33 of them in the serial
setup divide, 39.3% of the time. The same screen in 16x16 and 64x64
squares costs 477 and 6,347 clocks a triangle, where the divide is 6.9%
and 0.5%, so setup is what a small polygon pays for and a large one
barely sees. The small run also counts the clocks in every rasteriser
state, which prices the whole setup of a 4x4 triangle: 46 of its 83
clocks, one of setup, nine for the edge sums, 33 of divide and three to
scale the depth plane, against 35 of fill and 2 of idle gaps.
Pixels land in the bank whose VRAMCNT
MST selects the 3D engine as a 96 KB 256x192 16-bpp frame (a 128 KB
bank, so one of A-D under this module's bank-size model), and engine A now
composites that frame over its own line: after the BG and OBJ passes,
`renderer_2d` streams the line's 256 frame halfwords back through a
dedicated 3D read master on `vram_arbiter` and merges every covered
pixel (bit 15 set) through the same priority resolver, taking BG0CNT's
priority for the layer and DISP3DCNT bit 0 as its enable, per GBATEK.
That merge is measured, not assumed, and measured through the real
memory chain (`tb_3d_path` runs vram_arbiter, mem_arbiter, sdram_ctrl and
a protocol-checking SDRAM device model).

A quad is two triangles. A separate quad is (TL,BL,BR,TR), so the split is
(v0,v1,v2) then (v0,v2,v3); a quad strip lays its quads out TL,BL,TR,BR and
splits on the v0-v3 diagonal, then carries its last two corners into the
next quad — the vertex count GBATEK gives is 4 + (N-1)*2 for N quads. A
BEGIN_VTXS starts a new list, so a strip never carries corners into the
list that follows, even across an empty list, and `tb_3d_path` checks two
quad strips in a row. The
DS fills a quad from its four edges, so a pixel centre exactly on the
diagonal is drawn twice here. `tb_raster_engine` checks both: a 4x4 square
is 16 pixels in 20 emissions, a two-quad strip is 32 in 40, and a
three-quad strip is 48 in 60.

A polygon's alpha comes from `POLYGON_ATTR` bits 20:16, kept pending until
`BEGIN_VTXS` so a mid-polygon write cannot change it, and travels with
each vertex into the raster FIFO. With `DISP3DCNT` bit 2 set, the fill
drops a pixel unless the polygon's alpha is above `ALPHA_TEST_REF`
(`0x4000340` bits 4:0, write-only); with it clear the threshold is zero.
Alpha zero is wireframe: the interior is transparent and the edge pixels
draw with the fixed alpha 31 GBATEK gives them, so a reference of 31
hides them too. The edge set follows the melonDS/GBATEK span-edge rule:
the triangle's own top row and bottom row (YBottom-1) draw as full spans;
on other rows each span end draws a horizontal run, one pixel on a
Y-major edge and `ceil(|dx|/|dy|)` pixels on an X-major edge. A row
clipped at the screen edge is not a top or bottom row unless it is the
triangle's own YTop/YBottom-1. A quad's diagonal edge therefore draws;
this matches GBATEK's line rule, not every hardware line detail.
`DISP3DCNT` has one owner in `main_bus` and stores bits 0-14: bits 12 and
13 are sticky status cleared by writing 1, bit 13 sets on geometry RAM
overflow, bit 14 is writable, bit 0 drives `d3d_layer_en` and bit 2 drives
the alpha test. `ALPHA_TEST_REF` reads zero (`0x340` is W-only).
`tb_geometry_engine` checks the latching and the per-vertex value;
`tb_raster_engine` checks the threshold with equal alpha rejected, one
step above accepted, the exact wireframe edges (including shallow X-major
and clipped rows) and the reference-31 case; `tb_main_bus` checks the
DISP3DCNT read, sticky clear and overflow behaviour.

Both CPUs are real cores. `arm9_core` (ARM946E-S) and `arm7_core`
(ARM7TDMI) fetch, decode and execute through their own masters on that
bus, and each has a bench that runs hand-assembled programs against a
bus model with the same protocol (`tb_arm9`, `tb_arm7`). Without BIOS
images each boots from the active slot's cart header entry point
(0x24 / 0x34); with both images loaded from the OSD (F3 / F4) and both
*Firmware* rows set to the `.bin` options, the CPUs start from the real
reset vectors (ARM7 `0x00000000`, ARM9 `0xFFFF0000`) and every `SWI`
takes the architectural exception path to the BIOS vector instead of the
HLE bank. The 256 KB firmware image is loaded with **Load firmware** (F5)
into spare DDR3 and read through the SPI flash; writes stay volatile and
real-BIOS boot is not hardware-validated yet.

A `SWI` no longer needs a BIOS image to do anything. `swi_hle` is a small
bank of the BIOS calls a DS game actually makes, shared by both cores:
**Div** (`09h`), **Sqrt** (`0Dh`), **CpuSet** (`0Bh`), **CpuFastSet**
(`0Ch`), **LZ77UnCompWram** (`11h`), **RLUnCompWram** (`14h`),
**Halt** (`06h`), **IntrWait** (`04h`) and **VBlankIntrWait** (`05h`).
Each core traps every `SWI`, sets its SVC bank
up exactly as the exception would, and hands the number to the engine; the
engine issues the reads and writes the call needs through the same bus
master the core uses (one access in flight, address and byte enables held
with the strobe, `ack` in the cycle the bus answers), then the core writes
back the registers GBATEK says the call returns and performs the exception
return from `SPSR`. A number the bank does not implement still vectors to
`08h` with `LR`/`SPSR` set, so unknown calls behave exactly as before;
`SoftReset` and `WaitByLoop` are deliberately not in the bank. `12h` and
`15h` are not the GBA VRAM variants but the DS `ReadByCallback`
decompressors, which call back into the CPU, so they fall through to the
vector like any unknown call.

Where the hardware is the interface, the engine talks to it rather than
faking the result: `IntrWait` writes `IME`, reads `IE`/`IF` and returns
only when the requested flags fire (clearing them when the discard bit is
set), `Halt` waits on the same `IE & IF` condition, and the decompressors
stream through the bus a byte at a time, so VRAM writes land through the
vram path with the rest of the memory chain in the way. `Div` is 32
restoring steps and `Sqrt` 16 digit pairs, so neither needs a divider or a
lookup table: the whole bank is control logic on one adder and one bus
access at a time (`tb_swi_hle`, plus a BIOS-call program in each core's
bench that runs the trap, the engine and the return).

There is **one** engine, not one per core. `swi_share` arbitrates it
round-robin (the caller that ran last yields, so neither can starve the
other), routes its bus access onto the owner's master and hands the
completion back to that core only — so a Halt or IntrWait still reads the
caller's own `IE`/`IF`, and a `Div` aimed at the ARM9's memory cannot be
served out of the ARM7's. A core whose call is not yet granted simply keeps
its `SWI` state, exactly as it would keep it waiting on slow memory
(`tb_swi_share`: both calling in the same cycle, round robin both ways, an
SWI outside the bank, CpuSet on each side, and the ARM7 calling with `ce7`
at half rate).

`clk_sys` is the DS's own 67.027964 MHz, out of a PLL: [`rtl/pll.v`](rtl/pll.v)
multiplies the framework's 50 MHz reference up with a fractional-VCO
MegaWizard PLL in direct mode (`rtl/pll/pll_0002.v`, `derive_pll_clocks` in
`NDS.sdc`), and the machine stays in reset until `locked` is high. That is
what makes the CPU domain nominal rather than scaled: the ARM9 runs at its
real 67.027964 MHz, and the ARM7's enable is exactly half, 33.513982 MHz.
The DDR3 side is the one thing that stays behind, on the 50 MHz reference the
framework's DDRAM IP and its PHY phase were generated for —
[`rtl/cart/ddr_bus_bridge.sv`](rtl/cart/ddr_bus_bridge.sv) is the single
crossing between the two, and the only place a cart transaction changes
domains.

They run at the DS's 2:1 ratio. `cpu_ce` turns that one clock into the pair
of enables the two CPUs really have — the ARM9 on every cycle and the ARM7
on every second one — with the OSD's *CPU overclock* row choosing the pattern
(ARM7 ×2 gives the ARM7 every cycle, ARM7 ×4 the same 2:1 pattern the other
way round). What makes that usable is
`cpu_ce_bridge`, which sits between each core and the fabric: the bus
answers a master once and then blocks it until it retires the access, so a
response landing on a gated-off cycle would hang the core for good; the
bridge holds it until the core's next enabled cycle instead.

What the ratio does *and does not* do is worth stating, because it is
easy to expect the wrong thing. The ARM7's own cycles become twice as long
— a two-core bench measures exactly two `clk_sys` cycles per ARM7 cycle,
and the ARM7 takes 1.16x the ARM9's wall-clock time on the same program
(1.00x with *ARM7 ×2*, with the enable as the only difference). It is not
2x because GBATEK times the DS's memory in 33.5 MHz bus units, and both
CPUs pay the same wall-clock time for the same access — a 32-bit
nonsequential main-RAM data access is 10 units either way, 10 ARM7 cycles
or 20 ARM9 cycles for the same 298 ns. So the shared memory path is *not*
slowed for the ARM7, exactly as on the real board; the ARM7's disadvantage
is its own execution rate, while the ARM9's is the bus access every fetch
and every load used to be -- the figure above was measured before either
cache was in, and with them an ARM9 fetch or load can stop being one.

The peripherals the ARM7 owns are ticked by that same enable rather than by
a timebase of their own, because on the DS they are dividers of it: GBATEK
gives the timers `F = 33.513982 MHz` for *both* CPUs, and the DMA moves one
bus beat per bus clock. Both now run on `ce7`, which is what makes their
timing follow the CPU's — a timer counts ARM7 cycles, so a game's
cycle-counted delays land on the right number of cycles however the OSD
overclocks — keeps both hardware ratios (the ARM9 sees two timer ticks per
own cycle, the ARM7 one), and makes *ARM7 ×2* mean the ARM7 *domain* rather
than just the core. A bench pins it down: 2000 clocks at Normal give the
timer exactly 1000 counts, ×2 gives 2000, and the ARM9's own timer set
counts that same clock without following the ARM9's enable.

Two things deliberately stay on absolute time. The RTC is a Seiko S-35180
that counts its own crystal, so its one-second divider is fed from a
free-running reference (`clk_sys`/2 = 33.513982 MHz, independent of the OSD
overclock row) and does not move when the CPU domain does — a clock chip that
lost time with the ARM7 would be a bug, not emulation. Where it starts
counting is the one thing the user chooses: **Firmware → RTC source** seeds
the counters from the HPS's calendar at core start, or leaves them at the
core's own reset date. And the 48 kHz audio
path keeps its rate: the SPU's sample counters are what set pitch, and they
run on their own dividers — the channel state at `clk_sys`/4 = 16.756991 MHz
(the DS's own 33.513982/2) and a 48 kHz mix tick accumulated against
67.027964 MHz — so neither the overclock row nor the ARM7's enable can detune a
game by even a cent. What the ARM7 actually needs from the audio side —
ARM7-only registers, bus-paced fetches — the fabric already gives it.

M4's audio work came from the outside in: the DS has no MIDI
hardware, so the ARM9 AUX SPI port at `0x04000150` is turned into a real
31.25 kbaud MIDI link (`rtl/audio/midi_port.sv`) for an MT-32-pi on the
user port, with its 48 kHz I2S return mixed back in by
`rtl/audio/audio_mix.sv` under its own OSD volume. Both directions and
the mix are simulated, and the DS side of that mix — the sixteen-channel
SPU — is now the real thing rather than a framing stub.

### The caches: what the step has to do

The TCM is in place; the caches are the rest of the ARM9's fast path, and
GBATEK says why they matter: the DS's 66 MHz is usable only out of cache
and TCM, and everything else pays the 33 MHz bus clock. Every fetch this
core has made so far has been a bus access, so a loop the board's 8 KB
instruction cache holds is paid for twice per instruction here.

The hardware to match, from GBATEK and the ARM946E-S technical reference:
a 4 KB data cache and an 8 KB instruction cache, four-way set associative,
32-byte lines (eight words), allocate on read miss, round-robin or
pseudo-random replacement selected by c1 bit 14, write-through or
write-back on the data side by c1 bit 3, and a write buffer between the
cache and the bus. The cache type register at c0, c0, 1 already reads
0x0F0D2112 -- the core returns it today -- and the caches have to be the
shape it advertises, because that is what software sizes its maintenance
loops from: four ways, 32-byte lines, 4 KB of data and 8 KB of
instruction cache.

In this design the step has four parts, in the order they have to go:

1. The CP15 state software can see: c2's two cachability maps (data and
   instruction), c3's write-bufferability map, c5 and c6 (the protection
   unit's eight regions: permissions, then base/size/enable), and c9's
   lockdown registers, which share an opcode with the TCM regions and are
   told apart by CRm. Each has to read back what was written, with the
   reserved bits zero, and c7's commands have to be decoded one at a time
   -- the ARM946E-S's set, which is whole-cache invalidate, single-line
   invalidate by address, single-line clean and clean-and-invalidate by
   address or index, test-and-clean and prefetch. This part has no
   clean-all and no invalidate-by-index; software loops over the lines.
   Games issue them, and some spin until the line they cleaned is gone.
2. The instruction cache, which is where the time is. A hit has to answer
   the fetch on the cycle the core asks for it, as the TCM does, or the
   stage buys nothing; a miss reloads eight words in one burst, which is
   the shape the 2D fetch already uses against main RAM.
3. The data cache in both write modes, with the line reload on a read miss
   and the write buffer behind it, since write-back changes what the bus
   is allowed to see and when.
4. Coherence, which is what breaks games when it is missing: DMA writes to
   main RAM, cart reads and the video engines' reads all have to invalidate
   or update the lines they touch, and a cleaned line has to reach the bus
   before the DMA that depends on it starts.

The first part is in. `arm9_core` keeps c2/c3/c5/c6 and both c9 pairs,
masks the reserved bits the way the part does, and decodes c7 into a
one-cycle strobe (`cp15_c7`, with CRm in bits 6:3 and opcode_2 in 2:0;
`cp15_c7_arg` is Rd). An instruction-side invalidate drops the fetch
buffer, and a WFI -- c7,c0,4 and the c8,2 alias GBATEK lists -- stops the
core until an interrupt, the same stop HALTCNT uses. `tb_arm9_cp15` runs
the whole set through the core: 45 checks over the register read-backs,
the ten commands that decode, the two that must not, the dirty line a
load-then-store leaves behind, and the wake.

The next step is in: `rtl/cpu/arm9_cache_tag.sv` holds both caches'
tags, a valid bit per set and way, and the data cache's dirty bits, and
c1 bit 12 / bit 2 gate whether an access is recorded at all. That makes a
maintenance command act on something real -- the test-and-clean reads now
answer from the dirty bits instead of returning 1 by construction, and
`tb_arm9_cp15` checks the store-then-clean sequence through the core
while `tb_arm9_cache_tag` drives both geometries directly: 62 checks over
the fill, the hit, the dirty line, clean by address, clean by index,
test-and-clean, invalidate-all (twice, because a generation bit would
resurrect the first one's lines), lockdown, and the probe outputs the
serving path decides on.

The serving path is in. `rtl/cpu/arm9_cache_data.sv` holds the lines --
four ways of eight words per set, byte-enabled writes, one registered read
-- and the core probes the tags in the decode's own cycle, so a load that
hits is answered out of the array with no bus read at all. A load that
misses is filled behind: the word its own read brought back is written
into the array from that read, and the fill goes back to the bus for the
other seven, so a miss costs eight reads rather than nine. Stores are
write-through: they reach memory and, when the line is here, the array as
well, so a cached word is never stale after a store. Only a load the
cache is going to fill may take a line -- allocation is gated on it -- so
a valid line always has its eight words, and a store to a line the cache
does not hold writes memory and allocates nothing.

The instruction cache is in the same way, one address earlier. The probe
is combinational off the pc in the fetch cycle and the array's registered
read lands in the state after it, so a fetch that hits costs no bus access
and the word still arrives a cycle after the address -- where the bus wait
would have been. A miss fetches the word as it always did and fills the
line behind it, its own word included from that read. The line is taken
in the probe cycle rather than when the fill starts, which is safe because
interrupts are only sampled in the fetch state and the probe is gated on
that state's own decision: a fetch an interrupt, a halt or the fetch
buffer answers instead never takes a line, so a valid line is always a
filled one. An instruction-side invalidate also holds the next fetch for
the one cycle the tags take to apply it, since a probe in the command's
own cycle would still compare against the line it is dropping.

Write-through is a choice and not the part's behaviour. The ARM946E-S in
the DS is write-back; this is the smaller, safer half of that, because
memory is always current: nothing has to be written back when a line is
evicted and a c7 clean has nothing to do beyond clearing a bit. The price
is bus traffic on stores a write-back cache would absorb. The bug that
shape does not have is the one that loses data, which is why the first
version is this one.

Coherence is hooked for writes from other masters. `main_bus` offers the
ARM9 a one-cycle strobe and the word for every completed write into main
RAM by a master that is not the ARM9 -- the ARM7, the DMA -- and the core
presents it on both caches' maintenance port: `M_INVLINE` reads the four
ways and compares the tag, so the line that was written goes and the
three beside it stay. The drop is exact, and it does not pay for a read
of its own -- a maintenance command and an access never come in the same
cycle, so the tag array is indexed by whichever address is live and one
read serves both. That is what makes it fit: 4,191 of 4,191 LABs with
`pll_hdmi` +0.038, where a port of its own, and the same logic with a
second read of the arrays, did not place at any of the seeds tried. The
snoop is captured on the write cycle and presented on the next cycle the
tag port is free; a c7 maintenance command has priority and holds it one
more cycle in `sn_pend`, and a load issued inside that window is a race
the hardware does not order either.
Not behind a cache's enable bit either, because the valid bits outlive
it: a line dropped while a cache is off must not be there again when it
is switched on. The BIOS call's own memory writes are this core's, and
travel the same path, since they do not come the store way. It covers the
fill window too: a line's valid bit is set on the clock edge after the
probe cycle, and an invalidation on that install edge cancels the pending
install, so a write landing while a fill runs leaves no valid line and
the fill finishes into a line nothing will read. What was left on the bus
side was a burst fill, and it was built, measured and fitted twice. The
first shape held a whole 32-byte line and made a miss one 16-beat burst:
**16 arbiter grants to 3**, the ARM9's cached program 4,253 -> 1,964
cycles, -0.302 ns on `pll_hdmi`. The second holds 16 bytes and bursts
8 beats, two per fill:
**4 grants**, 4,253 -> 3,599 cycles, -0.074 ns. Neither ships. The bench now
also contends the port with an engine, which is where grants turn into
time: the fill goes 152 -> 102 clocks (16-byte) or 152 -> 92 (whole line),
and the engine's worst wait goes 11 -> 12 or 11 -> 20 -- the argument for
the narrow burst that area alone did not make. Four follow-ups closed the
rest of it. A controller that charges the 9 clocks `sdram_ctrl`'s own
header gives a single access puts the fill at 272 clocks without the
collector and 127 with it, and the ARM9's cached program at 9,041 against
4,886, where the one-clock model had 4,253 against 3,599. A read issued
inside back-to-back 64-beat bursts waits 133 clocks in a two-burst fetch
and 279 in a four-burst one, so the wait is the fetch and scales with it.
A save arriving mid-burst waits 76 clocks with the collector against 24
without, 33 against the bus's own 8-beat burst, and 12 against a DMA
transfer, which holds one grant and not a burst. A 1 KB DMA write is 512
grants and 256 snoops -- two grants a word, four times a collected fill --
and the same 1 KB as 16-beat bursts is 32 grants and 961 clocks in either
direction -- the bench's device model carries the write burst `sdram_ctrl`
lacks -- so a copy at that length is 64 grants and 1,922 clocks against
1,024 and 17,408, with a write-data stream into the arbiter the one piece
left to build. Capping the engine at 16 beats with one idle cycle between
bursts puts the bus's worst wait at 42 clocks for a fetch 1.7x longer; the
cap without that hole helps neither side unless the arbiter supplies the
hole itself, which it now can: one fairness bit (after a VRAM grant the bus
gets the next) reproduces the 90/58/42 clocks with no cooperation from the
requester and slightly cheaper fetches (719 against 748 at 8 beats), and a
32-beat cap lands at 58. That bit does not fit: -0.678 ns on `pll_hdmi` with
a register of its own, still -0.200 ns reusing the arbiter's `owner`, so it
stays in the patch with the rest. A third shape latches the window in one
register, `fair_win`, so the grant mux tests a bit rather than an owner code:
the bench cannot tell it from the others, and the fit puts it at -0.428, worse
than the compare. Three shapes, one behaviour and three different numbers is
the answer to the question the bit kept raising -- the video domain loses a
quarter of a nanosecond wherever the fitter moves logic, not where the logic
is. Timing the domain's worst path says the same thing in more detail: it is
`ascal`'s interpolator (`o_shift[17]` -> `o_hpixs.b[1]`, 5 ns of it
interconnect), and the two red trees fail on different paths inside it. The
pre-strict shipped tree's own seeds spanned 0.564 ns -- -0.526 at seed 2,
+0.038 at 4, -0.066 at 5 -- so which seed was fitted decided whether it
passed. Aiming at
the enable that fanout comes from does not help: a behaviour-identical second
copy of the bit, gating only the interpolator, fits at -0.068, 0.106 ns worse,
with the same shadowmask path still first. The cap itself is one constant in
the renderer and it does not fit either: halving `D3_CHUNK` to 32 beats
costs the merge four grant latencies (284 -> 312 clocks, 1,067 of 1,280) and
the fitter answers `pll_hdmi` -0.228, so a parameter change alone moves the
video domain 0.27 ns. A sanity pass against
GBATEK's DS data found the functional spec intact -- 67.027964 MHz ARM9 with
the ARM7 at half, 4 MB, 656 KB of VRAM in the same nine banks, 2 KB palette
and OAM, two 256x192 screens at 59.8261 Hz, 8 KB/4 KB four-way 32-byte-line
caches, 16
sound channels -- while the bus model runs three to eight times slower per
word than the real 16-bit bus at 33.514 MHz, because every halfword pays a
grant and a hold where the hardware pays a cycle. The write burst's data
path costs two halfwords of double buffering (32 flops)
once the source feeds a halfword a clock -- one register only manages a
beat every other cycle, and a source at half that rate starves 224 of a
512-beat burst for 1,185 clocks, 1.23x the burst cost and still 7.3x better
than word-at-a-time. The no-collector
columns are one bench built twice, and that recipe is in the bench's
header. Both shapes were in `fpga/docs/line-collector.patch`, retired on
2026-12-04 without rebuilding the row it was named for, so neither is in
the tree now; `nds-col-s4` and `nds-c4-s4` stay in `fits.csv` as what
those builds measured, and AREA.md says what the numbers do and do not
support.

`tb_arm9_cache_path` runs a program through the core with the cache on and
watches the bus rather than only the registers: 22 checks, ten of them by
bus-read count -- the first load's own read plus the other seven words of
its line, four hits that cost nothing, the value a store leaves in the
array, a byte and a halfword taken out of a cached word, a second line
filling into the next way without disturbing the first, an invalidate that
makes the next load pay again, and the cache switched off. `tb_arm9_icache`
does the same for fetches, and its counts are the whole argument: three
fetches before c1 bit 12 takes effect, then one line fill, then a loop of
eight iterations that reads nothing at all; a second line served after one
fill; and an invalidate that makes the very next fetch pay for a line it
had just been served from.

`tb_arm9_coherence` drives the snoop port the way the fabric does and
checks what the caches then do: a word written into main RAM behind the
cache's back is the word the next load returns, and it costs a fill again
-- 16 reads of the line instead of 8; the same for a code line, whose
subroutine is fetched twice; and a snoop of an address nothing holds
drops its set anyway, so the line beside it in that set pays for a fill
and line it did not need, while a line in another set keeps its own.
With the port tied off the bench fails four checks and returns the stale
word, which is the point of writing it.
`tb_arm9_cycles` is the other half of the argument: against an eight-cycle
bus, a loop of two fetched instructions costs 21.29 cycles an iteration
with c1 bit 12 clear and 8.28 with it set, and a loop of three plus a load
19.18 against 13.28. Against the two-cycle bus the other benches use a
hit costs exactly the miss it replaces -- the probe and the registered
read are two cycles themselves -- so a cache is worth nothing there; what
it buys is bus slots, and this bench is the one that says so.

`tb_arm9_snoop_cost` holds the drop to one line. Four lines of one set
resident and one of them snooped: the line that was written refills and
the three beside it keep their words, 40 bus reads in all against the 64
a set-granular drop paid -- the 24 words the wider drop used to throw
away. A snoop into a set holding nothing -- what a DMA writing a buffer in
address order does, consecutive lines being different sets -- costs
nothing at all.

What follows the caches, in the order the remaining work costs most:

* a burst fill that ships: two shapes built, measured and fitted (-0.302
  for 32 bytes, -0.074 for 16), both inside the seed noise's reach and
  neither green, so it waits for the domain's placement, not its area
* a write burst for the clean path: a dirty line cleaned to memory is the
  same 16 grants in the other direction, and `sdram_ctrl` has no write
  burst to give it
* the DMA channels' edge cases against cached memory -- source and
  destination in the same line, a channel started while a line is dirty
* the 3D path behind the current single-engine pipeline, including the
  DS's own divider and square root unit, which the geometry side leans on
* the protection unit's effect on the ITCM mirror: GBATEK notes the PU is
  what keeps software from running anywhere in the low 32 MB
* hardware: nothing in this tree has run on a board, so the stylus
  mapping, the TCM and every timing figure above are simulation only

### The shape of the box: the lid and the cheat folder

Two things outside the core shape what "done" can mean for the paths
around it, and neither is RTL.

**There is no lid.** The DS sleeps when the hinge closes. The core models
that as a held chord -- L2+R2 by default, **Touch & Pad → Lid close** --
so `EXTKEYIN` bit 7 reads closed and the screens go black while it is
held, and releasing it is the only "open" the firmware can see. With a
real BIOS the firmware watches that bit and can put the machine to sleep;
under the HLE boot there is no firmware loop to notice it, so the chord
gives the register and the black screens, not the sleep. A sleep state
machine of the core's own (or a BIOS path that runs the firmware's idle
loop) is the follow-up; a physical lid is not available on a MiSTer.

**The cheats live in `/media/fat/Cheats/NDS/`** (the user's folder,
under the SD root `/media/fat`). The core cannot read that folder: it only
sees a secondary file when the OSD hands it one on ioctl index 2, and
`hps_io` has no command for a core to ask Main to open a path. Automatic
pairing therefore stays a Main change: Main can send the matching file
from `/media/fat/Cheats/NDS/` after the ROM, and the core already takes
the text whenever it arrives. Until then `F2,.CHT` is the way in, as the
OSD section says.

### The console's housekeeping I/O

Three blocks of the console's housekeeping are mandatory for a firmware
boot and this core did not have them. Two of them are now here.

**The real-time clock** ([`nds_rtc`](rtl/bus/nds_rtc.sv)) is not a
register file: `4000138h` is a three-wire port the ARM7 bit-bangs (data,
clock, select), and the part is a Seiko S-35180 that takes an LSB-first
command byte and then shifts its parameters across the same three lines.
The core decodes all eight commands (status 1/2, date and time, time,
both alarms, clock adjustment, free register), keeps the counters in BCD
with month lengths and leap years (the BCD tens digit is included, so 2030
is not leap and 2032 is; 2099 rolls over to 2000), accepts the write path so
a game's set clock round-trips, checks the fixed command nibble 0110 and
ignores a bad command until chip select drops, reads the port's direction
and unused latches back as written, and latches a snapshot when the command
byte completes — which is why a seconds rollover in the middle of the
seven-byte date read cannot tear it. The edge is taken on the write that
raises the clock and the data line moves on the falling edge, matching the
part's timing
rather than a cycle later. The two alarms compare their day, hour and
minute fields when bit 7 of each alarm byte is set (a clear field is a
wildcard); a match at a minute change sets status 1 bit 4 or 5 and pulls
the shared `/INT` low for the matching minute. INT1's per-minute edge and
steady 1/2 modes are also modelled at one-second resolution (steady 2 is
stretched to its first second). Reading status 1 returns and clears the
auto-cleared flags, and writing its reset bit resets the chip to 2000-01-01
00:00:00 with the mode and general-purpose bits of that write. The selected
frequency modes and the 32 kHz output are not modelled.

**The SPI bus** ([`nds_spi`](rtl/bus/spi.sv)) carries the firmware flash,
the touchscreen controller and the power management device, selected by
`SPICNT[9:8]`. Bytes shift MSB first, one clock per bit; the reply for
each byte is prepared at the end of the previous one, and the chip select
(the hold bit) genuinely ends a command, so a sequence that forgets to
hold it behaves as it would on hardware.

* **Firmware flash.**  Games and the real BIOS read the user settings that
  live in the wifi flash at `3FE00h`/`3FF00h` — nickname, language, alarm,
  touch calibration. A 512-byte RAM shadows writes to those two blocks. With
  no image loaded, the blocks are synthesised by a generated table
  ([`fw_default`](rtl/bus/fw_default.sv), from
  [tools/gen_fw_default.py](tools/gen_fw_default.py)) in GBATEK's layout *with
  valid CRC16-CCITT protection*; the OSD **Language** row picks the language
  halfword and the CRC that covers it, so a game's text language follows the
  menu. With a 256 KB image loaded through **Load firmware** (F5) and stored
  in spare DDR3 by [`fw_flash`](rtl/bus/fw_flash.sv), reads take the shadow
  first, then the image, then the default (only with no image), so the whole
  `00000h..3FFFFh` map is readable. Writes stay volatile: uploading a changed
  image back to the HPS is not built. RDID/RDSR/READ/FASTREAD/WREN/WRDI/PP/PW/
  PE/SE are the part's own commands: programming only clears bits, a page
  erase walks the shadow a byte per clock, and the write-enable latch and
  busy bit follow through. With no image loaded, reads outside the two blocks
  return `FFh`, as an erased part does.
* **Touchscreen.**  The TSC2046 command byte (start bit, channel, 8/12-bit,
  single/differential) is decoded for X, Y, both pressure channels, the
  battery sensor, the microphone and temperature. An 8-bit conversion
  returns the top 8 bits of the 12-bit result (the low nibble zeroed, so
  the 8-bit value sits right after the dummy bit). Differential mode
  defines only channels 1, 3, 4 and 5 (Y, Z1, Z2, X); the
  single-ended-only channels (temperature, battery, AUX) read `FFFh` in
  differential mode. The temperature channels return a fixed 25 °C diode
  pair (`2E9h` for TEMP0 and `378h` for TEMP1). X and Y come from
  `input_mapper`'s stylus position through exactly the calibration the
  synthesised firmware advertises, so a game's readback and its settings
  agree; a released panel reports `000h` for X and `FFFh` for Y, per
  GBATEK.
* **Power management.**  Index byte then data byte: register 0
  (amplifiers, backlights, LEDs), 1 (battery), 2-3 (microphone amplifier
  and gain), 4 (brightness/power source). A write round-trips, so a game
  that enables the amplifier and reads it back sees what it wrote.

Both blocks sit in [`sys_io`](rtl/bus/sys_io.sv) with the timers, IPC,
maths unit and IRQ banks, decode at `main_bus`'s I/O window, and raise the
interrupts the DS wires them to: the SPI completion on ARM7 `IF.23`, and
the RTC's `/INT` on the SIO line, `IF.7`.

### The sixteen sound channels

The third mandatory block is now here too:
[`spu`](rtl/audio/spu.sv) replaces the framing stub with the real channel
engines. Each channel is a sampler. `SOUNDxCNT`/`SAD`/`TMR`/`PNT`/`LEN`
are a complete register file, a 16-bit counter in the 16.757 MHz half-rate
domain wraps every `65536 - TMR` ticks and asks a shared decode engine for
one unit (two PCM8 samples, one PCM16 sample, or four ADPCM nibbles out of
one 16-bit fetch), and the result runs through volume/128, the volume
divider, panning into left/right and the master volume into the 48 kHz
mix, clamped rather than wrapped. All three sample formats are GBATEK's:
signed PCM8 used as `sample << 8`, little-endian PCM16, and IMA-ADPCM with
the documented staged-shift decode against the 89-entry step table, whose
step index clamps at both ends.

Two details there are easy to get wrong and are worth stating. **Looping
restores the loop point's own state:** GBATEK says to set the loop start
into the data rather than the header, because "the index and pcm16 values
are reloaded to the values that have originally appeared at that
location". The loop point's `pcm16` and index values are those that first
appeared there, restored on each loop, so the loop point's bytes decode
as ordinary nibbles on the first pass. Only a loop point of 0 gets its
header read again, since that is where the header lives. **PNT+
LEN below four words hangs** with the busy bit set and no sound, exactly as
documented, and a one-shot's last sample is played before the channel goes
silent (or holds it, with `SOUNDxCNT` bit 15).

Sixteen parallel decoders would mean sixteen step tables and forty-eight
multipliers, so the channels are served one at a time by a shared
four-phase engine — latch, decode, scale, pan — with one table, one nibble
decoder and three multipliers for the whole SPU. A channel whose counter
wraps is held until its unit has been served, so a busy part cannot drop a
sample, only delay it a few clocks. Sample fetches are their own
`mem_arbiter` master at the lowest priority, one halfword per request; the
`spu` bench drives the register window the way the CPU does against a
sample-RAM model with a real handshake, and compares its captured 48 kHz
output with goldens from [tools/gen_spu_vectors.py](tools/gen_spu_vectors.py)
— an independent implementation of the documented decode and of this
core's scaling chain.

Capture has its real register block at `0x4000508`..`0x400051F`:
`SNDCAP0CNT`/`SNDCAP1CNT` (both byte-writable, bits 0-3 with bit 0 gated by
bit 7, bit 7 start/busy and clearing itself at the end of a one-shot), DAD
`0x4000510`/`0x4000518` (bits 26:2, readable) and write-only LEN
`0x4000514`/`0x400051C` in words (minimum one). Capture 0 samples on
channel 1's timer tick and capture 1 on channel 3's. Each tick appends one
PCM16 halfword or one PCM8 byte to the FIFO; PCM8 rounds toward zero when
the fractional MSB is set (positive down, negative up), as GBATEK's sound
notes specify. The FIFO writes words to the DAD buffer through the SPU's
`mem_arbiter` master; the buffer is LEN*4 bytes, loops from the start or
stops and clears bit 7 when one-shot.
The source is the mixer (left/right clamped, 20.8 fractional, or
channel-source bit1=1: channel 0 for unit 0 and channel 2 for unit 1
pre-pan at 16.8), with the hardware addition mode and its overflow quirks.
A 16-byte FIFO per unit buffers samples in four-byte words, drained as two
halfword bus writes when full or at the buffer end; ticks arriving with the
FIFO full are dropped. Unused
addresses `0x50A`..`0x50F` read zero. `tb_spu` checks the reset values,
the masks, byte writes, PCM16 and PCM8 writes, PCM8 rounding of negative
fractional samples, FIFO-full flush, one-shot completion, unit 1 channel
source, repeat wrapping and the master-enable gate, plus the unused
addresses.

**Still missing:** wifi, NAND saves, cart unlock, FLASH above its 64 KB
backed window, the rest of the 2D renderer (affine BG, bitmap BG modes,
affine/bitmap OBJ, mosaic, blending), the 3D features (textures, lighting,
fog, toon shading, edge marking, polygon clip, span fill), and the RTC's
selected-frequency and 32 kHz output modes. DSi-only extras —
the extended RTC command set, DSi-mode SPI, the 4 KB DSi flash — are out
of scope while the core targets NDS.

| Subsystem | this core |
|---|---|
| ARM9/ARM7, CP15, bus, DMA, timers, IPC, maths, IRQ, HALT | yes |
| RTC (`4000138h`) | **yes** (alarms 1/2, per-minute INT1 and `/INT`; frequency/32 kHz not modelled) |
| SPI: firmware, touchscreen, power | **yes** (HLE default, F5 image in DDR3) |
| AUXSPI cartridge saves | yes (chip, probe, erase row, `.sav` SD image load/save) |
| 2D engines A/B, VRAM banking | text BGs and regular OBJ; affine/bitmap, mosaic, blending in M3 |
| 3D geometry/raster | flat-shaded, untextured, alpha test |
| SPU channels | **yes** (capture to main RAM) |
| Wifi, DSi extras | no |

The fetch is a **read burst**, not a request per pixel, and that is what
made the layer fit its scanline. `sdram_ctrl` takes `rd_bst` + length +
stride, issues one READ per clock while the row is open and streams the
beats back on `bst_valid`; `mem_arbiter` grants a burst as one transaction
and forwards the stream; `vram_arbiter` hands it to whichever master was
granted. The merge pass asks for four 64-pixel chunks per line and
composites each beat the cycle it arrives. Measured in `tb_3d_path`: **322
clocks per line** uncontended (1139 when a 2D BG fetch collides with it)
against a 1280-clock line period, down from 3965 with per-pixel requests —
the merge now finishes well inside the line and the 3D layer holds a
steady image instead of repeating a line. The controller's own numbers,
from `tb_sdram_ctrl`: 64 halfwords land in 73 clocks (one ACTIVE, ~1.14
clocks/beat) versus ~10 clocks each on the single-access path, 78 clocks
when the walk crosses a bank/row boundary and precharges mid-burst, and 73
for the strided variant.

### The 2D fetch is burst-based too

`renderer_2d` used to issue one VRAM request per halfword, which is why a
BG line cost more than its 1280-clock period. Both engine ports on
`vram_arbiter` are now burst ports (`*_len` in, `*_bs_valid`/`*_bs_data`
out, `*_ready` at the end of the run), and the renderer fetches in the
units the hardware has:

* **A whole map row per fetch.** GBATEK's map blocks are 32x32 entries, so
  one burst of 32 halfwords covers a full row half; a 64-wide map takes
  two (the right half is 2 KB above the left). The row lands in `map_row[]`
  and every column entry is read from that buffer, so 32 tile columns cost
  one grant instead of 32.
* **A whole tile row per fetch.** Four bytes at 4 bpp, eight at 8 bpp, in a
  double buffer: while column N's 8 pixels composite, column N+1's row
  streams into the other buffer, so the fetch hides behind the composite
  instead of stalling it.
* **A whole sprite row per fetch** (w/4 or w/2 halfwords) into `sbuf[]`,
  instead of one round trip per halfword while drawing.

Measured in `tb_renderer_2d`, which charges a grant latency plus one clock
per beat and counts both: a 256-pixel 4bpp BG line with two 8x8 sprites and
the 3D merge takes **1039 clocks total — BG 425, OBJ pass 330, merge 284** —
in **35 grants / 100 beats**, against roughly one grant per halfword (~98
for this line) before the fetch became bursts. The BG phase alone is **425
clocks of the 1280-clock line period**; an 8 bpp 64x64-map line takes 512
clocks (34 grants, 192 beats, both map halves and four-halfword tile rows).

Each column of that walk now costs its eight pixels plus whatever is left of
the prefetch. The 4bpp palette-bank check and the next column's fetch ride on
the cycle that advances the column — where they used to be two states of their
own, and raising the fetch there is a clock earlier than the state it replaced
— so the burst lands behind the eight pixels and the wait between columns is
skipped outright. That took the BG phase from 567 to 504 clocks and the whole
line from 1196 to 1133. The backdrop fill, which wrote one pixel pair a clock,
now writes a quad — the line-buffer entries are 84 bits — so its 128 clocks are
64 and the line is 1069. Both palette-bank fills then stopped paying a
handshake per entry: the sixteen entries are issued one address a clock and
read two clocks behind, 17 clocks where it used to be 32, for the 4bpp BG bank
and a sprite's OBJ bank alike. Another 30 off the line — BG 440 -> 425, OBJ 345
-> 330 — and it is 1039 (`vvp /tmp/tb_rd +states` prints the per-state
histogram the figures come from).

### The per-line OAM scan is a pipeline

The OBJ pass was the next long pole: 128 OAM entries scanned with a
handshake per attribute cost **820 clocks**. The second OAM port is a
one-address-per-clock BRAM read (`oam_rd_a <= oam[oam_ra_a]` in
`main_bus`), so `renderer_2d` now walks OAM as a pipeline: ATTR0 of an
entry is issued the clock before its ATTR1, the y/height test runs as
ATTR1 comes back two clocks later, and no clock is idle. That is **258
clocks for all 128 entries**, down from 820 for the pass.

Hitting a sprite must not stop that pipeline — one attribute would be in
flight and get lost — so the walk records the entries that passed the test
in a 32-entry hit list and the sprite path draws them afterwards, in OAM
order (32 hits per line is the cap; the sprites beyond one are simply
dropped rather than corrupting the walk). Each sprite then costs its three
attribute reads plus the row burst it already paid for.

The same pass fixed an addressing bug the old code hid: an OAM entry is
four halfwords, but the address was `3*n + ostep`, so entry 1 would have
read entry 0's ATTR3. It is `4*n + ostep` now, and `tb_renderer_2d` puts a
second sprite in entry 1 to prove it.

So a sprite line fits: **1039 clocks against 1280** with two sprites and
the 3D layer on. Still open: 8 bpp BG resolves one palette colour per
read, a sprite wider than 8 pixels is addressed as one contiguous row
instead of GBATEK's 1D tile order (a pre-existing simplification, now a
single address function, `shw_addr`, that the row burst follows), a line
with more than ~30 sprites will still overrun, the fill is one pixel per
cycle versus the hardware's 15-cycle polygon budget, and fog/edge marking
are not implemented; the alpha test is in.

### VRAM addressing

The VRAM window is byte-addressed (0x06000000 + byte offset) and the
storage behind `vram_arbiter` is 16-bit, so the arbiter's decode halves
the window offset (`phys = bank_base + offset/2`) for every master: the CPU
window, the engine A/B fetch ports and the 3D frame alike. One address
unit per byte, one stored halfword per address unit, so consecutive
halfwords are one slot apart. That is what makes the bursts contiguous:
a 16-bpp frame pixel is the halfword at window offset `2*x`, the 96 KB
frame fits in a 96 KB slice of its bank, and a 64-beat BG run or a 256-pixel
line merge is one linear stream with no unused beats and no stride tricks.
`tb_3d_path` checks the layout end to end (pixel `(1,0)` sits at the very
next halfword after pixel `(0,0)`), and `tb_vram_arbiter` checks that both
the CPU window and the engines see the same storage.

## Memory & cartridge sizes

Pure DS support, region-free. The full ROM image is stored in the
DE10-Nano's **DDR3**, so every cart size fits without banking:

| Size | Example | Where it lives |
|------|---------|----------------|
| 32 MB / 256 Mbit | most late-era DS titles | DDR3 |
| up to 512 MB / 4 Gbit | DS maximum | DDR3 |

The download stream is buffered in a 64-line FIFO; `ioctl_wait` pauses
the HPS if DDR3 contention (with the scaler) backs up — no bytes can be
dropped. Header byte 0x14 (device capacity) is captured into
`rom_bytes`. SDRAM holds main RAM, WRAM overflow, VRAM bank storage
and cart save data; `mem_arbiter` shares it between the bus RAM window
(CPU traffic), the cart save path (fixed priority, saves are
latency-sensitive bursts) and the VRAM path behind `vram_arbiter`. The
space above those regions is free, and the optional Slot-2 RAM expansion
pak takes it, seen by both CPUs at 0x09000000. The **Slot-2 RAM
expansion** OSD row picks the size, and each one is backed by real
storage:

| row | window | backing |
|---|---|---|
| Off | nothing decodes | -- |
| 8 MB | 0x09000000..0x097FFFFF | SDRAM 0x700000, the official pak |
| 16 MB | 0x09000000..0x09FFFFFF | SDRAM 0x700000, the unofficial pak |
| 32 MB | 0x09000000..0x0AFFFFFF | DDR3 line 0x200_0000 (256 MB in) |

The 8 and 16 MB paks fit the SDRAM module beside main RAM, the save area
and the VRAM banks; the 32 MB pak does not (16M halfwords on its own), so
it lives in DDR3 past the four cart slots and shares that port with the
cart ROM through `ddr_arb`. It is the slow one of the three: a halfword
costs one DDR3 line plus 4 clk_sys of shim (`tb_exp_ddr` measures that
against two bridge latencies), and it waits behind whatever cart line is
in flight. The shim keeps the line it just fetched, and once the bus has
been quiet for 8 cycles it fetches the next one, so the second half of a
32-bit access costs no line at all and a prefetched line answers in 2
clk_sys against 6 for the fetch it replaces. Stores are collected the
same way: the two halfwords of a 32-bit store merge into one line, and a
write is answered in 2 clk_sys without waiting for DDR3 at all.
`tb_pak_worst` puts numbers on the contended case with a 7-cycle line in
the model: 12 clk_sys for a lone access and 19 with the cart re-requesting
every free cycle, while the cart still gets nearly two lines through per
pak access (14 across 8).

A slot-2 device cannot coexist with it at
0x0A000000, so the 32 MB size shadows the motion pak. With the row Off
nothing decodes there, which is what a DS with an empty slot sees.
`EXMEMCNT.7` does not gate it: on hardware that bit is
GBA-slot ownership (0 = ARM9, 1 = ARM7, GBATEK), and the core keeps it as
the plain read/write register it is, so the OSD row alone is the pak's
presence.

The **Motion pak** row is the other slot-2 device. With it On, reads in
0x0A000000 -- GBATEK's SRAM area, which this core does not decode yet,
since the save path is still a stub -- answer the retail Motion Pack's
byte sequence, and the pad's sticks are its three axes: the left
stick's X and Y, and the right stick's Y for Z, all 0x80 at rest. A
word read returns 0xFC00 (the value the pack's detector looks for);
byte reads then walk 17 steps -- 0x00, four 0x03, then X, Y and Z as
four two-bit chunks each, most significant pair first -- which is the
sequence Tony Hawk's Motion polls. The protocol is not vendor-documented
(it comes from community protocol notes), so treat
the row as unverified rather than working: nothing here has been
compared with the accessory or a game. The bus bench does check the whole
sequence -- the detector's word, the five-byte poll, all twelve axis
reads, the wrap, the deadzone and the 64 KB guard -- and passes under
iverilog 11. A read wider than a byte -- word or halfword -- answers 0xFC00 and
leaves the sequence where it was, so only single-byte reads walk it; a
stick inside a six-step deadzone (of 127) reports 0x80,
and the row claims only the first 64 KB of the page --
0x0A000000..0x0A00FFFF -- so the rest stays open bus for a save decode
to use later. With the row Off the window is open bus, exactly as it is
without the device. Note that the left stick is also what drives the
stylus cursor in the cursor modes, so a game that enables both sees the
tilt move the pointer as well. Writes into the window are accepted and
change nothing, which is what an unwritten device does.

The cart window read bridge (`win_*`) is wired to
`main_bus`
with a pending latch so a request survives DDR busy periods. A line is
8 bytes and a fetch burst walks the four halfwords in it, so the read
side keeps the line it last fetched (`pf_line`/`pf_data`) and answers
the other three halfwords without touching DDR — one round trip per
line instead of one per halfword. The cache is dropped when a download
rewrites the slot and when the slots are cleared, so it can never serve
bytes from the game that was just replaced.

### Four game slots and the boot menu

A MiSTer core never sees the SD card. The HPS opens one file per OSD
selection and streams it over `ioctl`; there is no directory call, so a
core cannot list a games folder however much it might want to. What a
core *can* do is hold more than one game, which is what this one now
does:

- **Four slots, 64 MB each** (256 MB of the 1 GB DDR3). 64 MB is forced
  by the cart window itself — `win_addr` is 26 bits, so a game can only
  ever see that much — and each slot's region is a fixed `slot << 23`
  line offset, so a download never straddles another game.
- **Names without file names.** The first 16 bytes of every DS ROM
  header are kept per slot as the download streams past: `0x00..0x0B` is
  the title in ASCII and `0x0C..0x0F` the four-character game code (`AMCE`
  is Mario Kart DS, USA). The menu renders both with the 5×7 font. No
  HPS involvement, no sidecar list file, no parsing of the SD card — and
  the code is what tells two regional variants apart, since they share a
  title.
- **Sizes come from the header too.** Byte `0x80` of the same header is the
  capacity the game declares, latched per slot and drawn right aligned in
  columns 23..26 (` 32M`, `128M`, `512M`). A slot holds 64 MB, so this is
  what shows, before `A` is pressed, that a 128 MB game will be cut off
  when it loads; the footer repeats `64M SLOT` for the limit itself. It is
  the declared size rather than the file's length, so a trimmed dump still
  reports the full figure, and a file that never presents byte `0x80` shows
  no size at all instead of a guessed one.
- **Each slot's save type is measured, not remembered.** A DS cartridge
  cannot tell you one: the header has no save-type field. A real cart is
  classified by probing its AUXSPI interface (GBATEK, *DS Cartridge
  Backup*), so that is what the core does: `rtl/cart/save_spi.sv` holds the
  chip the slot describes — EEPROM 0.5K (M95040), 8K (M95640), 512K
  (M95512) and 128K, FRAM 8K and 32K (FM25L256), FLASH 256K (M45PE20),
  512K (45PE40V6), 1M (45PE80V6) and 8M (MX25L6445E), plus the NAND
  record that is not SPI backup memory. These are the OSD row's names:
  its `EEPROM 512K` is the 512 Kbit M95512 (64 KB), while `EEPROM 128K`
  is 128 KB. `rtl/cart/save_probe.sv` walks the sequence a real M4 would:
  the RDSR top nibble picks the 0.5K part, the RDID capacity byte picks the
  FLASH size, a 16-bit signature
  read-back separates the 24-bit 128K part from the 16-bit EEPROM/FRAM
  families, address mirrors pick 8K from 32K from 64K, and the WIP bit
  tells EEPROM from FRAM. The answer, not the OSD row, is what the menu
  draws in columns 28..31 as `E512`, `E8K`, `E.5K`, `E128`, `F256`,
  `F512`, `F1M`, `F8M`, `FR8K`, `FRAM`, `NAND` (blank for none).
  The row still *seeds* the cart: it says which game is being loaded, so
  the probe has a part to interrogate, and it edits the active slot's game.
  `rtl/cart/save_type_map.sv` translates the row's option index into the
  internal part code, so each choice seeds the part that its label names.
  Two consequences are drawn rather than hidden: `AUTO` (no part) shows
  nothing, and a `NAND` record shows nothing either, because NAND cartridges
  answer the SPI backup commands with open bus (FFh) — the column reports
  what the bus said. The probe writes a two-byte signature, reads it back
  through the candidate address mirrors to size the part, and restores the
  original bytes, so an existing save image is left as it was found.
- **A save image loads and saves through SD slot 0.** `rtl/cart/save_file.sv`
  takes the image Main mounts from `saves/NDS/<rom>.sav` (F1's `S` flag)
  and copies its first 64 KB into the chip when it is mounted. A `.sav`
  sent over the ioctl download stream also fills the chip, recognised by
  its extension through `ioctl_file_ext`, not a guessed index. **Save save
  data** (status 122) copies the chip's 64 KB back to the image one
  512-byte sector at a time. The chip has one read port, so the engine
  borrows it while filling a sector; the chip is held in reset while the
  engine touches its memory, and probe, erase and a new save wait until
  the engine is idle. The mounted image and its ready state survive a core
  reset; a reset during a load restarts the copy from sector 0. **Save
  save data** is blocked while the boot menu is on a slot other than the
  most recent F1 load, so a save cannot go into another game's file. A
  read-only mounted image still loads into the chip, but **Save save data**
  is blocked until a writable image is mounted. `tb_hps_io_sd` drives the
  real `cart_slot`, `save_file` and `save_spi` through a model of the
  `hps_io` SD mailbox at the minimum legal block timing (3-clock 0x17 data
  words and 2-clock 0x18 reads), checks every loaded sector byte, and
  routes the read-only mount through `cart_slot` to its blocked Save
  action. The chip backs only the first 64 KB of a part larger than that
  (EEPROM 128K and the FLASH sizes), so a longer image loads its first
  64 KB and the rest is dropped.
- **The erase row uses the chip's real command path.** It takes the chip
  over briefly while the probe is idle: FLASH gets WREN then chip erase
  (60h) and waits for WIP; EEPROM and FRAM have no erase command, so WREN
  plus WR (02h) of `FFh` writes the capacity, page by page with WIP waits
  for EEPROM and one streaming transaction for FRAM. The 0.5K EEPROM uses
  its 8+1-bit commands (02h low half, 0Ah high half) and the 128K EEPROM
  its 24-bit address. `tb_cart_slot` drives OSD option indices through
  `save_type_map` and checks the FLASH window erase, the EEPROM
  0.5K/8K/128K windows and the FRAM 8K/32K streams.
- **A download fills the lowest empty slot**, or overwrites in rotation
  once all four are full, and the new game boots straight away as before.
- **The slot list survives a core reset** (it is in the cart, not in the
  reset domain), because booting a game *is* a core reset; otherwise the
  menu would empty itself the moment it was used.

`Select` on the pad, or **Cartridge → Boot menu**, opens the picker:
eight-pixel cells, 32×48 characters, four rows each showing the slot number,
the ROM's title, its game code, the size it declares and that slot's save
type — columns 7..16, 18..21, 23..26 and 28..31, one blank cell between
fields, the highlighted row barred from column 4, and `Up`/`Down` to move.
`A` resets the core onto the highlighted slot through the same reset path as
`R`, so a game switch is a clean boot that brings that slot's own save type
with it and leaves everything else unchanged. An empty slot does nothing,
and when nothing has been staged the menu says `NO GAMES LOADED` rather
than showing four blanks. **Clear game slots** empties the list.

Where the games come from: **Cartridge → NDS** is the `.nds` loader — the
`F1` entry declares the `NDS` extension, and the HPS matches extensions
case-insensitively (`ScanDirectory` compares with `tolower`), so `.nds`,
`.NDS` and `.Nds` all list. The core name in `CONF_STR` is `NDS`, so
MiSTer opens the browser in `/media/fat/games/NDS` and keeps saves in
`/media/fat/saves/NDS`, wherever the `.rbf` file lives. All of that is the
HPS's side of the
wall: the core is handed bytes and nothing else, which is why the menu
names games from their headers instead of file names. Should another
extension ever be wanted, MiSTer packs them three characters each with no
separator (`F1,NDSBIN`).

`rtl/video/boot_menu.sv` draws straight into the video path the way the
panel overlay does — one pixel clock enable, DE/HS/VS carried through — so
it costs no frame buffer and no BRAM beyond the font. Its character map
leaves `0x20` as a blank cell (a space is a space, not the `?` fallback),
`0x00` as the padding short titles end with, and anything else unmapped as
`?`.

## Layout

```
fpga/
  NDS.sv                  core top (module emu): OSD menu, status decode,
                          instantiates everything below
  NDS.qpf / NDS.qsf       Quartus project (adapted from Template_MiSTer)
  NDS.sdc                 timing constraints (Template-style; top-level
                          clocks come from sys/sys_top.sdc)
  files.qip               source list — add new files HERE, never in the IDE
  sys/                    MiSTer framework vendored from Template_MiSTer
                          (hps_io, osd, scaler, sys_top, PLLs, pins) —
                          keep in sync with upstream, do not edit
  rtl/
    pll.qip / pll.v       core PLL wrapper required by the framework
                          (sys/pll_q17.qip references it)
    video/video_timing.sv     HDMI 256x384 plus three CRT modes (240p
                              side by side, 240p single, 31 kHz); the
                              HDMI refresh is 59.82/59.95/60.00 Hz
                                                            [SIM-VERIFIED]
    video/screen_composer.sv  dual-screen placement, rotation,
                              swap, brightness            [SIM-VERIFIED]
    video/video_filter.sv     spatial filter: soft/smooth/sharp
                              (one-line buffer, 1 CE latency) [SIM-VERIFIED]
    video/palette.sv          colour profiles: DS LCD, vivid,
                              warm, cool, grayscale         [SIM-VERIFIED]
    video/lcd_overlay.sv      MT-32-pi OLED stream -> 8 Kbit
                              framebuffer -> picture overlay    [SIM-VERIFIED]
    video/boot_menu.sv        in-core game picker: slot title + game
                              code, drawn over the picture, pad-driven
                                                                [SIM-VERIFIED]
    video/replay_status.sv    the input log's state along the bottom row:
                              REC/FULL, PLAY/END with position and
                              length, EMPTY, from the recorder's own
                              decimal counters                     [SIM-VERIFIED]
    video/font5x7.sv          5x7 font for the menu (A-Z, 0-9,
                              punctuation)                     [SIM-VERIFIED]
    video/renderer_2d.sv      shared 2D text renderer: BG0-3, OBJ,
                              backdrop, palette cache, line buffers,
                              burst fetch (map row / tile row / sprite
                              row), pipelined OAM scan + hit list,
                              3D layer merge (engine A)    [SIM-VERIFIED]
    video/engine_a.sv         2D engine A wrapper (reg/pal/OAM/VRAM)
                              [SIM-VERIFIED]
    video/engine_b.sv         2D engine B wrapper              [SIM-VERIFIED]
    video/vram_arbiter.sv     VRAMCNT bank map, MST decode,
                              CPU>3D>engine grants, 3D frame write and
                              read masters, burst ports for engine A/B
                              and the 3D read, SDRAM master   [SIM-VERIFIED]
    video/geometry_engine.sv  GXFIFO decode (GBATEK table), 4.12 matrix
                              stack, MTX_* load/scale/translate/multiply,
                              VIEWPORT, all six VTX formats, GXSTAT;
                              32-bit (4.12) vertex output          [SIM-VERIFIED]
    video/raster_engine.sv    triangle/strip/quad assembly, bbox clip,
                              edge-function fill, RGB555 pixel stream,
                              W-buffer depth test
                                                                  [SIM-VERIFIED]
    cpu/arm9_core.sv          ARM946E-S: ARMv5TE ARM + Thumb
                              (BLX, CLZ, the QADD/QSUB family, SMUL/SMLA xy,
                              LDRD/STRD), CP15, CPSR/SPSR banks, the six
                              exception vectors, HALT, bus master, one-word
                              fetch buffer                [SIM-VERIFIED]
    cpu/arm9_cache_tag.sv     the ARM9's cache tags, a valid bit per set
                              and way, the data cache's dirty bits, every
                              c7 maintenance command acting on them, the
                              probe the load path decides on, and the
                              snoop that drops a line another master
                              wrote into
                                                          [SIM-VERIFIED]
    cpu/arm9_cache_data.sv    the lines themselves: four ways of eight
                              words per set behind one byte-enabled write
                              port and one registered read port; the data
                              cache's 4 KB serves loads and the 8 KB of
                              instruction cache serves fetches
                                                          [SIM-VERIFIED]
    cpu/arm7_core.sv          ARM7TDMI: ARMv4T ARM + Thumb, CPSR/SPSR
                              banks, exceptions, HALT, bus master, one-word
                              fetch buffer (Thumb halfwords share a bus read)
                                                          [SIM-VERIFIED]
    cpu/swi_hle.sv            the BIOS SWI bank: Div, Sqrt, CpuSet/CpuFastSet,
                              LZ77/RL decompress, Halt, IntrWait/VBlankIntrWait,
                              one bus access in flight
                                                          [SIM-VERIFIED]
    cpu/swi_share.sv          one swi_hle for both cores: round-robin grant,
                              the engine's bus access routed onto the owner's
                              master, completion back to that core only
                                                          [SIM-VERIFIED]
    cpu/cpu_ce.sv             the DS's 2:1 CPU clock ratio as enable
                              patterns (Normal / ARM7 x2 / ARM7 x4)
                                                          [SIM-VERIFIED]
    cpu/cpu_ce_bridge.sv      clock-enabled bus adapter: holds a response
                              that lands on a gated-off cycle so it is not
                              lost (main_bus blocks a master until it
                              retires the access)            [SIM-VERIFIED]
    bus/main_bus.sv           DS memory map, both CPUs + DMA, round-robin,
                              cart window, VRAM, engine ports, GX command
                              window, cheat patch, timers ticked from the
                              ARM7's clock enable, and the snoop strobe
                              for a write into main RAM that was not the
                              ARM9's                        [SIM-VERIFIED]
    bus/bios_rom.sv           16 KB ARM7 and 16 KB ARM9 BIOS storage,
                              F3 / F4 loader writes, completion flags and a
                              registered read port            [SIM-VERIFIED]
    bus/fw_flash.sv           256 KB firmware flash image in DDR3 (F5 loader),
                              one-line cache read port for the SPI flash
                                                          [SIM-VERIFIED]
    bus/dma_engine.sv         4 GBATEK DMA channels: immediate/vblank/
                              hblank, repeat, IRQ, paced on the ARM7's clock
                              enable (a response cannot be lost to the gate)
                                                          [SIM-VERIFIED]
    mem/sdram_ctrl.sv         32 MB SDRAM controller (CL3, refresh, BE,
                              one open row per bank, PRE before a new
                              row, PRE-ALL before refresh, strided
                              read bursts, one READ per clock
                                                          [SIM-VERIFIED]
    mem/mem_arbiter.sv        three-master SDRAM arbiter (bus + save + VRAM)
    cart/cart_slot.sv         ROM -> DDR3 with line FIFO + backpressure,
                              capacity detection, CPU window bridge,
                              four 64 MB game slots + ROM header titles
                                                          [SIM-VERIFIED]
    cart/ddr_bus_bridge.sv    the cart's 67.027964 <-> 50 MHz crossing:
                              one 64-bit line per transaction, level ack
                                                          [SIM-VERIFIED]
    cart/cheat_engine.sv      Action Replay DS parser (GBATEK types
                              0-A) + RAM read patching       [SIM-VERIFIED]
    input/input_mapper.sv     MiSTer pad -> DS KEYINPUT, stylus, mic
    audio/audio_filter.sv     EQ presets (warm/bright/bass) +
                              mid/side stereo width          [SIM-VERIFIED]
    audio/mt32_select.sv      OSD synth/bank -> Pi request bytes + the
                              reload pulse when either changes [SIM-VERIFIED]
    audio/spu.sv              16-channel SPU: register file, PCM8/PCM16/
                              ADPCM, looping, panning, 48 kHz mix  [SIM-VERIFIED]
  tb/tb_video_timing.sv   three refresh modes          [SIM-VERIFIED]
  tb/tb_composer.sv       dual-screen placement        [SIM-VERIFIED]
  tb/tb_video_filter.sv   pass-through, uniform blend, step edge [SIM-VERIFIED]
  tb/tb_palette.sv        colour profiles              [SIM-VERIFIED]
  tb/tb_audio_filter.sv   pass-through, width, EQ, saturate     [SIM-VERIFIED]
  tb/tb_input_mapper.sv   keys/stylus/mic              [SIM-VERIFIED]
  tb/tb_arm7.sv           ARM7 programs through a bus model: ARM+Thumb
                          decode, shifter, multiply, B/L/BL, load/store,
                          LDM/STM, halfword + signed loads, SWP, Thumb
                          PUSH/POP, BX, SWI/IRQ vectors, HALT
                                                          [SIM-VERIFIED]
  tb/tb_arm9.sv           ARM9 programs through a bus model: ARMv5TE ARM +
                          Thumb decode, the media instructions and the sticky
                          Q flag, LDRD/STRD, the DS's alignment rules, the
                          user-mode bank, CP15, the SWI/BKPT/undefined/IRQ
                          vectors, Thumb BLX/BKPT/PUSH/POP, HALT
                                                          [SIM-VERIFIED]
  tb/tb_cpu_clk.sv        both cores on the real bus: the enable pattern
                          (2:1 / 1:1 / 1:2), the same program run on each
                          core, and the ARM7's own cycles at half rate
                                                          [SIM-VERIFIED]
  tb/tb_ddr_bridge.sv     the cart's 67.027964 <-> 50 MHz crossing: one line
                          per transaction, held strobes, level ack
                                                          [SIM-VERIFIED]
  tb/tb_sys_clk.sv        system I/O on the ARM7's clock: a timer counts one
                          count per enable (both CPU's sets), the prescaler
                          divides those, and the RTC's second divider stays
                          on its own crystal reference       [SIM-VERIFIED]
  tb/tb_cart_slot.sv      DDR3 download + capacity + four game slots,
                          save-type OSD index mapping, SD save-image
                          load/save arbiter, read-only Save guard
                                                          [SIM-VERIFIED]
  tb/tb_hps_io_sd.sv      hps_io SD mailbox timing through cart_slot:
                          3-clock 0x17 load, 2-clock 0x18 save, read-only
                          path and guard                    [SIM-VERIFIED]
  tb/tb_boot_menu.sv      menu layout, bar, boot pulse, passthrough
                                                          [SIM-VERIFIED]
  tb/tb_replay_status.sv  the status strip's five states, digits, bar edges
                                                          [SIM-VERIFIED]
  tb/tb_arm9_cache_tag.sv tags and line state at both geometries: fill,
                          hit, dirty, the c7 forms, lockdown
                                                          [SIM-VERIFIED]
  tb/tb_arm9_cache_data.sv the line store: ways, words, byte lanes, both
                          geometries, the registered read, the enable
                                                          [SIM-VERIFIED]
  tb/tb_arm9_cache_path.sv the serving path through the core: a miss and
                          its fill, hits that cost no bus read, a store
                          the array keeps, byte and halfword lanes, a
                          second line into the same set, invalidate
                                                          [SIM-VERIFIED]
  tb/tb_arm9_icache.sv   the fetch path through the core: a line filled
                          once and served without a bus read, ARM and
                          Thumb words out of the array, an invalidate
                          that makes the next fetch pay again
                                                          [SIM-VERIFIED]
  tb/tb_arm9_coherence.sv  a write into main RAM from another master drops
                          the line that holds it: the next load pays a fill
                          and returns the new word, a code line is fetched
                          again, and a snoop elsewhere leaves it alone
                                                          [SIM-VERIFIED]
  tb/tb_arm9_cycles.sv    what the caches are worth in clocks: a fetch loop
                          and a load loop against an eight-cycle bus, each
                          run with its cache off and on
                                                          [SIM-VERIFIED]
  tb/tb_arm9_snoop_cost.sv one snooped line, one refill: four ways of a set
                          filled, one snooped, the other three kept; a snoop
                          into an empty set costs no reads at all
                                                          [SIM-VERIFIED]
  tb/tb_main_bus.sv       fabric: masters, RAM, cart, slot-2 pak, cheat, IO,
                          BIOS ROM load/decode/reset, a VRAM stand-in, and
                          what the snoop covers -- main RAM from another
                          master, and nothing else
                          [SIM-VERIFIED] (also built with -DPAK_REAL, which
                          puts the real DDR3 shim behind the pak checks)
  tb/tb_exp_ddr.sv        the 32 MB pak's DDR3 shim: lines, lanes,
                          byte enables, held-request beats, the line
                          cache and its prefetch            [SIM-VERIFIED]
  tb/tb_ddr_arb.sv        the cart, pak and firmware requester sharing
                          DDR3: ack routing, busy while waiting, writes,
                          reset, no starvation             [SIM-VERIFIED]
  tb/tb_pak_worst.sv      the pak's worst case behind a cart that never
                          stops asking                      [SIM-VERIFIED]
  tb/tb_cheat_engine.sv   file parse + types + guard    [SIM-VERIFIED]
  tb/tb_renderer_2d.sv    text BG/OBJ render, hflip, line swap, 3D
                          layer merge and priority, 64-wide 8bpp map
                          (two map bursts, four-halfword tile rows),
                          second sprite in OAM entry 1 (4-halfword
                          entry stride), per-line cost, per-phase
                          timing and VRAM grant counting  [SIM-VERIFIED]
  tb/tb_dma_engine.sv     4 channels, triggers, repeat, IRQ [SIM-VERIFIED]
  tb/tb_dma_display.sv    split DMA banks + display IRQs on real main_bus,
                          sys_io and two DMA engines        [SIM-VERIFIED]
  tb/tb_nds_top.sv        NDS.sv top wiring: scanline timer, per-CPU
                          display IRQs and split DMA engines
                                                          [SIM-VERIFIED]
  tb/tb_bios_boot.sv      NDS.sv real-BIOS boot: F3/F4 image load, reset
                          vectors without a cart, SWI vectoring with the HLE
                          bank bypassed                         [SIM-VERIFIED]
  tb/tb_vram_arbiter.sv   bank map, MST decode, priority, 3D write-back
                          and 3D layer burst read-back    [SIM-VERIFIED]
  tb/tb_geometry_engine.sv GXFIFO decode, matrix stack, viewport, the
                          six vertex formats, MTX_LOAD_4x3 and MTX_MULT,
                          vertex emission, command resync [SIM-VERIFIED]
  tb/tb_raster_engine.sv  triangle and quad fill, strip assembly,
                          colour, clipping, degenerate primitives,
                          W-buffer depth test, frame clear
                                                          [SIM-VERIFIED]
  tb/tb_3d_path.sv        end-to-end: GX triangle and quad -> rasterizer
                          -> VRAM -> engine A composite -> visible pixel,
                          through the real memory chain    [SIM-VERIFIED]
  tb/tb_sdram_ctrl.sv     controller vs a strict device model: init,
                          open-row reuse, row crossing, byte masks,
                          refresh, request-latch coverage, linear and
                          strided read bursts              [SIM-VERIFIED]
  tb/tb_lcd_overlay.sv    panel stream captured and drawn 1:1, box
                          edges, passthrough, option off, new frame
                                                          [SIM-VERIFIED]
  tb/tb_mt32_select.sv    mode/index request, one reload pulse per
                          change, none for a bank change in MT-32 mode
                                                          [SIM-VERIFIED]
  tb/tb_mic_adc.sv        LTC2308 model on the bus: twelve bits reach the
                          sample, a later conversion replaces it, 96
                          conversions measure 2 ms (48 kHz)  [SIM-VERIFIED]
  tb/sdram_model.sv       behavioural SDRAM device with command counts
                          and protocol checks (shared by both benches)
```

## Build

Prerequisites: **Quartus Prime 17.0.x** — the MiSTer project mandates
17.0.x (17.0.2 recommended, Lite or Standard license; newer versions
introduce project-setting incompatibilities with no benefit for the
Cyclone V). The MiSTer framework is **already vendored** in `fpga/sys/`
(hps_io, osd, scaler, sys_top, PLLs, pin map) exactly as shipped by
Template_MiSTer — no copy step needed.

```bash
cd fpga
quartus_sh --flow compile NDS            # or open NDS.qpf in the IDE
```

`NDS.qsf` is set up for **area**, not speed: `OPTIMIZATION_MODE "BALANCED"`,
`OPTIMIZATION_TECHNIQUE AREA`, `ALM_REGISTER_PACKING_EFFORT HIGH` and
`SYNTH_TIMING_DRIVEN_SYNTHESIS OFF`. Mapping the same sources with the older
speed settings costs 885 combinational nodes and 962 ALMs, and those 885 nodes
are the difference between passing the mapper's `170011` node check and
tripping it, so they are worth keeping unless you deliberately trade area for
Fmax.

### Seed policy

The same tree fitted at three seeds spans 0.564 ns on `pll_hdmi` -- -0.526 at
seed 2, +0.038 at 4, -0.066 at 5 -- and two of the three fail the slack rule.
A green build is therefore a green placement unless the seed is fixed before
the fit, so the rule is:

- **The seed is declared, not found.** Seed 4 is the release seed and it sits
  in `NDS.qsf` (`set_global_assignment -name SEED 4`) before the build. Every
  quoted figure names the seed it was fitted at; `reports/fits.csv` carries it
  in its own column, read from each fit's QSF rather than from its label.
- **Two seeds or no claim.** A tree ships only when it is green at seed 4 and
  at seed 2, the harsh end of the measured spread. One green fit is a
  candidate; the pair is the release.
- **A second seed that fails is a design answer.** No hunt through seeds 1, 6
  and 7 until one passes: if seed 2 fails, the change has less margin than the
  spread it has to survive, and the next attempt is a design that reads green
  at both, or nothing. A hunt's rows stay in `fits.csv` as measurements and
  never become the shipped row.
- **Both fits are recorded and the document matches them.** `--record` each
  one, and `area_audit.py --check-shipped` must still find AREA.md's shipped
  row in the ledger on the same tree at the same settings.
- **Effort is not a knob; seeds are.** Effort 10 and 12 produce the same
  3,707,004-byte rbf and the same slacks on one tree, so a fit spent on effort
  buys nothing where a fit spent on a second seed buys the answer.
- **The check enforces it.** `area_audit.py --check-shipped` needs the shipped
  row's tree in `fits.csv` at two different seeds. A tree with one seed fails
  the check; a tree whose second seed is red passes with the exception
  printed, so the state of the release is on every run rather than in memory.

The current tree (`de555cc49353`, OSD rotation 0/180 and the ascal
compare fix) is green at both seeds on every clock: seed 4 reads
`pll_hdmi` +0.123 and `emu` +0.089, seed 2 reads `pll_hdmi` +0.437 and
`emu` +0.491, with 70 and 42 free LABs (4,121 and 4,149 of 4,191;
AREA.md, *OSD rotation is 0 and 180 only, with an ascal compare fix*). It
keeps the strict6f change that sets the NDS scaler to `OHRES(2048)`, so
the output width
cap is 2048 columns (was 2304); the ascal stage check drives ascal
with `OHRES(2048)` at 1920 and 2048 columns. A 9-bit polyphase encoding
was fitted at both seeds and rejected: it added LAB sites (4,189 and 4,191)
and missed `pll_hdmi` at both seeds (-0.039 and -0.035 ns), so that
round left ascal unchanged (AREA.md, *Rejected 9-bit polyphase sum
encoding*). The paragraphs below record the earlier ladder hunt, and they
use "shipped tree" for the pre-strict tree (`dca8d3291a78`). The nearest
miss was ascal's output stage, fitted at four seeds: green at 1, 4 and 5
(+0.215, +0.092, +0.046), red at 2 by 0.032 (AREA.md, *An output stage in
`ascal`*). It still fails the pair, so it waited in what is now
`fpga/docs/ladder.patch` (*The ladder, saved* in AREA.md), like the
rest. The register aimed at that
seed-2 path -- one stage on the OSD's four inputs -- takes the path out of the
list and lands at -0.793 at the same seed (AREA.md, *A register at the OSD
input*), so it waited there too. A 27-flop control on the same stage tree,
placed behind the status bus instead of in the video path, is green at that
seed (+0.285): what fails is where the register sits, not its count (AREA.md,
*27 flops that are not on the path*). Splitting the border enable's four
comparators across the shift that already carries them takes the targeted
path out of the list and moves that seed 0.611 ns, to -0.182 -- still red, so
it waits too (AREA.md, *Pipelining the border enable*).

Differently placed, the same idea works: the OSD's line-start compare,

registered against `h_osd_start - 1` so the pixel alignment is kept by

construction, is green at seed 4 -- `pll_hdmi` +0.186, TNS 0.000, no

failing endpoint in the hundred paths asked for -- for 1,300 more ALMs

(AREA.md, *The OSD compare, registered*). Seed 2 is fitted now and green
too -- +0.145, TNS 0.000, no failing endpoint -- so the tree carrying the
cut is the first in the ledger to meet the pair (AREA.md, *The OSD cut at
seed 2*). That tree was `docs/ladder.patch` then: applied to `HEAD` it rebuilt
`a800a794a79f`, the id both fits carry, so the pair was reproducible
instead of two build directories nobody can check out, and
`docs/line-collector.patch` and `docs/precise-snoop.patch` were retired
with it (AREA.md, *The ladder, saved*). The patch has since changed:
the strict tree took the border split into `ascal.vhd`, and the current
patch no longer rebuilds that historical id. Both fits ran at four processors
where the release setting is `ALL`, and four attempts at that setting
have been killed by the guard, none of them past analysis, so the pair
is the ladder's evidence and not a release row. The pre-strict shipped tree
had the same control: `HEAD` at four processors reproduced `nds-hdr-s4` and
`nds-ship-s2` column for column at both seeds, +0.038 and -0.526, so the
count bought runtime rather than a different fit (AREA.md, *The control*).
The ladder's own price splits at seed 4: `ascal`'s stage with one enable
reads -0.398 and 45 failing endpoints, with the duplicated enable +0.139
and none, and that tree is green at seed 2 as well (+0.169) without the
OSD rungs (AREA.md, *Splitting the ladder*). That tree is
`fpga/docs/enable-dup.patch` now: applied to `HEAD` it rebuilds the id both
of its fits carry. The OSD input registers, fitted without the compare that
goes with them, read -0.199 and -0.183 ns against that tree and put the
failing endpoint in the OSD's own mux; the pair only works together (AREA.md,
*Pricing the OSD input registers*). Of the two green trees the ladder is
the candidate for the release fit: both rebuild from their patches, and
neither the slack, `emu` setup nor the 16 LABs the enable tree saves
separates them (AREA.md, *The ladder is the tree to ship*).

The spread also sets what a measurement may claim. A change is resolved only
when it is larger than 0.564 ns: -0.068 (the duplicated enable) and -0.228
(the halved 3D fetch burst) are recorded as inside the noise whatever their
sign. Where a change does need a verdict at that size, it needs more seeds,
not a louder argument.

### Warnings

The mapper's log is triaged rather than filtered. A build reports **0 errors,
0 critical warnings and 53 warnings**, every one of which carries a numeric id
and is accounted for below, so a new code in the log is a signal instead of
noise.

Seven were real and are fixed:

- **127005, critical, twice** — the SPU's ADPCM tables have 89 and 9 entries,
  but the synthesiser builds 128-deep and 16-deep memories for them, so it
  paired each array with an initialisation file whose depth disagreed. The
  tables are now declared and zero-padded to the depth that is actually built;
  the padding is unreachable and the SPU bench reads the same values.
- **10762** — the per-game overclock lookup was a 32-bit `case`, too wide for
  the tool to check for completeness. It is a single compare now.
- **10027 on the ARM7** — `rread` indexed the 16-entry register bank with the
  instruction's five-bit field. `r == 15` is taken above it, so the index is
  0..14, and it is masked to four bits as the ARM9 core already did.
- **RST port on the PLL**, twice, no code — the framework's audio PLL and the
  core's own each had their reset tied to a constant. The message is literal:
  a PLL that loses lock then has no way to be re-locked, so the port exists to
  be driven. Each now takes the top of a 16-deep shift register clocked by its
  own reference clock, which starts the counters from a known state and
  releases long before either output is used. Measured on a throwaway copy of
  the PLL alone: constant 1 warning, pulse 0. On the full design it costs
  +139 ALMs, +127 ALUTs and +8 registers.
- **10036, all nineteen** — every module ends with the usual sink
  (`wire _unused = &{...};`) so that signals kept for debugging stay named, and
  the analyser counts a sink that is written and never read as a fault. Reading
  it from a branch that cannot be taken removes the warning and synthesises to
  nothing: measured on a throwaway module, 1 warning without the read, 0 with
  it. Nine sinks are fixed that way. The other ten are nets whose readers sit
  inside functions -- the SPSR banks in both cores and the text renderer's
  display-mode net -- and Verific's function-body analysis does not follow
  those, so the nets look dead when they are the most live state in the CPU.
  Before touching them I checked every reader: `spsr_*` is what an exception
  return restores, so deleting them would have broken the cores. Instead each
  core now has a sink over its SPSR banks, read the same way, which states the
  read that already exists and synthesises to nothing. Measured on a throwaway
  module with the same shape: 5 such warnings without it, 0 with.
- **10030, six** — the SPU's ADPCM tables are inferred as memories, and with no
  write port Quartus reports each port of each table as undriven. Entry 0 is
  now rewritten with the value it already holds, which defines the ports
  without changing a table entry. Measured on a throwaway ROM: 3 warnings with
  no write port, 1 with a never-taken write (that form also earns a 10037 for
  the constant condition), 0 with this one. Block memory is unchanged
  (1,873,331 bits), so the tables are still in M10K, and the warning fixes
  together come out 76 ALMs and 103 ALUTs smaller than before them.
- **15610 twice, and 21074** — `SD_SPI_MISO` and `ADC_SDO` were top-level
  inputs that nothing in the core read. `SD_SPI_MISO` is still gone, because
  there is no secondary SD card. `ADC_SDO` is back: `mic_adc` samples the
  LTC2308 for the OSD's Host-device microphone, so `sys_top` feeds the
  converter's data line into `ADC_BUS[2]` again and the pin keeps its
  `PIN_AD4` assignment.

What is left is the tool describing its own implementation, plus the framework:

| Code | Count | What it is |
|---|---|---|
| `276020` | 10 | inferred memories whose read-during-write behaviour Quartus already matched with pass-through logic |
| `276027` | 6 | inferred dual-clock memories, where read-during-write is undefined but never exercised |
| `10034` | 7 | output ports of Intel's generated `altera_pll`/`altera_cyclonev_pll` that the IP itself leaves undriven |
| `12030` | 1 | a port width in that same generated PLL file, where the IP drives one bit of a two-bit formal |
| `14320` | 9 | nodes Quartus folded away inside the PLL wrappers and in palette RAM it did not need |
| `14284` / `14285` | 6 | the same folding reported per node, plus a RAM node it removed |
| `10027` | 3 | a variable index into a 16-entry array in each core's register file and in the SPU step table: Quartus 17 prints this for a correctly sized variable index too and not for a constant one, so it cannot be removed without making the read constant |
| `13xxx` / `13410` / `12241` | 11 | the framework's `sys_top` and the board: the secondary-SD open-drain buffers this core tri-states and never reaches a pin, the SDRAM chip select and clock enable that `sdram_ctrl` holds at 0 and 1 (selected, enabled) and Quartus therefore calls stuck, and the summary of those connectivity notes |

The read-during-write notes were audited memory by memory rather than accepted.
`rxq_mem` and `vfifo` cannot collide: both gate their push on `!full`, so the
write pointer cannot equal the read pointer being read. `comp` is rebuilt by
its state machine before the transform that consumes it. `q_mem` feeds the
transmit shift register through a combinational read, and `mem` in the backup
chip is written only during a WRITE command and read only during a READ
command; in both the edge a write lands on is after the byte has been used, so
the old value is the correct value. The rest (`ascal`, `mt32pi`, `shadowmask`)
are framework files. None of them needs a bypass, and adding one would spend
timing for no functional gain.

None of them changes what the design does, and none is suppressed: the count is
reported as it is so the next real warning is visible.

### Reduced builds

Five subsystems can be compiled out for area experiments, without touching the
default build:

```bash
quartus_map NDS --verilog_macro="NDS_NO_3D=1"      # no 3D pipeline
quartus_map NDS --verilog_macro="NDS_NO_CHEAT=1"   # no cheat engine
quartus_map NDS --verilog_macro="NDS_NO_SPU=1"     # no SPU (silent audio)
quartus_map NDS --verilog_macro="NDS_ONE_SCREEN=1" # no engine B
quartus_map NDS --verilog_macro="NDS_NO_SWI_HLE=1" # no BIOS SWI bank
```

One macro per option. Several inside a single `--verilog_macro` value, or in
one `set_global_assignment -name VERILOG_MACRO` line, apply only the first and
drop the rest without a word, so the rung silently measures the unchanged
design.

Pass them through the command line: on a project Quartus has open, a
`VERILOG_MACRO` written into the `.qsf` can be rewritten out from under you.
Measured on the A6 with the area settings, the rungs map to 54,170 ALMs
(`NDS_NO_3D` alone), 48,545 (3D, cheats and sound out), 42,061 (also one
screen) and 40,905 (also the BIOS bank) — 129%, 116%, 100.4% and 97.6% of the
device. The last two switches change what the core *is*: one screen at a time,
and no BIOS calls at all. Even that deepest rung does not fit — fitted for real
it needs **4,245 LABs against 4,191, 54 over** (`170012`) — so the switches
price the cuts, they do not deliver a build. `AREA.md` has the ladder and the
fit.

Two framework switches can be stacked on the same deep rung, and they are the
framework's own: `MISTER_DISABLE_YC` (no YC/S-Video output) and
`MISTER_DISABLE_ALSA` (no ALSA audio), both already in `sys/sys_top.v`, so no
RTL changes. They map to 40,780 and 40,500 ALMs (97.3% and 96.6% of the
device), and the second one was fitted for real: **4,216 LABs against 4,191,
25 over** (`170012`), 29 LABs closer than the core alone and still not a
build. So the framework gives back 29 of the 54 LABs the core was short; the
rest would have to come out of an OSD, the scanline filter or the shadowmask,
not out of a switch. `AREA.md` has both measurements.

Three framework switches do the same for the video path, and each bypasses
its module with the module's own latency so the picture does not shift:
`MISTER_DISABLE_SHADOWMASK` (5 clocks), `MISTER_DISABLE_SCANLINES` (3) and
`MISTER_DISABLE_OSD_VGA` (4; the analog menu overlay only, the HDMI overlay
stays). Stacked on the deepest rung they map to 39,685 ALMs and 56,717
ALUTs -- 94.7% of the device, 815 ALMs below t6 -- and the map report shows
the saving coming from exactly those three modules. `AREA.md` has the table
and the netlist check.

The fit needs the fitter's help: at default settings it places (4,173 of 4,191
LABs) but stops on congestion, and with aggressive routability plus a different
seed it routes at 4,177 LABs and assembles a bitstream -- which then misses
setup by 19.4 ns on the 67 MHz emu clock and by less elsewhere. Decoupling
that clock from the framework's (the framework SDC always meant to; its glob
missed `emu|u_pll`) cuts setup to 8.3 ns in that domain, makes hold clean
everywhere and shortens the fit to 45 minutes. It fits; it does not close
timing yet. `AREA.md` has the numbers.

A DSP-based micro-fix for the worst ARM9 path was measured and reverted: it
moved the multiply into DSP blocks but cost 23 of the 31 free LABs, raised
interconnect and left the worst slack slightly worse. The remaining gap is
occupancy, not one path. The fitter settings that make the build possible are
committed in `NDS.qsf`, and a build from a clean copy of the repository
reproduces the same LAB count, slacks and bitstream.

Windows: run `fpga\build.bat` (or `build.bat "<quartus>\bin64"` for a
non-default install location). It defaults to
`C:\intelFPGA_lite\17.0\quartus\bin64`, runs the same flow, and prints
where `NDS.rbf` landed and how to copy it to the SD card.

When cutting a bitstream for release, run `python fpga/tools/bump_build_id.py`
first. It moves the pinned build stamp -- today's date unless you pass YYMMDD
-- so the bitstream you publish and its rebuilds carry the same date and the
same fit. After the build, `python fpga/tools/bump_build_id.py --record` writes
`output_files/NDS.rbf.stamp` beside the bitstream with the stamp, its size and
SHA-256; it refuses when the bitstream predates `build_id.v` or when
that file disagrees with the pin. The record also carries `tree:` --
the same design fingerprint the fit ledger uses -- so `--verify` refuses
a bitstream whose design has changed since it was recorded. `--verify`
re-reads that record against the bitstream and the current pin, so a
record left behind by an earlier build cannot vouch for the file you are
about to copy.

Release checklist:

1. `python fpga/tools/bump_build_id.py` -- set the stamp for this
   release.
2. `build.bat` -- compile; it prints that stamp before and after
   the fit.
3. Press `Y` at its record prompt (or run `--record` later) to
   write `output_files/NDS.rbf.stamp`; the build then checks the
   record against the bitstream and the pin.
4. `python fpga/tools/bump_build_id.py --verify --max-age 30` --
   confirm the record matches the bitstream and the pin, and that
   it was written within the last 30 days, before copying the rbf.
5. `build.bat` checks before it compiles: the stamp cases, which
   cover the stamp tool and the build.bat branches, then the
   document check over this tree; all must pass.

The tool keeps its own cases: `python fpga/tools/test_bump_build_id.py` checks
the bump, record and verify paths and the `build.bat` branches - its install
check, its prompt, its compile failure and its missing rbf - against throwaway
copies of this layout, needs no Quartus, and exits nonzero if any case fails.
`build.bat` runs the stamp cases, and the document check described below on
every build: `--no-test` skips only the stamp cases, so no build slips past the
documents. `build.bat --record --verify` writes and checks the record without
prompting, so a release can run unattended. A build that has a record closes
with its stamp, its SHA-256 and how long ago it was recorded, below the deploy
steps. `--verify` also warns when the record predates the pin file. `--strict`
makes that a failure instead, which is what an unattended release wants.
`--max-age DAYS` fails the check when the record is older than that many days,
and `build.bat --max-age DAYS` forwards it. A bitstream given after the options
is understood too, as in `--verify --max-age 30 output_files/NDS.rbf`.

`python fpga/tools/check_docs.py` checks the documents themselves: a
table row that continues onto a line without a leading pipe is
reported, so is any prose line past 79 columns (table rows and quoted
output are exempt), and so is a heading whose title runs onto the next
line -- Markdown ends a heading at the newline, so the rest turns into
body text. A wrapped title is caught by an unclosed bracket, a trailing
comma, or a next line that opens with a lowercase joining word; a long
heading whose next line is a lowercase fragment is caught too. It
prints each offending `file:line` and exits nonzero. Its suite,
`python fpga/tools/test_check_docs.py`, holds the cases and also runs
this checker over the tree, listing the documents it walked and
failing when an independent walk counts a different number.

`python fpga/tools/check_benches.py` reads the snippet's own steps and
fails when a bench in `tb/` is compiled by none of them -- a file in the
table but not in the snippet is a test nothing runs, which is how
`tb_mic_adc` went unrun with `[SIM-VERIFIED]` beside it -- and when a
step runs a binary other than the one its `iverilog -o` just built,
which silently re-runs an older build. The reverse question is asked of
`rtl/`: a source no bench compiles and no build lists is named, because
a file a rewrite replaced would otherwise sit there with nothing running
its tests. The PLL files Quartus generates are named as IP rather than
left to look like a gap. Its cases live in `test_check_benches.py`: an
unrun bench, a drifted binary name, a compile that is never run, and a
source in no build. A checker that names an `rtl/` or `tb/` source no build
holds is printed as a note, because the readmemh scope only knows what the
guard declares: a prepared variant is a build too, and an undeclared
one would read as a bench nothing runs. `sys/` is left alone, since the
framework compiles it from a list this repository does not have.

`python fpga/tools/check_readmemh.py` reads every literal `$readmemh`
path in the files a bench compiles or a build lists -- the Simulation
snippet, `files.qip`, `NDS.qsf`, and the few sources the guard itself
declares that a checker builds from a prepared copy -- and fails when
one is absolute, climbs out of `fpga/`, or names a file that is not
there. A source in none of those cannot break a run, so the files it
left out are counted and named rather than judged by this guard. The
path is read
relative to the folder a simulation starts in, which is why the suite
cannot move its working directory: `rtl/cart/save_blank.hex` is how the
save benches find their blank part. A file the build writes is named
with its reason instead -- `cfgstr.hex` is read only when `CONF_STR` is
empty, and this tree always passes one. A `.vhd` file is not read as
a `.v` one: the suffix ends where the name does, or `sys/ascal.vhd`
would look like a source `sys/ascal.v` that no build holds. Its cases live in
`test_check_readmemh.py`, including a pass over the real tree.

`python fpga/tools/check_style.py` holds the tools to the width the
documents keep: no line past 79 columns, counted in characters. Files
that predate the rule carry the count they have today, and the number
may only go down -- a file below its number is reported, so a stale
one cannot hide a new long line -- and a limit for a file that has
gone is reported too. `--list` prints each listed file with the
count it has and the number it may have, which is the shape of the
work left. Its cases live in `test_check_style.py`.

`python fpga/tools/check_generated.py` produces each generated file again
in a temporary folder and compares it with what was committed -- the
firmware settings module, the two ARM program fragments and the save
chip's blank init file, byte for byte. Two further generators print a
block that a bench carries instead, so their output is produced again and
required to still be that block; the SPU generator's vectors are
reformatted by their bench, so those are compared one RAM word at a time,
and a word the bench still loads after the generator dropped it is
reported too, since a vector left behind is measured and documented by
nobody. A hand edit, or a script changed without re-running it, shows up
as drift instead of as a bench that quietly measures the old thing. The
comparison is against the committed blob, because a checkout on Windows
carries CRLF where the generators write LF; the ARM scripts need keystone
and capstone, and without them that comparison is reported as a skip
rather than a failure.

`python fpga/tools/preflight.py` is the gate in front of a push. It runs
the checkers, each one's cases and then benches, in one of three sizes:
the whole suite -- 26 to 41 minutes on this machine, from the full passes
of the last 90 days, and no Quartus anywhere in it -- or `--fast`, the SPU
bench alone, or `--medium`, the SPU bench and the three ARM9 benches.
Every size runs at least one bench, because a gate made only of file
readers never compiles an RTL file; the long simulations stay on the full
side of the flags.
`--medium` is worth running by hand when `rtl/cpu` has changed: the ARM9
core is what moves most often, and its three benches are about five
minutes. A pass names what it covered, so a green `--fast` cannot read
as the whole suite.
`--fix-quotes` turns a stale quoted
count into an edit: the step that just printed its own correct line
writes it back, so the correction comes from the run rather than from
a reader comparing two files. `--refresh` is that write-back whole:
the gate runs as usual, the record is dated with the rows it measured,
the caps those numbers ask for are written, and the quotes are
corrected, so a slow host or a new case is one command. On the full
gate this dates every row, which is the complete refresh; on `--fast`
it dates the bench that ran and leaves the rest as they were. The
summary says how many quoted verdicts were compared and, when a mode leaves
benches out, how many belong to steps it did not run, and `--verbose` groups
them -- fifty-two sims as one `vvp /tmp/tb_*` line -- which is how a reader
decides whether the full gate is worth its half hour or more. Every line is
flushed as its step ends; each step's own `time:` line follows its verdict,
and the pass closes with `time: 41 min 22 s` and the slowest step's name, so
a hooked run that is working does not read as one that hung and a step that
grew is named rather than folded into the total, and the step whose own
time moved most since the last pass of that mode is named with its change,
so a slow pass says what changed and not only what was slow; a change
under five seconds is left out as noise, a step under a second in both
passes is not compared, and a mode with no earlier pass says so. Each
full pass, passing or not, adds its own time to a scratch log beside the
bench samples, dated with the day the gate began, tagged with the mode
that ran, the step that took most of it and, after a `|`, the step that
moved most, if any. The log keeps the newest twenty of
each mode -- a fast row cannot push out the full passes the range is made
of -- and drops rows older than a quarter, counting everything it drops.
The close prints how many full passes it holds, how many failed, the span
they cover and the step that took most of the newest five, so the range
above is checked against a measurement rather than kept by hand -- on
every run, not only a full one: a pass outside the range fails the gate
that reads it.
A log with no full pass fails for a reason of its own: nothing here has
tried this machine, so the range is unproven rather than stale, and one
full run is what proves it. The quarter is in the prose as well: the gate
reads the window out of this paragraph and fails when `PASS_DAYS` and the
document disagree. The sample file's window is read back the same way, in
both the sentences that state it and only there -- a phrase in another
paragraph is not the rule -- a sample "more than a week old" is dropped,
and one "older than a week" cannot confirm a move: the two sentences are
found after the line that names the sample file, and the gate fails when
either is missing or is not `SAMPLE_DAYS` days. A line that does not read
as a pass is reported and kept as a comment, and the log's own comment
header is written back on every rewrite, so the note saying which rows
came from older logs is not lost; a seeded row whose day the note does not
name fails the gate, because a reader would take it for a pass this
machine ran; a row after the newest seeded day is the gate's own and is
not asked for a day. `--repair-log` is that rewrite by itself -- every row
in one shape, a line that does not read kept as a comment -- and runs no
step; each repair keeps the file as it was beside it -- `.bak`, then
`.bak.2` -- and never replaces an older copy; a file named after the log
counts as a copy, a hand-made suffix too, so none sits outside the count.
`--prune-backups` copies the log first, so a prune can be undone, then
removes the oldest copies and keeps the newest three, that copy included,
naming each copy it removes; the close says so when more than three sit
beside the log. The `.bak` number is the order, not the file's time, and a
copy with another suffix sorts after the numbered ones. The prune writes
the day and the name of its copy in the log's header, and keeps the newest
three such notes, so the days outlast a few prunes. The close says when
the last prune ran and whether its copy is here, so the undo's state is
on the last lines of every pass; it names every other note whose copy is
gone too, and says `--forget-prune` drops a dead note. `--undo-prune`
reads the newest note, puts that copy back, names what it restored, says
how old that copy is and how many pass rows only it holds, names a prune
note the copy brings back that was dropped, and keeps the log it
replaced. `--forget-prune` drops a note whose copy is gone -- the
newest of those -- says the day and the name before it goes, then lists
the notes left and whether each copy is here; it leaves a note whose copy
is here, since an undo still works then. The close also
names each backup that holds pass rows the log does not, since a later
prune would remove them.
All three commands take a folder after the flag and read
`gate_times.txt` there, so a case runs them on a temp log; a repair
without a folder is the log beside the machine.
The guards include
the OSD bench's own two halves in one step (`check_osd_align.py --rows --quick
--pictures`): three frame heights and the enable's parity, then the picture
runs -- the bar across the overlay's edge, the band inside it, the fill pair,
the colour sweep, the taps ladder and the controls -- so a picture that moves
against the overlay fails the push even when nobody runs the whole bench. The
two halves are one entry because they are asked of the same two trees. The step
reads its expectations out of `sys/osd.v` and records that file's shipped
design besides -- 64 rows, the ladder at 320/640/960/1280 -- so a threshold
that moves fails it rather than quietly moving every expectation with it -- the
check runs before the first build, so such a change costs a second rather than
a simulation. Its cases read that record rather than restating it, without
starting a simulator, and the gate's own failure report has cases of its own. A
failing suite names every bench that failed, with the cause lines each printed
under its verdict, and the guard list is checked against `tools/`: every
checker is a guard or named as a suite-only step, every case file is a step and
every other tool is a module a step imports or a helper the digest leaves out,
so neither a new file nor a stale helper can sit outside the gate. A bench step
ends with its count, so the gate prints that step's own `tree:` and `samples:`
lines above its verdict: the digest it measured and the rows it dropped are in
neither the verdict nor anywhere else.

`python fpga/tools/selftest.py` runs those case files as one pass -- a
line per file with its own verdict and count, then the run's verdict --
over the same list the gate holds and without the benches, so a change
to one tool can be checked without waiting for a push.
Installed as the repository's pre-push hook, with
`exec python fpga/tools/preflight.py --fast`, it fails the push rather
than letting a stale figure or an unwired bench through.
`python fpga/tools/check_hook.py` reads that hook, because the install line
is documentation and a clone that never ran it pushes with no gate at all:
it names what the hook runs, fails when the hook is missing or does not run
`preflight.py --fast`, and says there is nothing to check away from a git
checkout.

`python fpga/tools/readme_quotes.py` prints the verdicts the Simulation
snippet quotes under its commands -- which is where every case count in
this tree is written down. `preflight.py` reads the same block and
compares each step's last line with its quote, and `run_benches.py` does
the same with every bench's log, so a count that moved fails the run that
produced it instead of waiting for a reader to notice. Nine stale counts
and two misnamed bench lines fell out of that the first time it ran. A
command that quotes two verdicts is refused rather than resolved: only
the last would be compared with a run, and the reader could not tell
which line the step prints, so the gate names both and fails.

`python fpga/tools/doc_report_check.py --dir <build>` is the same idea for
figures that need Quartus: it reads one finished build's reports and
compares them with the shipped row of AREA.md's bank-write tables,
which is why it is not in the gate -- a gate cannot assume a build
directory. Point it at the fit and the row is checked end to end.

`--paths <dir>` fills a row's worst-path columns, and refuses when the
directory is not the tree the row was recorded from -- the one column
group the audit cannot check for itself.

`python fpga/tools/area_audit.py --builds <dir>` goes the other way: it
matches every table row in `AREA.md` against the fit directories it finds
and the ledger in `reports/fits.csv`, and separates the rows a build
contradicts from the rows no build covers any more. A row whose directory
was reused by a later fit reports as `no report` rather than passing, which
is the difference between a figure that was checked and one that was merely
not contradicted. A build directory named after a ledger label replaces
that row's figures, which can retire tables that quote them, so the
summary prints a `shadows` count and names each one.

`--record <build>` writes one ledger line per fit -- counts, slacks,
bitstream size and the seed, timing-driven synthesis, placement effort,
`PHYSICAL_SYNTHESIS_REGISTER_RETIMING`,
`PHYSICAL_SYNTHESIS_COMBO_LOGIC` (`p`) and
`PHYSICAL_SYNTHESIS_REGISTER_DUPLICATION` (`d`) state that produced them --
and `build.bat` calls it after a successful flow. A fit that stops on the
device's LAB limit still records its fitter counts with `status` `failed`
and blank slack columns, so a failed seed sweep can stay in the ledger
when its report directory is gone. That is what keeps a figure checkable
after the `output_files` folder is reused:
`python fpga/tools/area_audit.py --record %TEMP%\nds-my-build` is the same
thing by hand. `test_area_audit.py` runs its cases in the preflight gate.

`--paths <build>` fills six more columns from the fit's own timing report
-- `path_from`, `path_to`, `path_skew`, `path_data`, `path_count` and
`path_depth`: the first setup path on `pll_hdmi`, how many distinct
destination nodes the domain misses by, and how many paths the report
asked for -- reading `output_files/NDS.paths.rpt` when it is there and
writing it with `quartus_sta` when it is not. `--depth N` asks for N
paths and defaults to 100; a one-path report answers 0 or 1, so a count
taken below the failing-path count is a floor, and the row records the
depth beside it. At a depth that covers every failing path the count
reconciles with the summary's own TNS.
Quartus's own `NDS.sta.rpt` carries the per-clock slack table and not the
paths, so a row can only say what it was up against from a report that
asked, and the ledger keeps that after the fit directory is gone.

Each line also carries a `tree` fingerprint of the design inputs the fit was
built from -- `rtl`, `sys`, `NDS.sdc`, `NDS.sv`, `files.qip` and the pin
assignments in `NDS.qsf`, with the seed, the timing-driven switch and the
effort left to their own columns, so two seeds fitted from one design share
an id. The release stamp in `sys/build_id.txt` is left out as well: it is a
label, not logic, and a bumped date must not retire a row -- the record
written beside the bitstream names the stamp itself. `--check-shipped` will
not accept a row recorded from another tree: the settings identify the
build, the fingerprint says what it was a build of. `--bind-tree <dir>`
fills the column for rows written before it existed by reading the build
directory each row names, and only when that directory still reproduces the
row's own figures -- a row whose build is gone stays unbound, and the check
keeps refusing it.

`--record` also refuses a fit whose figures a line already holds under
another label: one run captured twice would read as two independent fits
agreeing on every column, which is the strongest evidence the audit shows,
from one bitstream. A re-run of one configuration reproduces those figures
because the flow is deterministic, so it is refused for the same reason.
`--allow-duplicate` records it anyway.

Both sides of that gate were run for real on 2026-11-10, from a
tree staged with `git archive HEAD:fpga`. The clean tree built with
`build.bat --record`: the gate printed `docs ok: 2 file(s)`, the flow
took 01:07:57 and exited 0, and the recorded bitstream carried the
same sha256 as the release run above.

A copy with one deliberate 108-column line appended to `README.md`
stopped the build: `build.bat --no-test`, given a real Quartus bin64
path, exited 1 with the checker's `README.md:1722` finding and the
documents error, never printed `Compiling NDS`, left `output_files`
empty and started no Quartus process.

The check does run on this machine: python is on `PATH`, and the real
build above read the documents with it. The `python was not found - the
documents were not checked` message only guards a build run without an
interpreter; treat such a build as unchecked, not as verified.

First full compile (analysis + fit + ASM + timing) is a Quartus job of
about an hour: 01:02:48 of flow time in the 2026-11-09 rebuild AREA.md
records, 01:14:57 in the release run through `build.bat`, on 5:39:59
and 3:52:27 of CPU (`NUM_PARALLEL_PROCESSORS ALL` is set). A
build with the ten macros above and `PLACEMENT_EFFORT_MULTIPLIER 8.0` at
seed 4, the seed `NDS.qsf` holds, fits: the current tree `de555cc49353`
reports **4,121 of 4,191 LABs**, 37,419 ALMs, `emu` setup +0.089,
hold +0.232 (worst hold +0.199) and a 4,077,456-byte `NDS.rbf`, with no
fitter or assembler error; `pll_hdmi` closes at +0.123 ns. The seed 2
confirmation uses 4,149 LABs, 37,382 ALMs, `emu` setup +0.491, hold
+0.250 (worst hold +0.230), a 4,079,380-byte `NDS.rbf` and closes
`pll_hdmi` at +0.437 ns. The
2026-11-09 release run of the
same settings recorded 4,138 LABs, a 3,783,032-byte `NDS.rbf`, 18 fitter
warnings,
setup -8.325 and `pll_hdmi` closing at +0.022; a clean rebuild of that
commit fitted at 4,157 and left `pll_hdmi` 0.515 ns short.

The build stamp used to come from the clock, so every day's build was a
different netlist; `sys/build_id.txt` pins it, and a rebuild of the same
tree then reproduces its own LAB count and slacks. AREA.md records both
runs.

At the 4.0 effort the tree used before the ARM9 decode fixes it places but
abandons routing (`16618`,
`188026`, `11802`, in two runs); those fixes cost 490 ALUTs inside
`arm9_core` and 599 in the design, both measured in `AREA.md`. Without
those macros the same tree needs
5,759 LABs and stops at the fitter with `170012`; that is the default
flow, not a regression. Success criteria are:

- `output_files/NDS.rbf` exists (GENERATE_RBF_FILE is on),
- TimeQuest reports no failing paths on the 67.027964 MHz `clk_sys` domain
  (`derive_pll_clocks` covers the core PLL as well as the framework's
  HDMI/audio PLLs; `NDS.sdc` + `sys/sys_top.sdc` are both registered) or on
  the 50 MHz `FPGA_CLK2_50` that the DDR3 side and the bridge's DDR half
  still run on,
- Warnings to watch for: any **error** mentioning a missing file (a
  `files.qip` entry) or a port name on `hps_io` — the port list was
  verified against the framework source, so that would mean `sys/`
  drifted from Template_MiSTer.

The project directory itself has one requirement: **not inside a synced
folder**. Analysis & Synthesis writes `incremental_db/` as its last step, and
under OneDrive (this checkout lives there) that write fails with
`Error (138001): Cannot write to directory .../incremental_db ...` even though
synthesis itself has already passed -- the same sources copied to a plain
local directory finish with 0 errors. Pause the sync client, or build from a
copy outside the synced tree.

### Branch switching in this checkout

`git checkout` of a branch that changes files under `fpga/` fails here:

```
warning: unable to unlink 'fpga': Directory not empty
fatal: cannot create directory at 'fpga': Directory not empty
```

The working tree is not what is wrong. A directory OneDrive keeps as a
cloud placeholder carries `FILE_ATTRIBUTE_REPARSE_POINT`; git's
`create_directories` (`entry.c`) asks `has_dirs_only_path` about each
component first, and that test needs a real directory. The placeholder
fails it, so git tries to `mkdir` the directory it is already standing in,
gets `EEXIST`, tries to `unlink` it -- that is the warning -- and dies on
the rmdir's `ENOTEMPTY`. `git status`, `git add` and every read work;
only the create-directory path fails.

Measured 2026-11-20: `fpga`, `fpga/rtl` and `fpga/rtl/cpu` were tagged
(`0x410`), while `docs`, `src` and `public` were plain (`0x10`) -- the
failure follows the directories OneDrive has not materialised.

Pinning the tree hydrates it and clears the tags, and is the fix when it
sticks:

```
attrib +P /s /d fpga
```

757 of the 760 entries cleared within minutes and those writes worked
again. The last three -- `fpga`, `fpga/rtl` and `fpga/rtl/cpu` -- did not,
and a OneDrive restart, a pause/resume and `fsutil reparsepoint delete`
all leave them tagged: the cloud filter refuses the delete with `Error
395: Access to the cloud file is denied`, so there is no shell-level
repair. `OneDrive.exe /reset` from the Run dialog is the one that rebuilds
the placeholder database, at the cost of re-scanning the whole account.

While a tag is stuck, do branch work in a worktree outside the synced
tree: it is a plain directory and switches normally, and it is the same
copy the fitter already needs.

```
git worktree add --detach %TEMP%
ds-branch main
cd %TEMP%
ds-branch
git checkout regs-write
```

The synced checkout keeps `main`, since git will not check one branch out
twice, so commits land there or in the worktree after a merge.

One Quartus 17 front-end defect is worked around rather than fixed, because
it is in the tool: on the ARM9's register arrays (`regs`, the r13/r14/r8
banks, `cp15_r` — 1.5 kbit of registers) Verific tries to infer RAM blocks
and then aborts elaboration with

```
Internal Error: Sub-system: VRFX ... veriname_elab.cpp, Line: 836
read to RAM wasn't mapped to a specific read port
```

Those arrays are read combinationally, from inside functions and at constant
indexes, so they are not memories at all. `NDS.qsf` therefore sets
`AUTO_RAM_RECOGNITION OFF -entity arm9_core` (the workaround Altera documents
in KB 347030). The `10027` index-width warning that accompanies it is
spurious for the same reason and does not affect the result.

A second warning in that family looks alarming but is also spurious: both
cores report

```
Warning (10036): ... object "spsr_fiq" assigned a value but never read
```

for all five SPSRs. They *are* read — `cur_spsr()` supplies the current
mode's SPSR to the exception-return form of a data op, to MRS and to the
LDM-with-S path — but the front end does not credit a read that happens
inside a zero-argument function, so the linter reports the write side only.
This was measured rather than assumed: the post-synthesis netlist
(`quartus_cdb NDS --vqm=out.vqm`) contains all 160 SPSR register bits
(five 32-bit banks) with fan-out into the CPSR restore mux, and synthesising
each core alone with that read rewritten as a plain combinational mux gives
the identical register count (ARM7 1693, ARM9 2470 either way) — whereas a
control that genuinely never reads its SPSRs loses them, 192 registers down
to 32. So the banks survive `REMOVE_REDUNDANT_LOGIC_CELLS ON` and exception
returns restore the right CPSR; the warnings can be ignored.

The objects that shared that warning and *were* genuinely dead have been
removed: `blk_count` on both cores and `blk_spsr` on the ARM9, which was
latched at every block-transfer decode and never read (the return re-reads
`cur_spsr()` at the point of use, which is the same value because a block
transfer does not change mode). Neither cost hardware — synthesis had
already dropped them — so the netlists are unchanged at ARM7 1693 and ARM9
2470 registers. What that buys is an auditable list: every remaining `10036`
on the cores is one of the five SPSR false positives described above, and
any *other* name appearing there is a real one.

### MIDI and MT-32-pi

The DS has no MIDI hardware, so the link is built on the one port it does
have spare: the ARM9 AUX SPI block at `0x04000150` (AUXSPICNT /
AUXSPIDATA), which GBATEK documents as an SPI or IR port for
extra hardware. A DS sequencer or homebrew writing bytes there now
reaches a real MIDI device.

`rtl/audio/midi_port.sv` is the UART: 8N1 at 31.25 kbaud, which is
exactly 1536 ticks of a 48 kHz strobe, so the bit clock is a divide of
the sample clock and needs no separate PLL. It has a 16-byte transmit
queue (AUXSPICNT bit 0 reads back busy, bit 13 selects direction) and a
receiver that samples each bit at its centre after a falling start edge,
with a two-flop synchroniser on the pin because the device clocks it
from its own domain. `0x0400015A` returns the oldest byte in an 8-byte
receive FIFO, so a MIDI device's back-to-back bytes (a note-on is three
of them) survive a CPU that is busy for a couple of byte times instead
of the last one overwriting the others.

`sys/mt32pi.sv` (the framework module, previously unused) is instantiated
at the user port: MIDI out on `USER_OUT[1]`, the I2S return on `USER_IN`,
and its I2C display bus on `USER_OUT[0]` / `USER_IN[3]`, including the
crossed-cable detect. **MIDI → MT-32-pi synth** picks which engine the
core asks for over that bus: MT-32 emulation (mode request A1, the
default) or SoundFont playback (A2). In SoundFont mode **SoundFont bank**
selects which of the .sf2 files on the Pi's SD card it loads — the index
is the third byte of the same request, so the choice is made from the
MiSTer side rather than by editing `mt32-pi.cfg`.

The Pi reads that request once, when it starts, so a plain status bit is
not enough to change it mid-session: `rtl/audio/mt32_select.sv` watches
the OSD values and, when either changes, holds `mt32pi` in reset for a
moment. The slave then answers the next read with A0 (reload) followed by
the new mode and bank, so the Pi reboots into what the OSD says. A bank
change while MT-32 emulation is selected is ignored on purpose — the
index is not used in that mode and a reload would only interrupt the
synth.

The module also returns the Pi's LCD framebuffer as a serial bitstream
(`mt32_lcd_en` / `mt32_lcd_pix`, 128×64 or 128×32). `rtl/video/lcd_overlay.sv`
captures it into an 8 Kbit framebuffer (one M10K) and draws it over the picture
when **MIDI → Pi LCD on screen** is on: the scaler enlarges the 256×384 frame,
so the Pi's own status text ("MT-32: ROM OK") is readable while the game runs
underneath. **Pi LCD size** picks 1x (128×64, exact device pixels, half the
picture width) or 2x (256×128, the full width) — at 2x two adjacent pixels and
two adjacent lines read the same framebuffer bit, so the read address is just
the coordinate shifted right by one and no separate scaler or line buffer is
needed for the overlay. **Pi LCD corner** puts the box in any of the four
corners of the composed frame: only the origin moves, and since 2x fills the
full width, the left and right choices coincide in that size while top and
bottom still apply. The box only appears once the Pi answers on I2C
(`mt32_available`), so a board without one never shows an empty black
rectangle. It costs two pixel-clock enables of latency and nothing else: with
the option off the picture passes through untouched.

Its audio comes back as 48 kHz I2S and is summed with the core's own
output by `rtl/audio/audio_mix.sv`, which runs in the 24.576 MHz audio
domain (`CLK_AUDIO / 512` is exactly 48 kHz), samples the SPU side on
that tick, applies the separate **MIDI volume** and saturates the sum
instead of wrapping it. The DS master volume deliberately does not touch
the external synthesiser.

The ARM7 runs now, so a game's writes to the AUX SPI port reach
`midi_port` and go out on the wire — that is the real source. Titles that
predate General MIDI, and any homebrew that just wants to make a sound,
can still use the second source, switched from the OSD: a 24-byte internal
stream (a C major arpeggio as note-on / note-off pairs) that plays as soon
as the toggle is on. Enable **MIDI → MT-32-pi** and **MIDI → Internal demo
stream** to hear the link without a game.

Deploy to the DE10-Nano:

```bash
cp output_files/NDS.rbf  /media/fat/_Console/NDS.rbf
```

The core name is **NDS** in the MiSTer menu, so games go in
`/media/fat/games/NDS` and saves in `/media/fat/saves/NDS`. Optional
real BIOS: set **Firmware → ARM7 BIOS → bios7.bin** and **ARM9 BIOS →
bios9.bin**, then use **Load ARM7 BIOS** (F3) and **Load ARM9 BIOS**
(F4) to load a 16 KB `bios7.bin` and a 4 KB or 16 KB `bios9.bin` (HLE
boots without them). Once both images are complete the core resets into
the BIOS vectors and bypasses the SWI HLE bank; the 256 KB firmware image
(F5) lives in spare DDR3 and the SPI flash serves it across
`00000h..3FFFFh`, with writes remaining volatile. The BIOS ROM block costs
32 M10K blocks (262,144 block memory bits). The current tree
`de555cc49353` uses 4,121 of 4,191 LABs at seed 4 and 4,149 at seed 2:
37,419 ALMs, 37,356 registers and a 4,077,456-byte `NDS.rbf` at seed
4, and 37,382 ALMs, 37,384 registers and 4,079,380 bytes at seed 2.
Both seeds close every clock: `pll_hdmi` +0.123 ns at seed 4 and +0.437
ns at seed 2, `emu` +0.089 and +0.491; `AREA.md` records the tree and
the margins.
Real-BIOS boot is not hardware-validated yet.
With a USB-Blaster attached, `jtag.cdf` (generated at compile time) can
push the SOF straight to the board without
an SD round-trip.

### First hardware bring-up — what "working" looks like today

The tree compiles and fits at both seeds, but nothing in it has run on a
board yet. In simulation an HLE boot supplies the state a BIOS leaves
behind (the vector tables, the RAM setup and the firmware handshake), so
a ROM can start without BIOS images; with both BIOS images and firmware
loaded, the CPUs start from the real reset vectors and bypass the HLE
bank. Whether either path starts a game on the board is what these checks
have to show. What a loaded game draws also depends on how much of its
2D and 3D paths is built; see **Status** above for what is in and what is
missing. On first boot you should see:

| Check | Expected |
|---|---|
| HDMI output | stable dual-screen frame at the selected refresh (59.82 native default), no flicker/desync |
| Screens | both screens placed by layout/rotation/swap; a loaded game draws with the 2D and 3D paths that are built |
| OSD menu | every row listed under **OSD menu** below opens and changes video/audio live |
| Lid close | hold L2+R2 with **Touch & Pad → Lid close → L2+R2**: both screens go black while it is held and the picture returns on release (with a real BIOS the firmware sees the hinge shut on `EXTKEYIN` bit 7 and can sleep) |
| Language | set **Firmware → Language** and reload the game: a title that reads the firmware settings comes up in that language — the row rewrites the settings block the SPI flash serves |
| Touchpad stylus | with **Touch & Pad → Touchpad stylus → Absolute** and a finger on a DualShock 4 / DualSense touchpad after switching Light Gun mode on, the pen sits where the finger is on the bottom screen and follows a drag; **Stylus tap** (L2) presses it |
| RTC source | with **Firmware → RTC source → Host**, a game that shows the date (or the firmware's own clock) matches the MiSTer to the minute, and it keeps counting after the core starts; with **Internal** it comes up on the core's fixed start date |
| `.nds` load (F1) | a game in `/media/fat/games/NDS` lists whatever the case of its extension; progress bar completes for any ROM size; cart LED activity; no freezes (ioctl_wait backpressure holds under DDR3 contention) |
| Save save data | with a game loaded and the save type set, choose **Save save data**: Main creates or updates `/media/fat/saves/NDS/<rom>.sav`, and loading the game again restores the save |
| Boot menu | load two or three games in a row, press Select: each row shows the title, the four-letter game code and the size each ROM header declares, the footer reads `64M SLOT`; `A` reboots into that game; the list is still there after the reboot |
| `.cht` load (F2) | accepted without wedging; codes parsed (they take effect at M1 bus level — RAM patches are simulated, not yet exercised by a running game) |
| Input | D-pad/buttons/keys move KEYINPUT (visible via Diagnostics bus LEDs) |
| Audio | a game's music and effects play; the OSD volume, mix and audio filter act on the SPU's output |
| MIDI / MT-32-pi | with an MT-32-pi on the user port: **MIDI → MT-32-pi** + **Internal demo stream** on plays the test phrase through the Pi; **Pi LCD on screen** overlays the Pi's own panel at 1x or 2x in any corner (it shows the mode the Pi actually loaded); **MT-32-pi synth** switches it between MT-32 and SoundFont, and **SoundFont bank** chooses which .sf2 it loads — the Pi reloads on either change |


If HDMI is dead: check the compile warnings first, then confirm the
`pll_hdmi` megafunction was generated for your Quartus patch level.

### Simulation

`python tools/run_benches.py` runs everything below in one pass: it takes the
commands from this section, runs each bench's compile and simulation as its own
step, and prints one line per bench with the verdict, the wall time and the
peak memory. Every step is split into its own log under `%TEMP%/benchlogs`, so
a `$display` loop cannot fill memory, and each one is killed if available RAM
falls below `--min-free` (default 600 MB) or it runs past `--max-seconds`.
A simulation's `.vcd` dump is moved into `%TEMP%/benchlogs/vcd` when its step
ends, so the dumps the ARM9 benches write do not pile up in the tree.
A step passes only when its last verdict is a PASS and none failed, so a failed
banner that carries a count cannot hide behind an earlier PASS. `--measure`
prints `time <step> <seconds>` for each step, and `--write-times` writes those
numbers into `tools/bench_times.txt` keyed by the command that runs each step,
so adding or moving a step in this snippet cannot hand its number to another.
Each row carries the day it was measured. A cap is twice the time the step took
on this host, not a round number, and `test_run_benches.py` holds every cap to
the record, so a bench that outgrew its cap fails a case rather than a run;
`--write-caps` writes the `# cap N` the record asks for back into this snippet,
so a refresh and the caps it implies are one command. `--check-caps` asks the
same question and writes nothing, failing when a cap and the record disagree.
`--only <name> --write-times` refreshes just the rows it ran, each with today's
date, and keeps every other row as it was, and the run names the steps its
substrings matched before it starts, since `--only tb_sc` also runs `tb_sclk`.
A step killed by its own cap prints `SLOW` rather than `FAIL`: it did not
finish, but nothing in it failed, and the line says how long it was allowed. A
normal run prints `drift` under any step more than a quarter and 5 s off its
record, and only once the run before it measured that step off too: one slow
run is contention, and this host measured `tb_spu` at 13.4 s and 19.2 s ten
minutes apart. The line names the day that row was measured and how old it is,
so a stale record says so instead of waiting for someone to measure again.
The second sample is a scratch file beside the bench logs in `%TEMP%`, dated
and stamped with a digest of the tree it was measured on -- the snippet, the
sources and the scripts a step can run, not the commit pointer, so the gate
that runs before its own commit still describes the code it ran. A case file, a
helper called by hand and the record are not in it: none of them can move a
step time, and dating a row would move a digest that dates the row. Each
helper and each module in that list carries the reason it cannot move a
time, and one added without a reason fails its case, so the list cannot
grow by guess. A sample
more than a week old is dropped rather than counted, and one from another tree
is never the run before this one, since the bench may have changed with it. A
row stamped with a commit rather than a digest is dropped as well, which is how
one partial run leaves the file in one format: a commit never equals a tree, so
keeping it would report `another tree` forever. A row stamped `-` is kept
instead: it means the run could not say which tree it measured, so it neither
matches nor contradicts the next one, and `--restamp` gives it this tree's
digest. A run that drops rows prints
how many, why and which -- twelve named, the rest counted -- so the file never
shrinks without a word. Losing the file only means the next run is the first
again. `--restamp` gives the samples it keeps this tree's digest and writes
no bench: a change under `tools/` moves the digest without moving a time, and
a reader who knows the bench did not change can say so instead of waiting for
the next run to be that step's first sample again. A step off its record for
the first time is not silent: another closing line counts it with the reason
it could not be confirmed -- `no earlier
sample`, `its sample is older than a week`, `its sample is from another tree`
-- so a run that saw something says what it is waiting for. The closing summary
names the tree it measured (`tree: <digest>`), so a report can say which code
the numbers belong to.

That guard is not decoration. On an 8 GB machine with a 1.75 GB pagefile the
commit limit is under 10 GB, and a step that walks past it does not fail:
Windows logs *low virtual memory* and the machine freezes or bugchecks. One
afternoon's event log shows `vvp.exe` holding 28 GB and bugcheck `a5` four
minutes later. `python tools/memreport.py` prints where the memory went - RAM,
available, commit headroom and the biggest processes - so it is clear whether a
build has room before it starts. `tools/set_pagefile.ps1` (run elevated) gives
C: an explicit pagefile size, which is the other half of the fix: with Windows
choosing, this 8 GB box got 1792 MB and a ~9.8 GB commit limit. It applies at
the next reboot.

  python tools/run_benches.py                # all of them, guarded
  python tools/run_benches.py --only tb_spu  # one bench (repeatable)
  python tools/run_benches.py --restamp      # stamp the saved samples
  python tools/run_benches.py --only tb_sc --write-times  # refresh one

Run the steps by hand with the commands below; each comment shows the verdict
and the numbers it prints. On a bare shell put both toolchain directories on
`PATH`, the suite's `bin/` and its `lib/`: `vvp` loads `libvvp-1.dll` from the
latter, so with `bin/` alone every compile succeeds and the simulation then
exits 127 with "cannot open shared object file". The runner sets both itself,
which is why this only bites the by-hand commands.

```bash
cd fpga
# 1. video timing — all three refresh modes
iverilog -g2012 -o /tmp/tb_vt tb/tb_video_timing.sv rtl/video/video_timing.sv
vvp /tmp/tb_vt
# tb_video_timing: native   330x679 -> 59.8277 Hz, 98304 active px, 1120350 clocks
# tb_video_timing: 59.95    344x650 -> 59.9535 Hz, 98304 active px, 1118000 clocks
# tb_video_timing: 60.00    331x675 -> 60.0004 Hz, 98304 active px, 1117125 clocks
# tb_video_timing: PASS

# 2. dual-screen composer — layouts, swap, rotation, clip, lid blackout
iverilog -g2012 -o /tmp/tb_sc tb/tb_composer.sv \
         rtl/video/screen_composer.sv rtl/video/engine_a.sv \
         rtl/video/engine_b.sv rtl/video/renderer_2d.sv
vvp /tmp/tb_sc
# tb_composer: PASS

# 3. input — KEYINPUT order/polarity, swaps, stylus, mic, the lid chord
iverilog -g2012 -o /tmp/tb_in tb/tb_input_mapper.sv rtl/input/input_mapper.sv
vvp /tmp/tb_in
# tb_input_mapper: PASS

# 3a. the microphone's LTC2308 on the bus: twelve bits into `sample`,
# a later conversion replacing them, conversions at 48 kHz
iverilog -g2012 -o /tmp/tb_mic tb/tb_mic_adc.sv \
         rtl/input/mic_adc.sv sys/ltc2308.sv
vvp /tmp/tb_mic
# tb_mic_adc: PASS

# 3a-2. input replay — record and play back the one-word-per-frame input
#       image: Off is a wire, Record stores every field (all 48 bits, high
#       padding included), Play returns the words in order and hands the
#       live input back, a full log stops at its depth and replays whole,
#       the log survives a core reset, and a new Record starts at index 0
iverilog -g2012 -o /tmp/tb_replay tb/tb_input_replay.sv \
         rtl/input/input_replay.sv
vvp /tmp/tb_replay
#   37 checks
# TB INPUT REPLAY PASS

# 3a-3. the replay status strip — the log's state drawn along the bottom
#       row of the picture: REC or FULL with the stored frames, PLAY or END
#       with the position and the log's length, EMPTY when Play was chosen
#       with nothing recorded, the bar's own edges, and nothing at all
#       while the OSD row is Off
iverilog -g2012 -o /tmp/tb_replay_status tb/tb_replay_status.sv \
         rtl/video/replay_status.sv rtl/video/font5x7.sv
vvp /tmp/tb_replay_status
#   75 checks
# TB REPLAY STATUS PASS

# 3b. ARM7TDMI core — two hand-assembled programs run through a bus model:
#     ARM execution (ADD/CMP/MOVEQ/MUL/barrel shifter), STR/LDR round trip,
#     B/BL and BX into Thumb and back, the SWI and IRQ vectors with MOVS
#     pc,lr returns, HALTCNT holding the core until an interrupt, then a
#     second program for STMIA/LDMIA writeback, LDRH/STRH, LDRSB/LDRSH sign
#     extension, SWP's read and write halves, and Thumb PUSH/POP
iverilog -g2012 -o /tmp/tb_arm7 tb/tb_arm7.sv rtl/cpu/arm7_core.sv \
         rtl/cpu/swi_hle.sv rtl/cpu/swi_share.sv
vvp /tmp/tb_arm7
# fetch buffer on : 177 bus reads
# TB ARM7 PASS
# iverilog -Ptb_arm7.FETCH_BUF=0 ... prints the same program without the
# buffer: 178 bus reads, 22.69 us against 22.03 us

# 3c. ARM946E-S core — three programs assembled by keystone and read back by
#     capstone (tools/gen_arm9_programs.py), run through the same bus model
#     plus the high vector page the DS's post-BIOS CP15 V bit selects:
#     integer ARM (ADD/CMP/MOVEQ, shifter, MUL/MLA/UMULL/SMULL, STR/LDR, BX
#     into Thumb and back, SWI through 0xFFFF0008, the IRQ vector, a BL
#     subroutine), then the ARMv5TE additions (SMULxy/SMLAxy/SMULWy/SMLAWy/
#     SMLALxy, CLZ, QADD/QSUB/QDADD/QDSUB with the sticky Q flag read back
#     through MRS twice, LDRD/STRD with immediate, register and writeback
#     forms, LDRH/LDRSB/LDRSH, a misaligned LDR rotating while misaligned
#     STR/LDRH/STRH force-align, LDM/STM on the user bank from IRQ mode, and
#     SWP), then CP15 (main ID, cache type, the post-BIOS control value,
#     c2/c5/c9, c7 reading as zero, V moving the vectors down), SWI and BKPT
#     through the low vector, an undefined coprocessor opcode, MSR/MRS over
#     the flag fields, and Thumb PUSH/POP, BKPT and BLX
iverilog -g2012 -I tb -o /tmp/tb_arm9 tb/tb_arm9.sv rtl/cpu/arm9_core.sv \
         rtl/cpu/arm9_cache_tag.sv rtl/cpu/arm9_cache_data.sv \
         rtl/cpu/swi_hle.sv rtl/cpu/swi_share.sv  # cap 360: 151 s
vvp /tmp/tb_arm9
# fetch buffer on : 553 bus reads
# 161 checks, 0 failure(s)
# TB ARM9 PASS
# iverilog -Ptb_arm9.FETCH_BUF=0 ... prints the same program without the
# buffer (372 bus reads)
# 3c-2. ARM9 TCM — the 32 KB instruction and 16 KB data TCM as storage behind
#       the CPU's bus port: a data-TCM write and read with no fabric traffic,
#       the byte lanes, the instruction TCM and the 32 MB area that mirrors its
#       32 KB at 0x01000000 (where libnds and blocksds run from), the control
#       bit and region size sending the same address to the fabric instead, and
#       a miss passing through with its strobes intact
iverilog -g2012 -o /tmp/tb_tcm tb/tb_tcm.sv rtl/cpu/arm9_tcm.sv
vvp /tmp/tb_tcm
# TB TCM PASS
# 3c-3. the TCM through the core — the stage where NDS.sv puts it, with the
#       core itself programming it. A program assembled by keystone and read
#       back by capstone (tools/gen_tcm_program.py) writes the data TCM's
#       region register (c9 opcode_2 0) and c1 bit 16, stores and byte-patches
#       a word there, writes the instruction TCM's region register (opcode_2
#       1) and c1 bit 18, reads both c9 registers back through MRC, then
#       copies two instructions into the ITCM at 0x01000000 and runs them.
#       Checks the values it leaves, that neither TCM window ever reached the
#       fabric model, that a TCM access is answered on the cycle the core
#       samples it while a fabric access takes its wait state, and that the
#       fabric did serve the program and its results block
iverilog -g2012 -o /tmp/tb_arm9_tcm tb/tb_arm9_tcm.sv          rtl/cpu/arm9_core.sv rtl/cpu/arm9_tcm.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv
vvp /tmp/tb_arm9_tcm
# 20 checks
# TB ARM9 TCM PASS

# 3c-4. the CP15 cache state and the c7 decode — a program assembled by
#       keystone and read back by capstone (tools/gen_cp15_program.py) runs
#       through the core: c2's two cachability maps, c3's write-buffer map,
#       c5's four permission halves, c6's eight regions (and the DS's
#       opcode_2 1 mirror), c9's lockdown registers against the TCM region
#       registers, the c7 reads, each of the nine c7 commands the ARM946E-S
#       has (the two it does not raise nothing), and a WFI that stops the
#       core until an interrupt and resumes at the next instruction
iverilog -g2012 -o /tmp/tb_arm9_cp15 tb/tb_arm9_cp15.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv
vvp /tmp/tb_arm9_cp15
# 45 checks
# TB ARM9 CP15 PASS

# 3c-5. the cache tags and the line state the c7 commands act on, at both
#       geometries — an access fills a line and hits on it next time, a
#       store dirties it, clean by address and by index clear one line,
#       test-and-clean clears them all in a cycle, invalidate-all empties
#       the cache at once (twice over: the second must not resurrect a line
#       the first threw away), and a locked way is never chosen as a victim
iverilog -g2012 -o /tmp/tb_cache_tag tb/tb_arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_tag.sv
vvp /tmp/tb_cache_tag
#   62 checks
# TB ARM9 CACHE TAG PASS

# 3c-7. the data cache serving loads — a program through the core with c1
#       bit 2 on, watched at the bus rather than only at the registers: the
#       first load's own read plus the other seven words of its line, then
#       four loads that cost nothing, a store whose value comes back out of
#       the array, a byte and a halfword taken out of a cached word, a second
#       line in the same set filling the next way, invalidate-all, and the
#       cache switched off
iverilog -g2012 -o /tmp/tb_cache_path tb/tb_arm9_cache_path.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv rtl/cpu/swi_hle.sv rtl/cpu/swi_share.sv
vvp /tmp/tb_cache_path
#   22 checks
# TB ARM9 CACHE PATH PASS

# 3c-8. the instruction cache serving fetches — the same through the core
#       with c1 bit 12 on and the bus watched: three fetches before the
#       cache comes on, one line fill, a loop that costs nothing, a second
#       line served after one fill, an invalidate that makes the next fetch
#       pay for the line again, and Thumb code taken out of the array
iverilog -g2012 -o /tmp/tb_icache tb/tb_arm9_icache.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv rtl/cpu/swi_hle.sv rtl/cpu/swi_share.sv
vvp /tmp/tb_icache
#   7 checks
# TB ARM9 ICACHE PASS

# 3c-9. a write from another master — the fabric's snoop port driven the way
#       main_bus drives it: a word written into main RAM behind the cache's
#       back is what the next load returns, the line pays a fill again, a
#       code line is fetched again, and a snoop of a line nothing holds
#       leaves the line beside it alone
iverilog -g2012 -o /tmp/tb_coh tb/tb_arm9_coherence.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv rtl/cpu/swi_hle.sv \
         rtl/cpu/swi_share.sv
vvp /tmp/tb_coh
#   7 checks
# TB ARM9 COHERENCE PASS

# 3c-10. what the caches are worth — the same loops at each cache bit with a
#        clock counter and eight marker stores: 21.29 cycles an iteration
#        for two fetched instructions and 8.28 cached, 19.18 for three and a
#        load against 13.28
iverilog -g2012 -o /tmp/tb_cycles tb/tb_arm9_cycles.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv rtl/cpu/swi_hle.sv \
         rtl/cpu/swi_share.sv
vvp /tmp/tb_cycles
#   8 checks
# TB ARM9 CYCLES PASS

# 3c-11. one snooped line costs one refill: four ways of one set resident,
#        one of them snooped, and only that line pays again -- 40 reads in
#        all where the set-granular drop paid 64 -- while a snoop into a set
#        that holds nothing is free
iverilog -g2012 -o /tmp/tb_snoop_cost tb/tb_arm9_snoop_cost.sv          rtl/cpu/arm9_core.sv rtl/cpu/arm9_cache_tag.sv          rtl/cpu/arm9_cache_data.sv rtl/cpu/swi_hle.sv          rtl/cpu/swi_share.sv
vvp /tmp/tb_snoop_cost
#   7 checks
# TB ARM9 SNOOP COST PASS

# 3c-6. the lines themselves — a word read back where it was written, the
#       four ways of a set kept apart, the eight words of a line kept apart,
#       one byte lane written and the other three untouched, an all-lanes-off
#       write changing nothing, the deepest address of each geometry not
#       wrapping onto set 0, the two geometries not sharing cells, and the
#       enable holding the read port still
iverilog -g2012 -o /tmp/tb_cache_data tb/tb_arm9_cache_data.sv \
         rtl/cpu/arm9_cache_data.sv
vvp /tmp/tb_cache_data
#   31 checks
# TB ARM9 CACHE DATA PASS

# 3d. CPU clock ratio — both cores through cpu_ce and cpu_ce_bridge onto the
#     REAL bus (main_bus, mem_arbiter, an SDRAM device model), running the same
#     64-iteration program — assembled by keystone and read back by capstone
#     (tools/gen_clk_program.py), loaded twice with only its data-base literal
#     differing. Checks the enable pattern (2:1 / 1:1 / 1:2 over 1024 cycles),
#     that each core produces the same sums through main RAM on every mode, and
#     that the ARM7's own cycles are twice as long — then prints what that does
#     to wall-clock time, which is 1.16x, not 2x (see the CPU section above)
iverilog -g2012 -I tb -o /tmp/tb_clk tb/tb_cpu_clk.sv \
         rtl/cpu/arm9_core.sv rtl/cpu/arm7_core.sv rtl/cpu/swi_hle.sv \
         rtl/cpu/swi_share.sv rtl/cpu/arm9_cache_tag.sv \
         rtl/cpu/arm9_cache_data.sv \
         rtl/cpu/cpu_ce.sv rtl/cpu/cpu_ce_bridge.sv \
         rtl/bus/main_bus.sv rtl/bus/bios_rom.sv rtl/mem/mem_arbiter.sv rtl/cart/cheat_engine.sv \
         rtl/audio/midi_port.sv rtl/bus/ipc.sv rtl/bus/nds_timers.sv \
         rtl/bus/math_unit.sv rtl/bus/sys_io.sv rtl/bus/nds_rtc.sv \
         rtl/bus/spi.sv rtl/bus/fw_default.sv
vvp /tmp/tb_clk
# Normal   : ARM9 1024/1024 enabled, ARM7 512/1024 (2.00:1)
# Normal   : ARM9 alone: 4448 cycles, 4448 enabled (16.66 clk_sys per instruction)
# Normal   : ARM7 alone: 5171 cycles, 2585 enabled (19.37 clk_sys, 9.68 own cycles per instruction)
# Normal   : ARM7/ARM9 end to end = 1.16x on this program
# ARM7 x4  : ARM9 alone: 5170 cycles, 2585 enabled
# Normal   : both     : ARM9 6919 cycles (6919 enabled), ARM7 6906 (3453)
# TB CPUCLK PASS

# 3e. BIOS SWI bank — every call in `swi_hle` against a memory model with the
#     same protocol as the cores' bus: Div (signed, and division by zero),
#     Sqrt (0, 1, 2, 144, 145, 0xFFFFFFFF), CpuSet 32/16-bit copies and fill,
#     CpuFastSet copy and fill, LZ77 including an overlapping back-reference,
#     RL runs and literals, and the three wait calls against IME/IE/IF
iverilog -g2012 -o /tmp/tb_swi_hle tb/tb_swi_hle.sv rtl/cpu/swi_hle.sv
vvp /tmp/tb_swi_hle
# tb_swi_hle: PASS

# 3e-2. the shared bank — one engine, two callers, each with its OWN memory
#       model, so this checks not just the numbers but which master the
#       engine's accesses went out on: both calling in the same cycle (one
#       runs, the other waits), round robin in both directions (whoever ran
#       last yields, so neither starves), an SWI outside the bank, CpuSet on
#       each side landing only in that side's memory, the ARM7 calling with
#       ce7 at half rate, and never two masters on the engine at once
iverilog -g2012 -o /tmp/tb_swi_share tb/tb_swi_share.sv \
         rtl/cpu/swi_hle.sv rtl/cpu/swi_share.sv
vvp /tmp/tb_swi_share
# TB SWI_SHARE PASS

# 3f. DDR3 clock-domain bridge — the core's 67.027964 MHz against the
#     framework's 50 MHz DDRAM reference (deliberately not an integer ratio):
#     a read returns the line the model served, a write arrives with its byte
#     enables, RD/WE are held under BUSY and the read waits for DOUT_READY,
#     one request is one transaction, and the ack is a level that outlives the
#     DDR side's work until the core retires the access
iverilog -g2012 -o /tmp/tb_ddrb tb/tb_ddr_bridge.sv rtl/cart/ddr_bus_bridge.sv
vvp /tmp/tb_ddrb
# TB DDR BRIDGE PASS

# 4. cart — DDR3 line FIFO (BUSY hold-until-accept), partial-line tail
#     flush, 256 Mbit + 512 MB capacity, window reads, and the four game
#     slots: separate 64 MB regions, the 16 header bytes (title + game
#     code) latched per slot and read back, header byte 0x14 kept per slot,
#     the ARM9/ARM7 entry points at 0x24/0x34 latched per slot
#     and clamped to 512 MB, window following boot_slot, slot list and
#     sizes surviving a core reset, and the AUXSPI probe classifying each
#     slot's parsed chip (including a NAND record, which has no SPI part),
#     plus a slot overwritten by a fifth game, a probe abandoned by
#     Clear game slots, a mounted save image surviving a core reset, and
#     Save save data blocked while the boot slot differs from the
#     last-loaded slot
iverilog -g2012 -o /tmp/tb_cart tb/tb_cart_slot.sv \
         rtl/cart/cart_slot.sv rtl/cart/save_spi.sv rtl/cart/save_probe.sv \
         rtl/cart/save_file.sv rtl/cart/save_type_map.sv
vvp /tmp/tb_cart
# tb_cart_slot: PASS

# per-game overclock reference — auto mode follows the loaded game code
iverilog -g2012 -o /tmp/tb_oc tb/tb_oc_lookup.sv rtl/cpu/oc_lookup.sv
vvp /tmp/tb_oc
# tb_oc_lookup: PASS

# 5. main bus — masters, WRAM/IO, SDRAM window, cart bridge, cheat patch,
#    the AUX SPI / MIDI port, the ARM7-only SPU window (0x400..0x51F, which
#    the ARM9 sees as the geometry engine) and the ARM7-only EXTKEYIN
#    (0x136: hinge, pen, X/Y mirror) decoded through the real bus
iverilog -g2012 -o /tmp/tb_bus tb/tb_main_bus.sv \
         rtl/bus/main_bus.sv rtl/bus/bios_rom.sv rtl/mem/mem_arbiter.sv rtl/cart/cheat_engine.sv \
         rtl/audio/midi_port.sv rtl/bus/ipc.sv rtl/bus/nds_timers.sv \
         rtl/bus/math_unit.sv rtl/bus/sys_io.sv rtl/bus/nds_rtc.sv \
         rtl/bus/spi.sv rtl/bus/fw_default.sv
vvp /tmp/tb_bus
# tb_main_bus: PASS

# 2b. the same bus with the real 32 MB pak behind it: the same twelve pak
# checks, but the bytes go through exp_ddr's line cache, its write buffer
# and its port handshake instead of a mock that answers directly
iverilog -g2012 -DPAK_REAL -o /tmp/tb_busre tb/tb_main_bus.sv          rtl/bus/main_bus.sv rtl/bus/bios_rom.sv rtl/mem/mem_arbiter.sv rtl/cart/cheat_engine.sv          rtl/audio/midi_port.sv rtl/bus/ipc.sv rtl/bus/nds_timers.sv          rtl/bus/math_unit.sv rtl/bus/sys_io.sv rtl/bus/nds_rtc.sv          rtl/bus/spi.sv rtl/bus/fw_default.sv rtl/mem/exp_ddr.sv
vvp /tmp/tb_busre
# tb_main_bus: PASS

# 5b. the 32 MB pak's DDR3 shim on its own
iverilog -g2012 -o /tmp/tb_exp tb/tb_exp_ddr.sv rtl/mem/exp_ddr.sv
vvp /tmp/tb_exp
# tb_exp_ddr: PASS

# 5c. the cart and the pak taking turns on the DDR3 port
iverilog -g2012 -o /tmp/tb_ddr_arb tb/tb_ddr_arb.sv rtl/mem/ddr_arb.sv
vvp /tmp/tb_ddr_arb
# tb_ddr_arb: PASS

# 5e. what a pak access costs with the cart streaming
iverilog -g2012 -o /tmp/tb_pakw tb/tb_pak_worst.sv \
         rtl/mem/exp_ddr.sv rtl/mem/ddr_arb.sv
vvp /tmp/tb_pakw
# tb_pak_worst: PASS

# 5d. the SDRAM map's fixed regions still clear each other, and the DDR3
# split with them
python tools/check_memmap.py
# check_memmap: PASS

# the guards test themselves: each one is handed a broken map and must
# refuse it, or it has not been shown to catch anything
python tools/test_check_memmap.py
# test_check_memmap: PASS (7 cases)
python tools/test_check_docs.py
# test_check_docs: PASS (25 cases)
python tools/test_check_benches.py
# test_check_benches: PASS (18 cases)
python tools/test_check_style.py
# test_check_style: PASS (12 cases)


python tools/test_check_generated.py
# test_check_generated: PASS (26 cases)
python tools/test_check_hook.py
# test_check_hook: PASS (6 cases)
python tools/test_readme_quotes.py
# test_readme_quotes: PASS (19 cases)
python tools/test_quartus_status.py
# test_quartus_status: PASS (20 cases)
python tools/test_doc_report_check.py
# test_doc_report_check: PASS (18 cases)

# every bench in tb/ is compiled and run by this snippet, and each step runs
# the binary it just built -- the shape that keeps a bench from going unrun
python tools/check_benches.py
# check_benches: PASS

# every tool here stays inside 79 columns, bar the files that
# predate the rule and carry their count; a stale count is reported
python tools/check_style.py
# check_style: PASS

# the generated files are what their generators write, byte for byte --
# the comparison is against the committed blob, since a checkout on
# Windows carries CRLF and the generators write LF
python tools/check_generated.py
# check_generated: PASS
python tools/check_hook.py
# check_hook: PASS

# the build-stamp tool: its cases run against throwaway trees
python tools/test_bump_build_id.py
# test_bump_build_id: PASS (75 cases)

# 6. cheat engine — GBATEK type table, guard block, lockout, reload
iverilog -g2012 -o /tmp/tb_cheat tb/tb_cheat_engine.sv rtl/cart/cheat_engine.sv
vvp /tmp/tb_cheat
# tb_cheat_engine: PASS

# 7. video filter — pass-through latency, uniform blend, step edge
iverilog -g2012 -o /tmp/tb_vf tb/tb_video_filter.sv rtl/video/video_filter.sv
vvp /tmp/tb_vf
# TB VIDEO_FILTER PASS

# 8. palette — all six profiles against hand-computed values
iverilog -g2012 -o /tmp/tb_pal tb/tb_palette.sv rtl/video/palette.sv
vvp /tmp/tb_pal
# TB PALETTE PASS

# 9. audio filter — width, saturation, EQ convergence, hold
iverilog -g2012 -o /tmp/tb_af tb/tb_audio_filter.sv rtl/audio/audio_filter.sv
vvp /tmp/tb_af
# TB AUDIO FILTER PASS

# 10. shared 2D renderer — backdrop, text BG, hflip, OBJ, line swap,
#      3D layer merge (opaque frame pixels, sprite wins the tie)
iverilog -g2012 -o /tmp/tb_rd tb/tb_renderer_2d.sv rtl/video/renderer_2d.sv
vvp /tmp/tb_rd
# tb_renderer_2d: PASS

# 11. DMA — immediate/vblank/hblank, 16/32-bit, repeat, IRQ, readback, all
#     of it with the ARM7's clock enable low on alternate cycles (so every bus
#     response is exercised both through the gate and around it), then the same
#     transfer timed at that pace against the enable held high
iverilog -g2012 -o /tmp/tb_dma tb/tb_dma_engine.sv rtl/bus/dma_engine.sv
vvp /tmp/tb_dma
# 8 units: 112 cycles gated, 67 ungated (1.67x)
# tb_dma_engine: PASS

# 11b. split DMA banks and display IRQs — real main_bus, sys_io and two
#      DMA engines, with WRAMCNT mode 1 halves and per-CPU display IRQs
iverilog -g2012 -o /tmp/tb_dma_display tb/tb_dma_display.sv \
         rtl/bus/main_bus.sv rtl/bus/bios_rom.sv rtl/bus/dma_engine.sv \
         rtl/mem/mem_arbiter.sv rtl/cart/cheat_engine.sv \
         rtl/audio/midi_port.sv rtl/bus/ipc.sv rtl/bus/nds_timers.sv \
         rtl/bus/math_unit.sv rtl/bus/sys_io.sv rtl/bus/nds_rtc.sv \
         rtl/bus/spi.sv rtl/bus/fw_default.sv
vvp /tmp/tb_dma_display
# tb_dma_display: PASS

# 11c. NDS top-level scanline timer, display IRQ and DMA wiring through
#      NDS.sv: real emu top, main_bus, both DMA engines and the line timer
iverilog -g2012 -i -I . -I rtl -I sys -s tb_nds_top \
         -o /tmp/tb_nds_top tb/tb_nds_top.sv NDS.sv rtl/*/*.sv
vvp /tmp/tb_nds_top
# tb_nds_top: PASS

# 11d. NDS.sv-level real-BIOS boot: both F3/F4 images load through the real
#      ioctl path, the CPUs leave reset on their own vectors with no cart,
#      and SWIs vector to stub handlers instead of the HLE bank
iverilog -g2012 -i -I . -I rtl -I sys -s tb_bios_boot \
         -o /tmp/tb_bios_boot tb/tb_bios_boot.sv NDS.sv rtl/*/*.sv
vvp /tmp/tb_bios_boot
# tb_bios_boot: PASS

# 12. VRAM bank arbiter — VRAMCNT map, MST decode, offsets, priority,
#      3D write-back and 3D layer read-back
iverilog -g2012 -o /tmp/tb_vram tb/tb_vram_arbiter.sv rtl/video/vram_arbiter.sv
vvp /tmp/tb_vram
# tb_vram_arbiter: PASS

# 13. geometry engine — GXFIFO decode, matrix stack, viewport, vertices
iverilog -g2012 -o /tmp/tb_gx tb/tb_geometry_engine.sv \
         rtl/video/geometry_engine.sv
vvp /tmp/tb_gx
# tb_geometry_engine: PASS

# 14. rasterizer — triangle and quad fill, colour, clipping
iverilog -g2012 -o /tmp/tb_ras tb/tb_raster_engine.sv \
         rtl/video/raster_engine.sv
vvp /tmp/tb_ras
# tb_raster_engine: PASS

# 15. full 3D path — GX commands, rasterizer, VRAM write-back and the
#     engine A composite in one netlist through the real memory chain: a
#     submitted triangle must come out of the composer port as a pixel
iverilog -g2012 -o /tmp/tb_3dp tb/tb_3d_path.sv tb/sdram_model.sv \
         rtl/mem/sdram_ctrl.sv rtl/mem/mem_arbiter.sv \
         rtl/video/geometry_engine.sv rtl/video/raster_engine.sv \
         rtl/video/vram_arbiter.sv rtl/video/renderer_2d.sv
vvp /tmp/tb_3dp
# tb_3d_path: PASS

# 16. SDRAM controller — strict device model: init, open-row reuse, row
#     crossing (PRE before ACT), byte masks, refresh with banks closed
iverilog -g2012 -o /tmp/tb_sd tb/tb_sdram_ctrl.sv \
         rtl/mem/sdram_ctrl.sv tb/sdram_model.sv
vvp /tmp/tb_sd
# tb_sdram_ctrl: PASS

# 17. MIDI port — AUXSPICNT/AUXSPIDATA decode, 8N1 31.25 kbaud on the wire
#     (bit timing measured, not assumed), queueing, busy bit, receive and
#     the internal demo stream
iverilog -g2012 -o /tmp/tb_midi tb/tb_midi_port.sv rtl/audio/midi_port.sv
vvp /tmp/tb_midi
# TB MIDI PORT PASS

# 18. MT-32-pi audio mix — 48 kHz tick, pass-through when off, mute at 0%,
#     signed gain at 100%, saturation both ways
iverilog -g2012 -o /tmp/tb_mix tb/tb_audio_mix.sv rtl/audio/audio_mix.sv
vvp /tmp/tb_mix
# TB AUDIO MIX PASS

# 19. MT-32-pi LCD overlay — panel stream captured into a framebuffer and
#     drawn over the picture; every output pixel compared with the panel
#     content (catches a capture that drops, repeats or shifts one), box
#     edges, passthrough outside the box and with the option off, a later
#     frame replacing the earlier content, the 2x size (both pixels of a
#     doubled dot, the 2x box extent at 256x128), and all four corners
#     including 2x bottom right (dot at the shifted position, picture
#     where the box is not)
iverilog -g2012 -o /tmp/tb_lcd tb/tb_lcd_overlay.sv rtl/video/lcd_overlay.sv
vvp /tmp/tb_lcd
# TB LCD OVERLAY PASS

# 20. MT-32-pi selection — mode request level, index follows the bank
#     0..7, and the reload pulse firing exactly once (and for exactly its
#     hold time) when the synth or the bank changes, but not for a bank
#     change in MT-32 mode
iverilog -g2012 -o /tmp/tb_sel tb/tb_mt32_select.sv rtl/audio/mt32_select.sv
vvp /tmp/tb_sel
# TB MT32 SELECT PASS

# 21. boot menu — closed = passthrough; header/number/title/game-code/size/
#     save-type/footer pixels checked against the glyph shapes at their
#     documented cells (including a blank space between words, and the cell
#     that must stay blank between a four-character size and the save type);
#     the bar following Up/Down, wrapping, and running from column 4 to the
#     edge; each row's size and save type coming from its own slot, four
#     different records across four rows, empty slots showing neither; A
#     booting a valid slot and ignoring an empty one; NO GAMES LOADED;
#     close and disable
iverilog -g2012 -o /tmp/tb_menu tb/tb_boot_menu.sv \
         rtl/video/boot_menu.sv rtl/video/font5x7.sv
vvp /tmp/tb_menu
# TB BOOT MENU PASS

# 22. save probe — the RDSR/RDID/RD path of GBATEK against the emulated
#     chip, once per modelled part: the 0.5K EEPROM by its F0h status,
#     FLASH 256K/512K/1M/8M by the RDID capacity byte, EEPROM 512K
#     (64 KB)/8K and FRAM 8K/32K by the address mirrors and the WIP bit,
#     the 128K EEPROM by the 16/24-bit read-back split, a NAND or empty
#     record by open bus, and all 12 OSD save-type option indices through
#     save_type_map
iverilog -g2012 -o /tmp/tb_probe tb/tb_save_probe.sv \
         rtl/cart/save_spi.sv rtl/cart/save_probe.sv rtl/cart/save_type_map.sv
vvp /tmp/tb_probe
# TB SAVE PROBE PASS

# 23. real-time clock — the S-35180 three-wire port at 4000138h, driven
#     the way the ARM7 bit-bangs it: reset date, BCD rollover (month ends,
#     leap February, 2030 vs 2032 and the 2099 wrap), 12/24-hour readback,
#     write-then-readback, a read that keeps its snapshot across a seconds
#     rollover, alarm 1/2 matching with wildcards and `/INT`, per-minute
#     INT1 edge/steady modes, status-1 flag auto-clear, the command fixed
#     code, the port latch, and software reset
iverilog -g2012 -o /tmp/tb_rtc tb/tb_rtc.sv rtl/bus/nds_rtc.sv
vvp /tmp/tb_rtc
# TB RTC PASS

# 24. SPI bus — the firmware flash (ID, status, the synthesised user
#     settings with their CRC16 in every OSD language, program/erase
#     through the shadow RAM, and the 256 KB image loaded via fw_flash
#     into a DDR3 model), the TSC2046 touchscreen (X, Y, released,
#     microphone) and the power management device, all through
#     SPICNT/SPIDATA
iverilog -g2012 -o /tmp/tb_spi tb/tb_spi.sv \
         rtl/bus/spi.sv rtl/bus/fw_default.sv rtl/bus/fw_flash.sv
vvp /tmp/tb_spi
# TB SPI PASS

# 25. system I/O — timers (prescaler, cascade, overflow IRQ), IPCSYNC and
#     both FIFOs with their edge-triggered interrupts, the ARM9 DIV/SQRT
#     coprocessor (signed results, divide-by-zero, both sqrt modes), the
#     per-CPU IRQ banks, POSTFLG and HALT
iverilog -g2012 -o /tmp/tb_sysio tb/tb_sys_io.sv \
         rtl/bus/sys_io.sv rtl/bus/nds_timers.sv rtl/bus/ipc.sv \
         rtl/bus/math_unit.sv rtl/bus/nds_rtc.sv rtl/bus/spi.sv \
         rtl/bus/fw_default.sv
vvp /tmp/tb_sysio
# TB SYS IO PASS

# 25b. system I/O on the CPU's clock — the timers are a divider of the clock
#      the ARM7 runs on (GBATEK gives 33.513982 MHz for both CPUs), so they
#      count its enable and the count is exact: 2000 clocks -> 1000 counts at
#      Normal, 2000 at ARM7 x2, the prescaler divides those ticks, and the
#      ARM9's own timer set counts the same clock without following the ARM9's
#      enable. The RTC is the control: its one-second divider is fed from a
#      free-running reference and must not move with the CPU at all
iverilog -g2012 -o /tmp/tb_sclk tb/tb_sys_clk.sv \
         rtl/bus/sys_io.sv rtl/bus/nds_timers.sv rtl/bus/ipc.sv \
         rtl/bus/math_unit.sv rtl/bus/nds_rtc.sv rtl/bus/spi.sv \
         rtl/bus/fw_default.sv rtl/cpu/cpu_ce.sv
vvp /tmp/tb_sclk
# Normal  : 2000 clocks -> 1000 ARM7 enables, timer +1000
# ARM7 x2 : 2000 clocks -> 2000 ARM7 enables, timer +2000
# ARM7 x4 : 2000 ARM7 enables, ARM7 timer +2000, ARM9 timer +2000
# RTC     : 75 reference pulses, 150 ARM7 enables -> divider +75
# TB SYS CLK PASS

# 26. SPU — the sixteen channels: SOUNDxCNT/SAD/TMR/PNT/LEN round-trips,
#     PCM8 and PCM16 in order, volume multiplier/divider, panning, master
#     volume and the OSD volume, two channels summing, all sixteen summing
#     (each slot exactly once, which is what the one-per-clock mix pass can
#     get wrong), a loud mix clamping (not wrapping), one-shot end/hold, the
#     short-length hang,
#     key-off, a PCM8 loop, ADPCM against golden vectors (including a step
#     index clamped to 88), the ADPCM loop point's snapshot and reload, and
#     the sample rate following TMR (measured against GBATEK's formula)
iverilog -g2012 -o /tmp/tb_spu tb/tb_spu.sv rtl/audio/spu.sv
vvp /tmp/tb_spu
# TB SPU PASS

# 26b. FLASH save data path — blank part, page program, 256-byte page wrap,
#      erase without WREN ignored, 4 KB sector erase confined to its sector,
#      chip erase, and the 64 KB backed window (above it reads FFh and drops
#      programs, rather than aliasing onto low memory)
iverilog -g2012 -o /tmp/tb_flash tb/tb_flash_save.sv rtl/cart/save_spi.sv
vvp /tmp/tb_flash
# TB FLASH SAVE PASS

# 26c. save file — the SD save image: a 600-byte image mounts and loads
#      two sectors into the chip, the tail stays FFh, a blank image is
#      ready at once, Save save data writes all 128 sectors and every
#      word matches, word 0 is on the buffer before sd_ack, the mounted
#      image stays ready across a core reset, a reset during a load
#      restarts it from sector 0, a read-only image still loads but
#      refuses Save and keeps that flag across reset, a .sav download
#      fills the chip and another extension touches nothing, and a .sav
#      longer than 64 KB is dropped rather than folded back
iverilog -g2012 -o /tmp/tb_savefile tb/tb_save_file.sv \
         rtl/cart/save_file.sv rtl/cart/save_spi.sv
vvp /tmp/tb_savefile
# TB SAVE FILE PASS

# 26d. hps_io SD save-image timing — Main's 0x16/0x17/0x18/0x1c/0x1d
#      mailbox sequence through real cart_slot, save_file and save_spi:
#      3-clock 0x17 data words (the b_wr write pipeline) and 2-clock 0x18
#      read strobes (the registered sd_buff_din read), every loaded byte,
#      all 128 save sectors, and a 0x1c read-only mount that still loads
#      through cart_slot but keeps save_ready low and ignores Save
iverilog -g2012 -o /tmp/tb_hps_io_sd tb/tb_hps_io_sd.sv \
         rtl/cart/cart_slot.sv rtl/cart/save_file.sv \
         rtl/cart/save_spi.sv rtl/cart/save_probe.sv \
         rtl/cart/save_type_map.sv
vvp /tmp/tb_hps_io_sd
# TB HPS IO SD PASS

# 27. whole-top elaboration lint (Verilator 5+) against the REAL
#     framework in sys/ — core + framework, warning classes disabled
#     are the framework's own known Verilator complaints (legal SV,
#     Quartus-clean) plus unused-signal style noise:
mkdir -p /tmp/lintstub && printf '`define BUILD_DATE "251023"\n' > /tmp/lintstub/build_id.v
# the core's PLL is a MegaWizard megafunction (pll_0002 -> altera_pll), which
# no simulator can elaborate; the lint only needs its port shape, so it gets
# a stub. Its real numbers belong to Quartus, and the benches pin the derived
# rates against the nominal clock.
printf 'module pll(input refclk, input rst, output outclk_0, output locked);\n  assign outclk_0 = refclk;\n  assign locked = ~rst;\nendmodule\n' > /tmp/lintstub/pll.v
SRC=$(awk '/SYSTEMVERILOG_FILE/ {print $NF}' files.qip | tr '\n' ' ')
SYS=$(find sys -name '*.sv' -o -name '*.v' | grep -v 'hdmi/' \
      | grep -v 'sys_top' | grep -v 'mcp23009' | tr '\n' ' ')
verilator --lint-only -sv --top-module emu \
  -Wno-BLKANDNBLK -Wno-PROCASSWIRE -Wno-IMPLICIT -Wno-IMPLICITSTATIC \
  -Wno-TIMESCALEMOD -Wno-WIDTH -Wno-WIDTHCONCAT -Wno-PINMISSING \
  -Wno-CASEX -Wno-CASEINCOMPLETE -Wno-UNOPTFLAT -Wno-DECLFILENAME \
  -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-VARHIDDEN -Wno-SYNCASYNCNET \
  -I/tmp/lintstub -Irtl -Irtl/cpu -Irtl/bus -Irtl/cart -Irtl/mem \
  -Irtl/video -Irtl/audio -Irtl/input \
  $SRC $SYS        # exits 0, no output
# If the wrapper cannot find VERILATOR_ROOT's built-in waivers, set
# VERILATOR_ROOT=<sdk>/share/verilator and call verilator_bin directly. A
# wrapper that dies before reaching Verilator at all ("Can't locate
# Pod/Usage.pm" on a minimal Perl) is fixed the same way.

# 23. ascal's output stage (VHDL, GHDL) — the tree's ascal against the
#     unshipped output stage from docs/ladder.patch: every output
#     port one *enabled* pixel clock later, in a 1:1 clock and a gapped
#     one, all four VSCAL muxes -- the two the core wires and the sharp
#     bilinear and bicubic it cannot select -- plus two controls that must
#     be rejected: a shifted picture and a border one pixel out
python tools/check_ascal_stage.py --modes plain \
           --video nearest,bilinear,sharp,bicubic
python tools/check_ascal_stage.py --modes gapped --control

# 24. the interpolators the core cannot select, a whole output frame, and a
#     frame-buffer stub that holds every fourth burst: ascal has to tolerate
#     both and the stage still has to be exactly one enabled clock behind
python tools/check_ascal_stage.py --modes plain --video poly \
           --full-frame --stall

# 24b. horizontal adaptive polyphase luminance (GHDL) — with ADAPTIVE=>true
#      and a non-flat adaptive horizontal kernel, the tree's split max must
#      match the old full-max luminance trace exactly, and a control with
#      the pixel select swapped must be rejected
python tools/check_ascal_stage.py --adaptive-lum

# 25. the same, shrinking: a 96x48 frame into an 80x40 window, where o_vdown
#     forces the nearest mux and the copy has to reduce instead of extend
python tools/check_ascal_stage.py --modes plain --geometry down \
           --full-frame --stall

# 26. long gaps: o_ce low two clocks at a time and then three, so the stage
#     has to sit through a run of disabled clocks and the guard is not tuned
#     to one number
python tools/check_ascal_stage.py --modes gapped --gap-len 2,3 \
           --video nearest

# 27. the 2048-column cap: ascal with OHRES(2048) driven at a normal
#     1920-column NDS width and at the 2048-column cap, in a 1:1 clock and
#     a gapped one while the frame-buffer stub holds every fourth burst;
#     the trace must hold an exact active line of that width with the
#     picture at both edges, the width check must reject a short or long
#     line and a wrong-edge picture, and the output stage must still be
#     one enabled clock behind
python tools/check_ascal_stage.py --modes plain,gapped \
           --geometry wide1920,wide2048 --stall  # cap 720

# 28. the OSD's line start, where the unshipped cut registers the compare:
#     every drawn line must carry 256 pixels at the column the scaler's own
#     arithmetic names, the cut's trace must be the tree's at two widths, a
#     picture under the overlay must survive outside it and become the
#     module's own composite inside it -- including a bar that starts
#     inside it and a band that is hidden by it -- one, two and three
#     registers on that picture must each move it one column against
#     the overlay, the overlay's rows must be one centred run in short,
#     tall, 128/129-line, 319/320-line, 639/640-line and 480-, 640-, 960-
#     and 1279/1280-line frames and on the last two frames of a run and,
#     one settle frame later, on exactly one, and all eight OSD_COLOR
#     values must give their own composite
python tools/check_osd_align.py   # cap 660: rows, pictures, trace
# the modes -- `--quick` (three row frames), `--rows` (the rows and the
# enable's parity), `--pictures` (the picture runs and their controls) --
# are what the guards run; this line is the whole file
```

The bench is two files: `osd_align_model.py` holds the constants a run is
driven with, the parsing of `sys/osd.v` and of the bench's own lines, and
the claims made about them -- the row model, the picture checks and the
record of the shipped design; `check_osd_align.py` builds the trees, runs
the simulations and prints the verdict.

The rows' release gate is the full `--rows`: twelve frame heights, the
ladder's own file at two of them, and the parity control -- sixteen ok
lines, four minutes on this machine, measured green at the tooling of
this tree. `--quick` is the three-height sample the guards run, not that
gate.

The benches are compile-clean with **Icarus Verilog 14**, which enforces
declaration before use — the fabric and engines are written accordingly,
so no bench depends on implicit-net tolerance.

`tb/tb_osd_align.sv` is the one bench the snippet does not compile itself:
`sys/osd.v` has no reset, so `osd_en` and `f1` are X in a simulator and a
device powers up with them at zero. `tools/check_osd_align.py` compiles it
twice over a power-up rewrite — the tree's file and the file plus
`docs/osd-cut.patch` — and compares the two traces, so the bench is run by
that step rather than by an `iverilog` line of its own. It then runs the
tree again with every input one clock late, as ascal's stage leaves it,
and requires the drawn columns to be unchanged, with the two one-pixel
cuts still rejected behind the same delay (AREA.md, *A one-clock-late
stream*). It also drives a picture instead of zero -- a bar of white on
black left of the overlay -- and checks that the bar and the rest of the
line come through untouched while the overlay's pixels are the composite
its own rule gives, on the tree's file and the ladder's; a variant that
masks the picture is rejected, a bar that starts inside the overlay
loses exactly the columns the overlay covers, a band wholly inside it
leaves no picture pixel at all, and the picture is walked one, two and
three registers late, each adding one column to its distance from the
overlay (AREA.md, *The overlay is drawn over the picture*). Every run's
own verdict is checked too, except the masked file's, which is meant to
fail it.

`sys_top`, `mcp23009` and `hdmi/` are excluded from the lint: Verilator
5.006 cannot parse two constructs in them (unpacked-array initializer,
altera primitives) that Quartus accepts — they are framework files
compiled by Quartus, not by this lint.

The Verilator lint above needs Verilator 5+. Icarus 11 elaborates the same top
with `NDS.sv`, all RTL, and the real `ltc2308.sv` and `mt32pi.sv` framework
blocks:

    iverilog -g2012 -i -I . -I rtl -I rtl/include -I sys -s emu \
             -o /tmp/nds_top NDS.sv rtl/pll.v sys/ltc2308.sv \
             sys/mt32pi.sv rtl/*/*.sv

`-i` makes Icarus ignore missing modules. It treats `hps_io` and the PLL's
`pll_0002` block as black boxes, so their port bindings are not checked.
The command exits 0 with only framework warnings from `mt32pi.sv` and
`rtl/video/screen_composer.sv`.

### ascal's output stage (VHDL)

Everything above is SystemVerilog under Icarus. `sys/ascal.vhd` is the
framework's scaler, it is VHDL, and until now nothing in this tree compiled
it — the binding block of the only clock domain that fails had no
functional coverage at all. It needs no vendor primitives (only
`ieee.std_logic_1164` and `ieee.numeric_std`), so GHDL takes it as it is:

    choco and winget want admin; the release zip does not
    https://github.com/ghdl/ghdl/releases  ->  ghdl-mcode-6.1.0-ucrt64.zip
    unpack into %LOCALAPPDATA%\ghdl-6.1.0   (no PATH change needed)

`tools/check_ascal_stage.py` finds that copy, or `GHDL`, or `ghdl` on
`PATH`, builds two variants of the file and compares their traces:

    head   sys/ascal.vhd as the tree has it
    stage  the same file plus only the output stage's hunks from the
           unshipped fpga/docs/ladder.patch

`tb/tb_ascal_stage.vhd` drives a 48x24 frame into a 112x56 window, answers
the scaler's Avalon bursts from a 32 KB stub, and writes one line per
enabled output clock: `tick de hs vs vbl brd r g b`. The stage's claim is
that it delays every port by one enabled clock and changes nothing else, so
the check is

    stage[i+1] == head[i]      all 2000 traced ticks, all eight fields

`run_benches.py` takes it as seven steps, and this is also how to run it by
hand:

    python tools/check_ascal_stage.py --modes plain \
           --video nearest,bilinear,sharp,bicubic
    python tools/check_ascal_stage.py --modes gapped --control
    python tools/check_ascal_stage.py --modes plain --video poly \
           --full-frame --stall
    python tools/check_ascal_stage.py --adaptive-lum
    python tools/check_ascal_stage.py --modes plain --geometry down \
           --full-frame --stall
    python tools/check_ascal_stage.py --modes gapped --gap-len 2,3 \
           --video nearest
    python tools/check_ascal_stage.py --modes plain,gapped \
           --geometry wide1920,wide2048 --stall

The last step drives ascal with `OHRES => 2048` at a 1920-column and a
2048-column active line, in a 1:1 clock and a gapped one, while the
frame-buffer stub holds every fourth burst, so the new NDS output width cap
is simulated rather than only fitted. `check_width` requires an exact
active run of that many ticks in the trace and a moving picture at both
ends of it. Its synthetic controls require an exact line to pass and a line
one tick short or long and a line whose last 128 pixels repeat the first
128 to fail. The head/stage comparison still holds in the same run.

All but the wide step are under three minutes; the four default-frame muxes
in one build are 140 s, and the wide step is 340 s. The first covers the two
interpolators the core wires and the two
it cannot: ascal's `mode(2 downto 0)` picks the VSCAL mux, and without the
sharp and bicubic muxes there those branches would be compiled and never
taken.
 The second holds `o_ce`
low one clock in four — which is what makes "enabled" a measurement
instead of a guess — and runs the control in that clock. The bench
counts the clocks it held low and the tool fails a gapped run that
reports none, so a flag that never reached the entity cannot pass as
gapped.

Long gaps are their own step rather than a bigger version of that one:
`--gap-len 2,3` holds `o_ce` low two clocks in four and then three, so
the stage has to sit through a run of disabled clocks and the guard is
not tuned to one number; the bench reports the longest run it saw, which
the tool compares with the request. It also found the stub's frame-buffer
contract: in that clock the scaler presents its next read three beats
before the last burst has come back. The stub now holds `avl_waitrequest`
while a burst is in flight, as the DDR path above `vbuf` does, and checks
the beat count of every burst it finishes, with an error if one comes back
short. The tool requires at least one completed burst in every run, so a
scaler that never read a line cannot pass on a quiet trace. Each run also
prints how many reads the stub held off: none at two-clock gaps and one at
three, which is the difference the extra clock makes.

The third is the other mode the core wires, and it needed coefficients to be
testable at all: with `poly_a`/`poly_dw` left at zero the polyphase mux can
only output black, which is why this bench drove none before. `POLY` loads a
flat Q8 kernel — 64 per tap, four taps summing to 256, so the
interpolator reproduces its input — into both modes and all 256 phases.
That step also traces a whole output frame (11,200 ticks instead of 2,000, so
the copy boundary is inside the window) and refuses a frame-buffer command in
3 clocks of every 64, because a stub that never asserts `avl_waitrequest` left
ascal's back-pressure untested. The tool fails a stalled run when no command
was actually refused, so "stalled" is a checked fact and not a flag that did
nothing.

The adaptive luminance step enables `ADAPTIVE => true` and loads a non-flat
horizontal kernel (16, 48, 80 and 112 per tap, also summing to 256) beside
the flat base kernel. It compares the tree's split maximum with a reference
copy that uses the old full maximum over 2,500 ticks, and requires a control
with the pixel select swapped to differ.

Getting that right took two corrections, both worth keeping in the record.
The first stall model held every Nth read from a register, one clock late:
ascal accepted the command in the cycle the stall began and never got its
data, so 125 distinct samples fell to 52 -- and the non-vacuity guard is what
noticed. Avalon wants `avl_waitrequest` valid in the same clock as the
command it refuses, so the stub drives it from a free-running window (3 of
every 64) and both sides see it on the same edge; the picture came back at
303.

The fourth shrinks instead of growing — a 96x48 frame into an 80x40
window, where `o_vdown` forces the nearest mux and the copy has to reduce.
The bench's geometry is generics now, so this is the same bench, not a fork.

    ok   nearest, o_ce every clock: 2000 ticks, 59 distinct samples
    ok   bilinear, o_ce every clock: 2000 ticks, 403 distinct samples
    ok   control (shifted picture), o_ce every clock: a wrong stage is rejected
    ok   control (border one pixel out), gapped o_ce: a wrong stage is rejected
    ok   nearest, gapped o_ce: 2000 ticks, 58 distinct samples
    check_ascal_stage: PASS

The two long steps print the same shape with `poly ... full frame, stalls` or
`down ... full frame, stalls` in the label, at 303 and 261 distinct samples;
they are trimmed here only to keep the column.

The whole cross product has now been run, and it passes: `--video

nearest,bilinear,sharp,bicubic` at `--modes plain,gapped`, with

`--control`, once per geometry because `--geometry` takes one value --

twelve checks each way, eight interpolator-and-clock combinations and

four controls. The up/plain row reproduces the nearest 59 and bilinear

403 above, and the sharp 294 and bicubic 380 the earlier pair recorded;

the shrink geometry adds bilinear 212, sharp 216 and bicubic 211, and

every gapped variant sits a handful of samples above its plain one

(AREA.md, *The ellipse suite, both geometries*).

The ladder's ascal work also carried a second register, outside VSCAL and
aimed at another path. `o_pev` is the border enable: four 12-bit
comparators — `o_hcpt` against `o_hmin`/`o_hmax`, `o_vcpt` against
`o_vmin`/`o_vmax` — ANDed into the first position of an eleven-stage
shift. The fit that added the OSD input register put three of its eight
worst `pll_hdmi` paths on that compare, the worst at -0.793
(`o_hcpt[11]` -> `o_pev[0]`), so the compare was split in two: each axis
registers its own half one clock earlier and the first shift position ANDs
them. `o_pev(11)` comes out unchanged — it is still the decode of the pixel
that entered eleven clocks ago — and the bench is what says so. That split
is now in the shipped `ascal.vhd`, not in `docs/ladder.patch`; the stage
check still drives the border control through `o_pevh`.
`brd` moves on every traced line, 48 border pixels inside a 112-pixel line,
so a border one pixel out of place fails the same comparison the stage
passes; the tool refuses a run whose `brd` never moves, for the reason it
refuses a frozen picture.

The seed policy asks the same tree at seed 4, and that is a different fit:
4,143 LABs, `emu` -5.126, `pll_hdmi` -0.127. The four worst paths, -0.127 to
-0.123, run from `o_hcpt[5]` into `o_vcpt_pre2`, and the chain they take is
`Add177` (`o_hcpt+1`) into `LessThan38` (`o_hcpt+1<o_htotal`) into the
line-advance enable -- the horizontal counter, not the border decode. So the
seed-4 fit names the next target instead of confirming the last one, which is
the whole reason the policy asks for two.

The ladder also tried a successor register for the line counter. Four
paths at -0.177 to -0.182 in the fit before that one were `o_vcpt_pre3`'s own
carry -- `+1`, the wrap compare against `o_vtotal` and the reload all on one
clock -- so that tree kept its successor in `o_vcpt_nx` and the wrap test
read that flop instead of the end of the adder. The bench built it into the
same variant and all five steps passed. Neither counter successor is in the
shipped tree or in the current `docs/ladder.patch`; the shipped ascal
registers the wrap compares instead. That fit did not get the seed
back: 4,188 LABs, `emu` -5.841, `pll_hdmi` -0.214, 0.032 worse than the tree
it was added to, with `o_vcpt_pre2` into `o_state.sREAD` now owning seven of
the eight worst paths. At seed 4 the same tree reads -0.293, and that seed
misses on one OSD path (`v_cnt_2` into `multiscan[0]`) carrying 0.457 ns of
clock skew, with the rest of the domain at -0.047.

The control is part of the claim: it rebuilds the stage with `o_hsv(10)`
where the patch has `o_hsv(11)` and requires the comparison to reject it, so
a comparison that passed on anything could not report PASS. A second control
narrows the border by one pixel at the right edge, so the border enable's
register is covered by a rejection of its own. The run also refuses a frozen
picture — fewer than 50 distinct samples, `de` never asserting, a constant
rgb, or a `brd` that never moves — so a stage that stopped the block would
not pass either.

The line-advance enable has the same retime, and at seed 2 it is the
change that clears the domain: 4,161 LABs, `emu` -5.378, `pll_hdmi`
+0.170, 0.352 better than the tree it was added to. All eight worst paths
are now the divider, `o_div[0][20]` into `o_div[1][20]`, 5.886 ns of data
under a 6.732 ns relationship with 0.200 of uncertainty and 0.476 of skew
against it. Seed 2 is the confirmation and seed 4 is the release.

The vertical counter's successor register is out. It cost 0.032 at seed 2
and 0.166 at seed 4, so `fpga/docs/line-collector.patch` carried the pixel
counter's retime alone, and the +0.170 above belonged to a tree that patch
no longer built. That patch is retired, and the current `docs/ladder.patch`
carries no counter successor at all. AREA.md
examines the ladder that produced these rungs: two of its steps sit
inside the seed spread, one removed the path it was aimed at and still
lost slack, and the spread between two fits of one tree reads 0.055 and
0.079 over the middle rungs and 0.288 over the last. That challenge has
now been tested by its own test: the tree the patch builds reads +0.170
at seed 2 and -0.118 at seed 4, with a different worst path at each, so
the last rung's value is not a property of the change and the tree is red
by the policy rather than green at one seed. AREA.md's later round
corrects the label on that pair: both rows are the regenerated patch
tree. The tree carrying both successor registers has since been fitted
at both seeds, and it is red at both: -0.060 at seed 4, 0.058 better
than the cut, and -0.014 at seed 2, 0.184 worse than the cut's +0.170.
The two seeds name different blocks in the worst path -- `hdmi_osd` at
seed 4, `ascal` at seed 2 -- which is what AREA.md's path columns now
record for 26 fits: in five of the six trees fitted at more than one
seed, the block owning the worst path changes with the seed.

The divider under that domain is not a wall either. Reading the seed-2
database back with `report_timing -detail full_path` puts the 0.476 of
skew on two flops one row and one column apart whose clocks reach them
0.476 apart -- the branches, not the path -- and splits the 5.886 ns of
data into two 21-bit carry chains of 2.279 and 2.531 ns, because `HSCAL`
runs the divider's eight non-restoring steps two per clock over four
stages. A stage between the chains is about 2.4 ns of slack by arithmetic
from that path, and a one-add-per-clock divider rather than a register; it
is not in the patch, and scoping it in AREA.md finds that it would clear a
path no fitted tree fails on.

The sharp and bicubic muxes ride in the first step with nearest and
bilinear, and the stage carries them the same way: 294 and 380 distinct
samples over the same 2,000 ticks. `--modes plain --video nearest` alone
is the quick check, at 32 s:
a shorter window saves almost nothing, because analyse and elaborate
are what a run costs, so there is no `--quick` window to offer.

Two rewrites reach GHDL in both variants, listed at the top of the tool:
ascal relies on unsigned wraparound in a handful of `(A - B + K) MOD K`
expressions and in `o_pshift<=o_off(0)-1`, and GHDL's range check aborts on
the first cycle after reset, before the sizes are consistent. Each is
rewritten into an algebraically identical form that cannot underflow;
hardware wraps, so the value is the same.

One more thing the bench had to get right: ascal's Avalon port is a burst
master. A stub that answers one beat per read request stalls the scaler
after its first word, and the picture never arrives.

## Controls

Everything needed to play, including the touch screen, mapped from the
MiSTer virtual gamepad ("Define joystick buttons" order):

| MiSTer pad | DS |
|---|---|
| D-pad | D-pad (or stylus cursor when enabled) |
| A/B/X/Y | A/B/X/Y (OSD swap available) |
| L/R (8/9) | L/R (OSD swap available) |
| Select/Start | Select/Start |
| L2/R2/L3/R3 | Stylus tap / microphone / lid close (configurable) |
| Left stick | Stylus cursor (alternative mode) |
| USB/BT mouse, trackpad, pen | Stylus cursor (Pointer mode, left button = pen tip) |
| DualShock 4 / DualSense touchpad | Stylus, absolute (Touchpad stylus, in MiSTer's Light Gun mode) |

KEYINPUT follows GBATEK exactly (bit0=A … bit11=Y, 0=Pressed), verified in
`tb_input_mapper`. Holding the **Lid close** chord (L2+R2 by default) shuts the
shell: the hinge reads as closed on `EXTKEYIN` bit 7 and the screens go dark,
the way a real DS behaves with its lid down. The chord deliberately avoids
Select/Start, which the boot menu already uses. Keyboard users map the keyboard
as a joystick in the MiSTer menu core and it arrives through the same path.
Stylus cursors accelerate while held (250 px/s base, 1000 px/s after ~1 s).
The **Rotation** row turns the stylus with the picture. It offers 0 and
180 for now; 180 flips both axes. Pointer deltas and the absolute
touchpad point take the same flip, so the pen follows the rotated
picture without a second setting.
**Pointer** mode moves the same stylus from the pointing device MiSTer presents
to cores: a USB or Bluetooth mouse, a laptop touchpad, or a pen tablet in
mouse mode. Its left button is the pen tip, so a hovering pen moves the cursor
without touching the screen and a tap presses it. That path is relative — the
HPS sends delta packets — so the cursor starts at the centre and is walked
from there, and a pen's pressure and tilt cannot reach the DS (which has no
pressure register on its touch port anyway).

**Touchpad stylus** is the absolute one. A DualShock 4 and a DualSense both
carry a touchpad, and MiSTer's Light Gun mode turns it into an absolute
pointer: hold a finger on the pad and press the pad's OSD button once (the
screen says *Light Gun mode is ON*), and Main maps a fixed window of the pad
onto -127..+127 and sends it on `joystick_l_analog_0` — the port the left
stick uses, which this core gives to no game input. That window is inset from
the pad's edges (200..1720 of its 1920 pixels across, 300..850 of its 943
down), so a finger in the outer margin does nothing; inside it the pen tracks
the finger one-to-one, with the window's ends at the screen's edges and no
cursor to walk across first. The tap button (below) is the pen tip, because
Light Gun mode drops the touchpad's own click. Any other MiSTer light gun
arrives the same way. With the row Off, the same touchpad is still a relative
mouse and drives Pointer, which needs no option at all.

## OSD menu

Drawn by the framework from `CONF_STR` in `NDS.sv`; values arrive in the
128-bit `status` word. The menu is written as the DS's own, in the DS's own
wording, and the rows that a DS has and a generic core does not are the ones
this core added:

| Group | Rows |
|---|---|
| **Slot-1 Card** | load `.nds` into the next free slot (F1), **Slot-2 RAM expansion Off / 8 / 16 / 32 MB** (main-bus RAM at 0x09000000 for the games that ask for the pak: the official pak is 8 MB, the unofficial ones 16 and 32 MB, the last from DDR3), save type, **Save save data** (writes the 64 KB save to the SD image), erase, **Boot menu** (also on the pad's Select), **Clear game slots** |
| **Screens** | **Video output HDMI 256x384 / CRT 240p dual / CRT 240p single / CRT 31 kHz**, **Refresh rate Native 59.82 / 59.95 / 60.00**, screen layout **Vertical / Horizontal / Top only / Bottom only** (the DS's own arrangement is the default), rotation 0 / 180, swap screens, aspect, **Backlight Dim / Low / Medium / High / Brightest** (the panel gain the DS's backlight steps map to), **LCD colour** Original / DS LCD / Vivid / Warm / Cool / Grayscale, video filter Off / Soft / Smooth / Sharp, scanlines Off / Soft / Medium / Hard |
| **Sound** | master volume, **Sound output Stereo / Mono / Headphones** (the DS Settings wording), audio filter Off / Warm / Bright / Bass, stereo width Off / Soft / Strong, I²S latency 1 / 2 / 4 frames, SPU sync |
| **Touch & Pad** | stylus cursor Off / D-pad / Left stick / Pointer (USB or Bluetooth mouse, trackpad, pen tablet), **Touchpad stylus Off / Absolute** (a DualShock 4 or DualSense touchpad, or any light gun, in MiSTer's Light Gun mode), stylus tap L2 / R2 / L3 / R3, **Lid close Ignore / L2+R2 / L3+R3**, **Microphone Off / Button / Host device** (Host device samples the board ADC at 48 kHz; the mic has to be wired to the ADC pins), rumble pak, **motion pak Off / On** (slot-2 Motion Pack on the sticks), face + shoulder swaps, pad profile |
| **Firmware** | **ARM7 BIOS HLE / bios7.bin** and **Load ARM7 BIOS** (F3), **ARM9 BIOS HLE / bios9.bin** and **Load ARM9 BIOS** (F4), **Firmware image HLE / firmware.bin** (the row is shown, but status bit `[90]` is ignored; the image comes from F5) and **Load firmware** (F5), **Language English / Japanese / French / German / Italian / Spanish**, **Region Auto / NTSC-U / NTSC-J / PAL**, **RTC source Internal / Host**, **Auto-start Manual / Auto** |
| **System** | core speed 100 / 150 / 200 / Max %, CPU overclock Normal / ARM7 ×2 / ARM7 ×4, **auto overclock On / Off** (per game — see below), frameskip, auto frameskip, rewind buffer, **input replay Off / Record / Play** |
| **Diagnostics** | show FPS, frame graph, bus activity LEDs, log level, **Disable all cheats** |
| **MIDI** | MT-32-pi link, synth MT-32 / SoundFont, SoundFont bank 0-7, MIDI volume 0–100% for the return path, internal demo stream, Pi LCD on screen, LCD size 1x / 2x, corner Top left / Top right / Bottom left / Bottom right |

![OSD menu outline](docs/osd-menu.svg)

The outline is the tree `CONF_STR` builds; the **Slot-2 RAM expansion**
row and the video output modes are the ones this core added. The pages
follow the order above: cartridge first, then picture, sound and input,
then firmware, system and diagnostics, with MIDI last. Related rows sit
together, separated by blank lines. The video output options are short
so the label and value fit the OSD line: `CRT 240p dual` is the side by
side mode.

Five rows there have no hardware behind them, and it is worth saying so
rather than letting a menu imply otherwise: `Show FPS` and `Frame graph`
draw nothing, `Bus activity LEDs` only blinks `LED_USER`, `Rewind
buffer` writes `status[46:45]` and `Aspect ratio` writes `status[12:10]`,
which no module reads (aspect follows the video mode, `VIDEO_ARX` in
`NDS.sv`). They stay because the menu is the OSD's own tree and the
diagnostics rows are the obvious place for those readouts once they
exist; until then they are labels, not switches.

Plus the cheat file load (`F2,.CHT` — parsed by `cheat_engine`, applied as
RAM read patches), soft reset and reset. The full status-bit map is
documented at the top of `NDS.sv`.

The cheat file is picked by hand, and that is the platform's shape rather
than an unfinished part: a secondary file reaches a core on ioctl index 2
only when the user chooses it from the OSD (`F2` opens the dialog filtered
by the `CHT` extension), and `hps_io` has no command for a core to ask Main
to read a path, so a `<rom>.cht` sitting next to the ROM is never sent on
its own. Pairing it automatically is a Main change (send `<rom>.cht` after
the ROM, as it already does for other per-game sidecars); the core side is
ready for it, because the loader takes the text whenever it arrives and the
engine applies it to whatever is running.

### Video output

The **Video output** row chooses what the video path generates: the HDMI
picture the core has always drawn, and three for a CRT.

| Mode | Active | Pixel CE | Line | Frame |
|---|---|---|---|---|
| HDMI 256x384 | 256x384 | /5, 13.406 MHz | 330 x 679 | 59.8277 Hz |
| CRT 240p side by side | 512x240 | /6, 11.171 MHz | 710, 15.734 kHz | 59.8261 Hz |
| CRT 240p single | 256x240 | /10, 6.703 MHz | 426, 15.734 kHz | 59.8261 Hz |
| CRT 31 kHz | 256x384 | /5, 13.406 MHz | 426, 31.468 kHz | 59.8261 Hz |

Those are the numbers `tb_video_timing` measures, not estimates: for each
row it counts the active pixels, the clocks in a frame and the rate that
falls out of them (1,120,380 clocks at 67.027964 MHz is 59.8261 Hz) and
fails on a 0.05 Hz difference.

Every mode runs at the DS's own 59.826 Hz, so the machine keeps its speed
and not just its picture shape. HDMI gets there by choosing frame totals —
the refresh row's 330x679, 344x650 or 331x675. The CRT modes fix their own
totals instead (710x263, 426x263, 426x526), because a 15 kHz standard has
no equivalent choice, which is why the refresh row only applies to HDMI.

**CRT 240p side by side** is the one that keeps both screens: 512 active
pixels in a 710-clock line at 11.171 MHz, each screen at its native 256
pixels wide, with both fetched inside the same line. Nothing is scaled, so
the picture is exactly the two 256x192 screens next to each other.
**CRT 240p single** halves the point rate instead (6.703 MHz) and shows one
screen, chosen by the layout row as before.

The 240p modes put the 192-line picture in the middle of 240 active lines:
24 black lines above, 24 below. 240p cannot show 384 lines at 15.734 kHz
without either breaking the scan rate or scaling the picture, so the core
does neither. Sync widths are 4.7 us in the 240p modes and 3.6 us at
31 kHz, the standard windows at those point rates; the rest of each
blanking interval is line and frame tail.

Aspect (the ARC values sent to the framework) follows the mode: 8:3 side
by side, 4:3 single screen, 2:3 for the stacked HDMI and 31 kHz pictures.

The framework scaler's output width is capped at 2048 columns (was 2304)
by `OHRES(2048)` on the NDS instance; the modes above use at most 512
active columns. The cap is exercised in simulation by
`check_ascal_stage.py --modes plain,gapped --geometry wide1920,wide2048
--stall`, which instantiates ascal with `OHRES(2048)` at 1920 and 2048
active columns, with o_ce every clock or gapped and the frame-buffer stub
holding every fourth burst, and checks an exact-width active line with the
picture at both edges and the output stage still one enabled clock behind;
controls reject a line one tick short or long and a repeated-edge picture.
Hardware is not tested.

### The DS rows that do something

Three of the DS-specific rows are not just labels:

- **Lid close** — holding the chosen chord (L2+R2 by default, L3+R3 the
  alternative) shuts the shell: `input_mapper` reports the hinge closed, which
  is what GBATEK's `EXTKEYIN` bit 7 (`4000136h`, ARM7 only) is for, and
  `screen_composer` blacks the composed frame because both backlights go out on
  a real DS. The chord deliberately avoids Select and Start, which already
  drive the boot menu. The hinge *interrupt* (IRQ 22, NDS7) is raised from the
  hinge edge, so a game that waits on it sees the shell shut; `tb_main_bus`
  proves it fires on close, fires on open, and stays quiet while the lid is
  held still.
- **Touchpad stylus** — the pen follows a controller's touchpad absolutely.
  MiSTer's Light Gun mode (a finger on the pad, then the pad's OSD button)
  normalises the touchpad to -127..+127 edge to edge on
  `joystick_l_analog_0`, and `input_mapper` reads that as column 0..255 and
  row 0..191, extremes at the screen's own corners. The tap button is the pen
  tip. It needs no pressure or tilt channel, because the DS has neither.
- **Language** — the language the DS firmware reports to a game, i.e. the
language its text comes up in. `fw_default` is the synthesised user-settings
block served over SPI, so the row substitutes the language halfword at
`0x64` and the CRC16-CCITT at `0x72` that protects it (both settings copies),
and a game that reads the settings sees the OSD's choice.
- **RTC source** — where the S-35180's counters start. `Host` loads the
calendar the HPS sends once at core start, again after a core reset, and
when the row is switched to it from `Internal`: network time when NTP is
reachable, the RTC board's time when one is fitted. The HPS merges those two
before the core sees them, so they cannot be offered as separate choices.
`Internal` keeps the core's own start date, which is identical on every run
and therefore what TAS material replays against. Either way the counters run
on the core's free-running crystal afterwards, exactly as the chip does, and
a date a game writes through the port survives until the next load.
- **Input replay** — the System page's row records the whole input image
  the machine sees (keys, stylus, microphone and hinge) as one 48-bit word
  per frame in block RAM, about two minutes at 59.83 Hz. Play feeds the log
  back from its first frame at the same rate and returns the live pad when
  it ends. The log survives a core reset, which is how a run is reproduced
  from boot: Record, reset, play; later Play, reset, watch. It stores
  nothing of the machine, so it is the replay half of save states rather
  than a savestate: keep RTC source Internal and the same ROM and save, or
  the run diverges on whatever was seeded from outside it. While the row is
  not Off, a strip along the bottom row of the picture says what the log is
  doing, in decimal from the recorder's own counters: `REC 0123`,
  `FULL8192`, `PLAY0123/8192`, `END 0123/8192`, or `EMPTY` when Play was
  chosen with nothing recorded.
- **Backlight** and **Sound output** — the DS's own panel-brightness and
sound-output settings, driving the same video gain and mix the rows always
did.

### Game-only rows and the per-game overclock

The menu a running cartridge shows is the cartridge's: rows that only mean
something while a game is up carry an `h0` prefix, so the OSD hides them until
`status_menumask` bit 0 (a `.nds` has finished downloading) sets — save type,
save save data, erase save data, CPU overclock, auto overclock and *Disable
all cheats*.
**Boot menu** and **Clear game slots** carry `h1` (bit 1 = at least one slot
holds a game), because they are about staged games rather than the running one.
Nothing is removed from the menu, only hidden while it cannot apply.

**Auto overclock** (status bit 93, written On-first so a fresh core has it on)
makes the overclock a property of the game instead of a setting to remember.
`rtl/cpu/oc_lookup.sv` reads the four-character game code out of the loaded
cart's header (bytes 0x0C..0x0F; `cart_slot` exports it as `slot_code`, taken
from the slot the window is reading) and selects that title's enable pattern
for `cpu_ce`. The lookup is combinational, so it is already right after a boot,
after a core reset, and after the boot menu switches slots — there is no latch
that a reset could clear, and the mode always belongs to the game on screen.

The table inside `oc_lookup` is a tuning reference, not a measurement: a listed
code is a deliberate decision about that title, every unlisted code runs
Normal, and with no cartridge loaded the code reads zero, which is Normal too.
Each entry is one 32-bit compare, so adding a title is one line and no memory.

### Profiles

The config string is now at version `v,2`: the two BIOS loader rows were
added, so a `.CFG` written by an earlier build is dropped and the menu
comes up on its defaults once. (Version `v,1` moved bit 29 from *Firmware*
to *ARM9 BIOS*.)

bits 59:58 are the CPU overclock row, which from this build on really does
something: it selects the enable pattern `cpu_ce` gives the two cores
(Normal is the DS's 2:1, ARM7 ×2 runs the ARM7 at the ARM9's rate, ARM7 ×4
is that 2:1 the other way round). The row was in the menu — and in the
website's spec — before the cores had a clock to gate. Bit 93 is the auto row:
On by default, it hands the pattern choice to the loaded game's reference, and
Off gives the manual row full control again.

The website's OSD Lab mirrors these rows one-for-one (`src/lib/osd-tree.ts`);
the video preview reacts to layout, rotation, backlight and scanlines.

Region policy: **none**. The header's game code is captured for the
diagnostics overlay only — NTSC-U, NTSC-J and PAL carts all boot.

## Milestones

| # | Scope | State | Left |
|---|-------|-------|------|
| M1 | Skeleton, boot, HLE BIOS, main RAM, input + DDR3 cart paths | **complete** | — |
| M2 | 2D engines A/B (text BGs and regular OBJ, both engines' fetches in bursts and the OAM scan pipelined so a line fits its period), VRAM banking, DMA | **complete** | — |
| M3 | GXFIFO → serialised multiplier → triangle setup → flat rasteriser → VRAM write-back → 3D layer composited by engine A; the rest of the 2D renderer (affine BG, bitmap BG modes, affine/bitmap OBJ, mosaic, blending) | **working** | Affine BG, bitmap BG modes, affine/bitmap OBJ, mosaic, blending, fog, edge marking, toon shading, textures, lighting, matrix store/restore, polygon clip, span fill |
| M4 | Sixteen SPU channels (PCM8/PCM16/ADPCM, loops, pan, master volume, 48 kHz mix) and sound capture to RAM (PCM16/PCM8, mixer or channel source, addition, DAD/LEN/CNT); AUXSPI save probe over an emulated EEPROM/FRAM/FLASH chip with the erase row on the chip's SPI erase/write commands; MT-32-pi MIDI and its return mix; timers, IPC, maths, per-CPU IRQ banks, HALT, RTC (including alarm 1/2 and per-minute INT1 `/INT`) and the three-device SPI bus | **working** | NAND saves, cart unlock sequence, FLASH above its 64 KB backed window, RTC selected-frequency and 32 kHz modes |
| M5 | Microphone Off / R3 button / board ADC (LTC2308 at 48 kHz through the touchscreen's AUX channel) and the SPI touchscreen; slot-2 rumble pak (open-bus pattern, pad motors); the lid chord on `EXTKEYIN` | **working** | DS-to-DS wireless |
| M6 | Cheat engine (Action Replay, matching entries walked one per clock), the DS-native menu, profiles, the video/audio filter rows, the input replay log and its status strip | **partial** | Save states, rewind |

What each of those measured, for the record: a 4bpp BG line fetches in 425
clocks and a burst 3D line in 322, the OAM scan went from 820 to 258, and a
two-sprite line lands at 1039 of its 1280-clock period. The OSD menu, all
three refresh modes (59.82 / 59.95 / 60.00 Hz), the system bus fabric, the
cheat engine and the AV filter layer are simulation-verified; the gaps above
are what still needs writing.
