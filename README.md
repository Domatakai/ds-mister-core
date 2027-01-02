# NDS MiSTer Test

A Nintendo DS core for the MiSTer FPGA platform, written in SystemVerilog.
The goal is the full library, every region, at the console's native
59.826 Hz. The core has cycle-timed ARM9 and ARM7 CPUs, both 2D engines, a
3D rasteriser with W-buffer depth and alpha test, sixteen-channel audio,
save support, an on-screen menu and HDMI and CRT video modes.

This repository holds the core in `fpga/` and the companion website and
OSD Lab in `src/`. The website mirrors the core's OSD menu and is the
public menu specification.

## Summary

- `fpga/` - SystemVerilog RTL, Quartus project, benches and test tools.
- `src/` - Vite, React and Convex site with the interactive OSD Lab.
- `public/nds-mister-public.tgz` - clean source archive for release.
- `docs/` - web app development notes and integration notes.
- Core status: M1 and M2 complete; M3, M4 and M5 working; M6 partial.
- Every block called working has a testbench. Gaps are listed in
  `fpga/README.md` and tracked in `src/lib/parity.ts`.

## Current status and snapshot

The documents are the source of truth: `fpga/README.md` for status and
layout, `fpga/AREA.md` for area and timing budgets, and
`fpga/reports/fits.csv` for every recorded fit.

Latest shipped snapshot (2 January 2027, design tree `de555cc49353`):

- Rotation options are 0 and 180 degrees. 90 and 270 are held for the
  later scaler path.
- A registered wrap flag (`o_vacpt_max`) in ascal closes the seed-4
  `o_vacpt_gt` timing path.
- Both seeds pass. Seed 4 uses 4,121 LABs with +0.089 ns setup and
  +0.123 ns on `pll_hdmi`. Seed 2 uses 4,149 LABs with +0.491 ns setup
  and +0.437 ns on `pll_hdmi`.
- Public source archive: 1,243 KB,
  sha256 `8c3711ac...c87c959`.
- Hardware bring-up is still open. Simulation and timing passes do not
  replace a run on a real DE10-Nano.

## Build and test

The core needs Quartus Prime 17.0.x for the MiSTer Cyclone V target and
Python for the tools. The MiSTer framework is already vendored under
`fpga/sys/`.

```bash
cd fpga
quartus_sh --flow compile NDS      # writes output_files/NDS.rbf
python tools/run_benches.py        # full simulation suite
python tools/preflight.py --fast   # guards and the SPU bench
```

On Windows, `fpga\build.bat` runs the compile flow and records the fit.
The release seed rule is in `fpga/README.md`: a tree ships only when it
passes at seed 4 and seed 2, both fits are recorded, and
`area_audit.py --check-shipped` passes.

## Install

The build writes `fpga/output_files/NDS.rbf`. Copy it to
`/media/fat/games/NDS/` on the MiSTer SD card so the core runs from the
`NDS` folder. `bios7.bin` and `bios9.bin` are optional. See
`fpga/README.md` for BIOS and firmware rows. Do not add copyrighted ROM or
BIOS images to this repository.

## Documentation

- `fpga/README.md` - core details, memory map, build, seed policy, controls.
- `fpga/AREA.md` - fit history, timing closure and the shipped build row.
- `fpga/reports/fits.csv` - all measured fits, seeds and timing paths.
- `fpga/docs/osd-menu.svg` - OSD menu map.
- `fpga/docs/real-bios-boot.md` - real BIOS boot notes.
- `docs/web-app.md` - website development and Convex conventions.
- `docs/archil.md` and `docs/omniroute.md` - OSD Lab integrations.

## Website and OSD Lab

The site uses Vite, React, TypeScript, Tailwind and Convex. Use bun.

```bash
bun install
bun run dev
bun run build
npm run gen:parity   # refresh site milestones from fpga/README.md
```

Keep the menu options in `src/lib/osd-tree.ts` and `fpga/NDS.sv` in step.

## Legal

The repository has no licence file yet. Add one before distributing
releases. Nintendo, Nintendo DS and the DS logo are trademarks of
Nintendo Co., Ltd. This project is unaffiliated and ships no copyrighted
ROM images.
