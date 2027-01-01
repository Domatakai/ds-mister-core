# NDS MiSTer Test — core-specific timing constraints.
# All top-level clocks (FPGA_CLK*_50, HPS SPI) and the framework false
# paths are constrained by sys/sys_top.sdc. The core's own 67.027964 MHz clock
# comes out of the `pll` megafunction, so derive_pll_clocks below is what
# constrains it; the DDR3 side stays on CLK_50M, which the framework already
# constrains.
derive_pll_clocks
derive_clock_uncertainty

# core specific constraints
#
# The data cache tag state updates only from an access in S_MW (`acc` is high
# only there), where mem_ea is the captured `ea`. The single-data address sum,
# from the sdt_base/sdt_off registers, is live only in S_MEM, when `acc` is
# low, so its paths into the tag module's sequential logic are state-exclusive.
# The real probe path from the same sum to the core's d_serve/d_way decisions
# stays constrained.
set_false_path -from [get_cells {emu:emu|arm9_core:arm9|sdt_base* emu:emu|arm9_core:arm9|sdt_off* emu:emu|arm9_core:arm9|sdt_sub* emu:emu|arm9_core:arm9|sdt_pre* emu:emu|arm9_core:arm9|sdt_pend*}] \
               -to [get_registers {emu:emu|arm9_core:arm9|arm9_cache_tag:d_cache_tag|*}]

# The instruction-cache maintenance pulse (i_mnt_q) feeds the tag read address
# mux, so it reaches the probe hit output and the S_FETCH read strobe. In the
# same cycle it also clears fetch_go, which forces that strobe to zero whatever
# the hit says, so the path from i_mnt_q into bus_rd cannot propagate.
set_false_path -from [get_cells {emu:emu|arm9_core:arm9|i_mnt_q}] \
               -to [get_registers {emu:emu|arm9_core:arm9|bus_rd}]

