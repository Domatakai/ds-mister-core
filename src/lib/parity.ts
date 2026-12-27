/**
 * Parity and roadmap data for the landing page.
 *
 * The roadmap's states are not typed here: they come from
 * `parity.generated.json`, which `tools/gen-parity.mjs` writes by reading the
 * milestone table in `fpga/README.md`. The core's own document is the source,
 * so the site cannot drift from it -- run `npm run gen:parity` after editing
 * a milestone, and `npm run gen:parity -- --check` to see whether it has.
 *
 * The subsystem rows carry `evidence`: the module or bench in `fpga/` that
 * justifies the badge. `tools/gen-parity.mjs` also checks that every row has
 * one and that every milestone it names exists.
 */

import states from "./parity.generated.json";

export type Mark = "●" | "◐" | "○" | "—";
export type Status = "Complete" | "In progress" | "Next" | "Planned";

export interface ParityRow {
  name: string;
  status: Status;
  /** What in the core backs this badge. */
  evidence: string;
  /** Milestone this subsystem belongs to, if it maps to one. */
  milestone?: string;
}

export interface ParityGroup {
  group: string;
  rows: ParityRow[];
}

export interface Milestone {
  id: string;
  scope: string;
  /** The core's own word: complete, working or partial. */
  state: string;
  /** What the milestone table says is still out. */
  left: string;
}

export const MILESTONES: Record<string, Milestone> = states;

export const PARITY: ParityGroup[] = [
  {
    group: "CPU & bus",
    rows: [
      {
        name: "ARM946E-S + ARM7TDMI interpretation",
        status: "Complete",
        evidence: "rtl/cpu/arm9_core.sv, arm7_core.sv; tb_arm9, tb_arm7",
        milestone: "M1",
      },
      {
        name: "Cycle-approximate bus, DMA & waitstates",
        status: "In progress",
        evidence: "main_bus/mem_arbiter/sdram_ctrl benched; ARM9 TCM and caches are in; burst fill, write burst and DMA edge cases still out",
      },
      {
        name: "Main memory slots & VRAM bank mapping",
        status: "Complete",
        evidence: "cart_slot.sv, vram_arbiter.sv; tb_cart_slot, tb_vram_arbiter",
        milestone: "M2",
      },
    ],
  },
  {
    group: "Graphics",
    rows: [
      {
        name: "2D engines A/B — text, affine, extended",
        status: "In progress",
        evidence: "renderer_2d.sv draws text BGs and regular OBJ (M2, complete); affine BG, bitmap BG modes, affine/bitmap OBJ, mosaic and blending are M3 gaps",
      },
      {
        name: "3D geometry + rasterizer, toon & fog",
        status: "In progress",
        evidence: "raster_engine.sv: flat RGB555 with W-buffer depth test, frame clear and alpha test (POLYGON_ATTR alpha latched at BEGIN_VTXS, tested against write-only ALPHA_TEST_REF when DISP3DCNT bit 2 is set; alpha 0 is wireframe at fixed alpha 31 with the GBATEK/melonDS span-edge rule: triangle top/bottom rows full, other span ends one pixel on Y-major and ceil(|dx|/|dy|) on X-major edges, screen-clipped rows not top/bottom; main_bus owns DISP3DCNT bits 0-14, bits 12-13 sticky cleared on write 1, bit 13 on geometry RAM overflow, bit 14 writable, bit 0 d3d_layer_en); fog, edge marking, toon, textures, lighting, matrix store/restore, polygon clip and span fill not modelled",
        milestone: "M3",
      },
      {
        name: "Capture unit, blending, mosaic",
        status: "In progress",
        evidence: "engine_a.sv/renderer_2d.sv: 2D capture, affine BGs, OBJ windows, mosaic and blending remain M3 gaps",
      },
      {
        name: "Locked frame pacing, no dropped frames",
        status: "Complete",
        evidence: "tb_video_timing; the frameskip rows exist but are not wired (NDS.sv `_unused`)",
      },
      {
        name: "Rotation, screen swap, per-game aspect",
        status: "Complete",
        evidence: "screen_composer.sv; tb_composer. Layout, rotation and swap are wired; the Aspect ratio row (status[12:10]) is unwired and aspect follows the video mode",
      },
    ],
  },
  {
    group: "Audio & input",
    rows: [
      {
        name: "SPU — ADPCM & PCM, 16 channels",
        status: "In progress",
        evidence: "spu.sv, tb_spu; capture units clocked by channel 1/3 TMR write PCM16/PCM8 to RAM (mixer or channel source, addition), DAD readable and LEN write-only, unused 0x50A..0x50F read zero; 16-byte FIFO per unit flushed as 4-byte words over two halfword bus writes, channel path 16.8 fractional, mixer clamp 20.8, PCM8 exact rounding, FIFO-full ticks dropped; capture events need SOUNDCNT bit 15; tb_spu covers PCM16/PCM8, negative fractional PCM8 rounding, FIFO-full flush, both units, channel source, repeat wrapping and the master-enable gate",
        milestone: "M4",
      },
      {
        name: "Touch, lid, keypad, rumble pak",
        status: "Complete",
        evidence: "input_mapper.sv; tb_input_mapper (KEYINPUT, swaps, lid chord), tb_main_bus (EXTKEYIN hinge, hinge IRQ 22, rumble latch)",
        milestone: "M5",
      },
      {
        name: "Microphone capture",
        status: "In progress",
        evidence: "input_mapper.sv Off / R3 / board ADC; tb_input_mapper, tb_mic_adc (LTC2308 at 48 kHz). No HPS audio capture on the platform",
        milestone: "M5",
      },
    ],
  },
  {
    group: "Media & saves",
    rows: [
      {
        name: "Region-free boot — NTSC-U, NTSC-J, PAL carts",
        status: "Complete",
        evidence: "cart_slot.sv is region-free; tb_cart_slot, tb_boot_menu",
        milestone: "M1",
      },
      {
        name: "Save types — EEPROM, FLASH, FRAM, NAND",
        status: "In progress",
        evidence: "tb_save_probe classifies EEPROM 0.5K/8K/512K/128K, FLASH 256K/512K/1M/8M and FRAM 8K/32K, and maps every OSD save-type option index through save_type_map; NAND answers open bus and reports no chip (not modelled), so the OSD row seeds it; tb_flash_save covers the 64 KB window; the erase row uses the chip's SPI commands (FLASH WREN + chip erase, EEPROM page WR FFh with WIP waits, FRAM one streaming WR FFh; tb_cart_slot checks the 64 KB FLASH/EEPROM 128K windows, EEPROM 0.5K/8K boundaries and FRAM 8K/32K streams); the SD save image loads on mount and writes back on the Save save data row (tb_save_file, tb_cart_slot); FLASH above the 64 KB window is an M4 gap",
        milestone: "M4",
      },
      {
        name: "Slot-2 — GBA carts, DLDI, RTC",
        status: "Planned",
        evidence: "Only RAM paks, rumble and the motion pak decode; no GBA cart path",
      },
      {
        name: "HLE BIOS and user-supplied BIOS boot",
        status: "In progress",
        evidence: "swi_hle.sv is nine calls (11h/14h only; 12h/15h ReadByCallback fall through); F3/F4 load 16 KB BIOS images into rtl/bus/bios_rom.sv and boot from the reset vectors with HLE bypassed; F5 loads the 256 KB firmware read-only into DDR3; status bits [28]/[29] are wired (bit [90] is ignored; the image loads through F5) and hardware validation is still out",
        milestone: "M1",
      },
      {
        name: "Save states to SD card",
        status: "Planned",
        evidence: "No save-state hardware or row exists; the OSD's Rewind buffer row (status[46:45]) is unwired",
        milestone: "M6",
      },
    ],
  },
  {
    group: "Network & tools",
    rows: [
      {
        name: "Local DS-to-DS wireless play",
        status: "Planned",
        evidence: "Nothing in rtl/ touches RF",
        milestone: "M5",
      },
      {
        name: "Cheat engine with per-game lists",
        status: "Complete",
        evidence: "cheat_engine.sv (GBATEK table, 32 codes, matching entries walked one per clock); tb_cheat_engine; F2 .CHT load, per-game pairing is a Main change",
        milestone: "M6",
      },
      {
        name: "Soft reset & sleep handling",
        status: "Complete",
        evidence: "HALTCNT halt in both cores, soft reset is the OSD T[127] trigger, lid chord drives EXTKEYIN and blacks the screens; no full sleep state machine",
      },
    ],
  },
];

/** The core's word for a milestone, as the site shows it. */
export function statusOf(id: string): Status {
  const m = MILESTONES[id];
  if (!m) return "Planned";
  if (m.state === "complete") return "Complete";
  return "In progress";
}

const ROADMAP_COPY: [string, string, string][] = [
  ["M1", "Skeleton & boot", "ARM7/ARM9, IPC, HLE BIOS, main RAM, region-free boot from SD."],
  ["M2", "2D pipeline", "Text-mode engines A/B, VRAM banking, DMA, HDMI output with rotation."],
  [
    "M3",
    "3D pipeline",
    "GXFIFO, serialised multiplier, flat rasterizer, VRAM write-back, 3D layer over engine A.",
  ],
  ["M4", "Sound, saves & cartridge", "Sixteen SPU channels, AUXSPI save probe, MT-32-pi MIDI, timers, IPC, RTC, SPI."],
  [
    "M5",
    "Sensors",
    "Microphone Off / R3 / board ADC at 48 kHz, SPI touchscreen, slot-2 rumble pak and the lid chord; wireless still out.",
  ],
  [
    "M6",
    "Front end",
    "Cheat engine, the DS-native menu, profiles, filters and the input replay log; save states and rewind still out.",
  ],
];

export const ROADMAP: [string, string, string, Status][] = ROADMAP_COPY.map(
  ([id, title, copy]) => [id, title, copy, statusOf(id)],
);
