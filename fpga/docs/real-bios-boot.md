# Real BIOS boot — implementation plan

Goal: boot both CPUs from user-supplied BIOS images and a firmware image,
with the HLE SWI engine off for a real-BIOS boot. HLE boot stays the default
fallback while an image is absent.

## Status

Phases 1-5 are in the RTL: the BIOS ROM block, the F3 / F4 loaders, the
per-CPU bus decode, the reset-vector start and the HLE bypass, the 256 KB
firmware flash image in spare DDR3 and its SPI read path (F5), and the
OSD rows. Status bits `[28]` (ARM7 BIOS) and `[29]` (ARM9 BIOS) are
wired; the `[90]` Firmware row is shown but its bit is ignored, because
the image loads through F5. Real-BIOS boot is not yet validated on
hardware, so HLE boot stays the default while either BIOS image is
absent. In simulation `tb_bios_boot` checks the top-level reset vectors
and the HLE bypass, `tb_spi` checks the firmware storage against a DDR3
model, and `tb_ddr_arb` checks the firmware requester. The BIOS ROM maps
to 32 M10K blocks (262,144 block memory bits). With the firmware flash
block the current fitted tree (`b77ee3b33dbf`) uses 4,130 of 4,191 LABs
at seed 4 (61 free; 37,459 ALMs, 37,445 registers, 4,060,828-byte rbf,
`emu` setup +0.504 ns, `pll_hdmi` +0.418 ns) and 4,136 LABs at seed 2
(55 free; 37,487 ALMs, 37,320 registers, 4,049,308 bytes, `emu` setup
+0.734 ns, `pll_hdmi` +0.751 ns). `AREA.md` and `reports/fits.csv` record
the rows `nds-vacfix-s4` and `nds-vacfix-s2`.

## Implemented so far (Phases 1-5)

- `rtl/bus/bios_rom.sv` stores a 16 KB ARM7 image and a 16 KB ARM9 image
  (the ARM9 dump may be 4 KB or 16 KB; the ARM7 dump must be 16 KB).
  Completion flags clear on reset and on a new image's first word, and set
  when the last accepted word lands. Reads are registered.
- `NDS.sv` rows `P5F3,BIN,Load ARM7 BIOS;`, `P5F4,BIN,Load ARM9 BIOS;`
  and `P5F5,BIN,Load firmware;` are the F3 / F4 / F5 loaders; the menu
  version is `v,2`. The two BIOS *Firmware* rows (`[28]` ARM7, `[29]`
  ARM9) must both select the `.bin` options and both images must complete
  for `bios_boot`; `[90]` is ignored (the image loads through F5).
- `main_bus.sv` decodes BIOS per CPU: ARM7 at `0x00000000..0x00003FFF`,
  ARM9 at `0xFFFF0000..0xFFFF3FFF`. The other CPU's window reads 0, writes
  are ignored, and an absent image keeps the NOP fill for HLE boot. ARM9
  low memory stays on the ITCM path and is not decoded as BIOS.
- With `bios_boot`, both CPUs leave reset even with no cart, start at
  ARM7 `0x00000000` / ARM9 `0xFFFF0000` with SP 0, and the HLE bank is
  bypassed: `hle_done = 1`, `hle_handled = 0` so an `SWI` vectors to
  `0x00000008` (ARM7) or `vbase + 8` (ARM9). Entering real-BIOS mode gets
  a frame-boundary reset so the new PC/SP is latched cleanly.
- `rtl/bus/fw_flash.sv` stores the 256 KB firmware image (F5) in spare
  DDR3 at lines `0x240_0000..0x240_7FFF`, past the four cart slots and the
  32 MB pak. Four WIDE=1 words make a line; `dl_wait` pauses the HPS while
  DDR3 takes it. `fw_ok` clears on reset and on a new image's first word,
  and rises after the last line is written. A one-line cache serves SPI
  reads.
- `spi.sv` reads the 512-byte shadow first, then the loaded image, then
  `fw_default` when no image is loaded; with no image, reads outside the
  two settings blocks stay `FFh`. A read that waits for the image holds the
  busy bit until the byte arrives. Writes stay volatile: uploading a changed
  image back to the HPS is not built.
- `tb_main_bus` checks the loader, short images, per-CPU windows, ignored
  writes and reset clearing for both ROMs. `tb_bios_boot` drives the real
  `NDS.sv` top: F3/F4 image loads, both-rows/both-images gating, boot from
  the reset vectors without a cart, and SWI vectoring with the HLE bank
  bypassed. `tb_spi` drives `nds_spi` and `fw_flash` with a behavioural
  DDR3 model: a short image leaves `fw_ok` clear, a full 256 KB image
  serves header, firmware code and settings bytes, the image lands past the
  cart and pak lines, shadow bytes beat the image, program/erase shadows
  the image, and a new image start clears `fw_ok`. `tb_ddr_arb` checks
  the third requester beside the cart and pak: ack routing, the write
  path, busy while waiting, all three getting a turn, and no starvation
  behind a cart burst. `tb_nds_top` still builds the top level with the
  new wiring.
- Area: `bios_rom` uses 32 M10K blocks (four 4096 x 16 arrays, 8 M10K
  each), 19 ALUTs and 2 flag registers. Against the DMA fix tree
  `7d0b9b9db743`, the phase-1 mapping added 262,144 block memory bits, 65
  ALUTs and 8 registers, and the phase-1 seed 4 fit added 32 RAM blocks, 5
  LABs and 139 ALMs. The first map failed with `Error (276003)` while the
  four arrays were left as registers; one registered read per image pair
  lets Quartus infer them. The `fw_flash` block is in the current fitted
  tree (`b77ee3b33dbf`).

## Target behaviour (hardware reference)

- ARM7 BIOS: 16 KB at `0x00000000`, ARM7 only, no mirror; reset vector
  `0x00000000`. GBATEK DS Memory Maps.
- ARM9 BIOS: 32 KB window at `0xFFFF0000`, ARM9 only, of which only about
  3 KB is used; reset vector `0xFFFF0000`. ARM9 low memory is ITCM, not the
  ARM7 BIOS.
- Firmware: 256 KB serial flash, header at `0x00000..0x001FF`, wifi and
  access-point data, user settings at `0x3FE00`/`0x3FF00`. The BIOS reads
  it, loads its code into main RAM, then boots the cart.
- Both BIOSes set up RAM, the firmware handshake and the post-boot register
  state, then jump to the cart header entries.

## Phase 0 — image delivery contract

- Decide how images reach the core. The current option rows only change
  status bits; they do not request a file. Add explicit loaders such as
  `F3,BIN,Load ARM7 BIOS;`, `F4,BIN,Load ARM9 BIOS;` and
  `F5,BIN,Load firmware;`, or confirm on hardware that MiSTer Main sends
  the named files for the existing rows. F-rows are the documented path in
  this repo (F1 and F2 already work).
- Accepted sizes: ARM7 BIOS 16 KB, ARM9 BIOS 4 KB or 16 KB (copy the bytes
  into the window), firmware 256 KB. On a short or bad image, keep the HLE
  fallback and mark the row.
- Bump the config version `v,1` to `v,2`, and mirror any row change in
  `src/lib/osd-tree.ts` and the README menu table.
- Use synthetic stubs in benches and tests. No BIOS or firmware dumps in
  the repository.

## Phase 1 — BIOS ROM block and loader

- New `rtl/bus/bios_rom.sv`, added to `files.qip`:
  - storage: 16 KB for ARM7 and 16 KB for ARM9 (covers the 4 KB ARM9 dump);
    extend the ARM9 map to the full 32 KB window only if a larger dump needs
    it.
  - load path: `ioctl` writes keyed by the loader index; clear the loaded
    flag on reset; set it when the expected byte count arrives.
  - read path: one 32-bit word read per request, selected by CPU, with a
    registered output to match the `main_bus` private-region timing.
  - outputs: `bios7_ok` and `bios9_ok` flags, plus a boot-active signal.
- Measure the block RAM cost (16 KB + 16 KB is roughly 26 M10K blocks on
  Cyclone V) and record the fit in `AREA.md` / `reports/fits.csv` before
  wiring the rest. Keep the HLE path active whenever the image is absent.

## Phase 2 — per-CPU BIOS decode in `main_bus`

- Replace the constant NOP for `is_bios` with `bios_rom` data:
  - ARM7 master: `0x00000000..0x00003FFF` returns the ARM7 image.
  - ARM9 master: `0xFFFF0000..0xFFFF7FFF` returns the ARM9 image.
  - ARM9 low addresses stay on the TCM path; do not decode them as BIOS.
  - Not-loaded images keep the current NOP fallback.
  - Writes to BIOS are ignored (read-only ROM).
- The private-region path answers in one cycle rather than two 16-bit bus
  beats. Accept that for first boot and measure it later; add waitstates
  only if the BIOS timing depends on them.
- Tests: extend `tb_main_bus` for CPU-qualified reads and guards; add
  `tb_bios_rom` for load, size check, reset and readout.

## Phase 3 — reset path, vectors and HLE bypass

- Mux the CPU boot inputs in `NDS.sv`:
  - `bios7_ok`: ARM7 `boot_pc = 32'h00000000`, `boot_sp = 32'd0`.
  - `bios9_ok`: ARM9 `boot_pc = 32'hFFFF0000`, `boot_sp = 32'd0`.
  - otherwise: current slot entry and firmware stack pointer.
- Release both CPUs when a real BIOS is active, even with no cart staged
  (`arm7_reset = reset | (~bios_boot & ~cart_present)` and the same for
  ARM9). Start strict: both BIOS images are needed for real-BIOS boot; any
  missing image keeps the HLE path.
- Disable the SWI HLE per CPU while its real BIOS owns the core: gate
  `c9_go` / `c7_go` to 0 and force `hle_done = 1`, `hle_handled = 0` so the
  instruction takes the normal exception entry (SVC bank, link register,
  `pc <= vbase + 8` on ARM9 or `0x00000008` on ARM7).
- Check the reset state the BIOS expects: ARM7 SVC with I/F set and ARM
  state; ARM9 CP15 control `0x00012078`, ID `0x41059461`, cache type
  `0x0F0D2112`, TCM and cache registers; POSTFLG `0x04000300`.
- Tests: add an HLE-off SWI vector check to `tb_arm9` and `tb_arm7`; add
  `tb_bios_boot` with hand-assembled stub BIOSes (set SP, write a marker,
  call SWI 09h Div, return through a vector handler) for both CPUs.
- Risk to check early: the ARM9 data-abort vector is not entered from
  anywhere yet. Find out whether a real BIOS boot takes a data abort.

## Phase 4 — firmware flash image

- The real BIOS reads the 256 KB flash across its whole map: header
  (`0x00000..0x001FF`, with part addresses and CRCs), wifi data, firmware
  code and user settings at `0x3FE00`/`0x3FF00`.
- Store a loaded `firmware.bin` in spare DDR3 (the cart slots use
  4 x 64 MB and the pak up to 32 MB of 1 GB). Add a read path from that
  region into `spi.sv` for `0x00000..0x3FFFF`.
- Keep the 512-byte BRAM write shadow for settings writes. Reads check the
  shadow first, then the firmware image, then `fw_default` when no image is
  loaded.
- Writes stay volatile: uploading a changed firmware image back to the HPS
  is not built. Document that limit.
- Tests: extend `tb_spi` for header bytes, image reads, settings writes and
  fallback. No real firmware image in the repository.

## Phase 5 — integration and acceptance

- Status bits `[28]` (ARM7 BIOS) and `[29]` (ARM9 BIOS) are wired and
  select the real images; `[90]` is ignored, because the firmware
  image is the F5 load and needs no row bit. `CONF_STR` wording, the OSD
  Lab tree, the README status list, OSD table and bring-up checklist, and
  the evidence line for the "HLE BIOS and user-supplied BIOS boot" row in
  `src/lib/parity.ts` are updated; `node tools/gen-parity.mjs --check`
  passes.
- The new benches are in the simulation section of the README so
  `tools/run_benches.py` picks them up; `python tools/preflight.py --fast`
  passes.
- Hardware acceptance remains open:
  1. Without images selected, HLE boot is unchanged (existing checks pass).
  2. With both BIOS images and firmware, no cart: both CPUs run from the
     BIOS vectors, no SWI traps to HLE, BIOS health/settings screen shows.
  3. Load a game slot and reset: BIOS boots the cart through its entry
     point to the first frame; compare with the HLE path.
  4. Language and settings writes from BIOS read back through SPI.
  5. Boot time and fit numbers are recorded in README and `AREA.md`.
- Rollback: since any missing image keeps HLE boot, a bad image cannot
  break boot.

## Open questions and risks

- File delivery is resolved: the F3/F4/F5 loaders carry the images; the
  remaining validation is on hardware.
- Firmware validation: the real BIOS checks header CRCs and may reject a
  modified settings block.
- DDR3 arbitration for firmware reads under SPI bit timing: this is
  checked only against a behavioural DDR3 model, not on hardware.
- BIOS read timing and protection if a title or the BIOS depends on them.
- Area: the current fitted tree (`b77ee3b33dbf`) uses 4,130 of 4,191
  LABs at seed 4 (61 free) and 4,136 at seed 2 (55 free), with 37,459 /
  37,487 ALMs, 37,445 / 37,320 registers and a 4,060,828 / 4,049,308-byte
  rbf. `emu` setup closes at both (+0.504 ns at seed 4, +0.734 ns at
  seed 2) and `pll_hdmi` closes at both (+0.418 ns and +0.751 ns). The
  margin is thin; a later change needs a cut or a reduced build.
- Copyright: dumps are user-supplied and stay out of the repository.
