//============================================================================
// NDS MiSTer Test — split DMA banks + display IRQ integration
//
//   iverilog -g2012 -o /tmp/tb_dma_display tb/tb_dma_display.sv \
//            rtl/bus/main_bus.sv rtl/bus/dma_engine.sv \
//            rtl/mem/mem_arbiter.sv rtl/cart/cheat_engine.sv \
//            rtl/audio/midi_port.sv rtl/bus/ipc.sv rtl/bus/nds_timers.sv \
//            rtl/bus/math_unit.sv rtl/bus/sys_io.sv rtl/bus/nds_rtc.sv \
//            rtl/bus/spi.sv rtl/bus/fw_default.sv && \
//   vvp /tmp/tb_dma_display
//
// Uses the real main_bus, sys_io and two dma_engine instances. WRAMCNT mode
// 1 gives each CPU its own 16 KB half of shared WRAM, so the two DMA engines
// copy different data through the same physical addresses without aliasing.
// Checks:
//   - NDS9 and NDS7 DMA register banks read back independently
//   - both engines complete immediate 32-bit copies into their CPU's WRAM
//   - completion IRQs land in the matching CPU's IF.8 and IRQ line
//   - display VBlank, HBlank and VCount-match IRQs reach the selected CPU
//============================================================================
`timescale 1ns / 1ps

module tb_dma_display;

reg clk = 0;
always #5 clk = ~clk;

reg reset = 1;
reg ce7 = 0;
always @(posedge clk) ce7 <= ~ce7;

reg line_tick = 0;
reg hblank_level = 0;

// ---- CPU masters
reg [31:0] m9_addr = 0, m9_wdata = 0;
reg  [3:0] m9_be = 0;
reg        m9_rd = 0, m9_wr = 0;
wire       m9_ready;
wire [31:0] m9_rdata;

reg [31:0] m7_addr = 0, m7_wdata = 0;
reg  [3:0] m7_be = 0;
reg        m7_rd = 0, m7_wr = 0;
wire       m7_ready;
wire [31:0] m7_rdata;

// ---- DMA engines
wire        dma9_reg_we, dma7_reg_we;
wire  [7:0] dma9_reg_addr, dma9_reg_rd_addr;
wire  [7:0] dma7_reg_addr, dma7_reg_rd_addr;
wire [15:0] dma9_reg_data, dma9_reg_rdata;
wire [15:0] dma7_reg_data, dma7_reg_rdata;
wire [31:0] dma9_addr, dma9_wdata, dma9_rdata;
wire [31:0] dma7_addr, dma7_wdata, dma7_rdata;
wire  [3:0] dma9_be, dma9_irq;
wire  [3:0] dma7_be, dma7_irq;
wire        dma9_rd, dma9_wr, dma9_ready;
wire        dma7_rd, dma7_wr, dma7_ready;

wire        irq9_cpu, irq7_cpu;
wire        vblank_t, hblank_t;

main_bus dut (
	.clk(clk), .reset(reset),
	.ce7(ce7), .line_tick(line_tick), .hblank_level(hblank_level),
	.ram_exp(2'd0), .rumble_pak(1'b0), .rumble_lvl(),
	.motion_pak(1'b0), .stick_l(16'd0), .stick_r(16'd0),
	.ds_keys(12'hFFF), .lang(3'd0), .rtc_host(56'd0),
	.rtc_load(1'b0), .hinge_closed(1'b0),
	.touch_x(9'd0), .touch_y(8'd0), .touch_down(1'b0),
	.mic_in(12'h400),
	.bios7_wr(1'b0), .bios9_wr(1'b0),
	.bios_dl_addr(16'd0), .bios_dl_data(16'd0),
	.bios7_ok(), .bios9_ok(),
	.fw_img_ok(1'b0), .fw_img_addr(), .fw_img_data(8'd0),
	.fw_img_valid(1'b0), .fw_img_req(),
	.m9_addr(m9_addr), .m9_wdata(m9_wdata), .m9_be(m9_be),
	.m9_rd(m9_rd), .m9_wr(m9_wr), .m9_ready(m9_ready),
	.m9_rdata(m9_rdata),
	.snoop_wr(), .snoop_addr(),
	.m7_addr(m7_addr), .m7_wdata(m7_wdata), .m7_be(m7_be),
	.m7_rd(m7_rd), .m7_wr(m7_wr), .m7_ready(m7_ready),
	.m7_rdata(m7_rdata),
	.cart_req(), .cart_addr(), .cart_valid(1'b0), .cart_rdata(16'd0),
	.ram_req(), .ram_wr(), .ram_addr(), .ram_wdata(), .ram_be(),
	.ram_done(1'b0), .ram_rdata(16'd0),
	.exp_ddr_sel(), .exp_ddr_hw(),
	.vramcnt_we(), .vramcnt_addr(), .vramcnt_data(),
	.vram_req(), .vram_wr(), .vram_addr(), .vram_wdata(),
	.vram_valid(1'b0), .vram_rdata(16'd0),
	.dma9_reg_we(dma9_reg_we), .dma9_reg_addr(dma9_reg_addr),
	.dma9_reg_data(dma9_reg_data),
	.dma9_reg_rd_addr(dma9_reg_rd_addr),
	.dma9_reg_rdata(dma9_reg_rdata),
	.d9_addr(dma9_addr), .d9_wdata(dma9_wdata), .d9_be(dma9_be),
	.d9_rd(dma9_rd), .d9_wr(dma9_wr), .d9_ready(dma9_ready),
	.d9_rdata(dma9_rdata), .dma9_irq(dma9_irq),
	.dma7_reg_we(dma7_reg_we), .dma7_reg_addr(dma7_reg_addr),
	.dma7_reg_data(dma7_reg_data),
	.dma7_reg_rd_addr(dma7_reg_rd_addr),
	.dma7_reg_rdata(dma7_reg_rdata),
	.d7_addr(dma7_addr), .d7_wdata(dma7_wdata), .d7_be(dma7_be),
	.d7_rd(dma7_rd), .d7_wr(dma7_wr), .d7_ready(dma7_ready),
	.d7_rdata(dma7_rdata), .dma7_irq(dma7_irq),
	.ea_we(), .ea_addr(), .ea_data(), .eb_we(),
	.gx_we(), .gx_addr(), .gx_data(), .gx_rdata(32'h0100_0000),
	.d3d_overflow(1'b0),
	.pal_ra_a(10'd0), .pal_rd_a(), .pal_ra_b(10'd0), .pal_rd_b(),
	.oam_ra_a(10'd0), .oam_rd_a(), .oam_ra_b(10'd0), .oam_rd_b(),
	.cheat_chk_en(), .cheat_chk_addr(), .cheat_chk_word(),
	.cheat_patch(16'd0), .cheat_patch_hi_en(1'b0),
	.cheat_patch_hi(16'd0), .cheat_hit(1'b0), .cheat_ready(1'b1),
	.midi_wr(), .midi_rd(), .midi_addr(), .midi_wdata(),
	.midi_rdata(16'd0),
	.spu_acc(), .spu_we(), .spu_addr(), .spu_wdata(),
	.spu_rdata(16'd0),
	.dispcnt_a(), .dispcnt_b(), .vblank_t(vblank_t),
	.hblank_t(hblank_t),
	.irq_master_enable(), .irq_enable(), .irq_flags(),
	.irq9_cpu(irq9_cpu), .irq7_cpu(irq7_cpu), .arm7_halt()
);

dma_engine dma9 (
	.clk(clk), .reset(reset), .ce(1'b1),
	.reg_we(dma9_reg_we), .reg_addr(dma9_reg_addr),
	.reg_data(dma9_reg_data), .reg_rd_addr(dma9_reg_rd_addr),
	.reg_rdata(dma9_reg_rdata),
	.d_addr(dma9_addr), .d_wdata(dma9_wdata), .d_be(dma9_be),
	.d_rd(dma9_rd), .d_wr(dma9_wr), .d_ready(dma9_ready),
	.d_rdata(dma9_rdata),
	.vblank(vblank_t), .hblank(hblank_t),
	.irq_set(dma9_irq)
);

dma_engine dma7 (
	.clk(clk), .reset(reset), .ce(ce7),
	.reg_we(dma7_reg_we), .reg_addr(dma7_reg_addr),
	.reg_data(dma7_reg_data), .reg_rd_addr(dma7_reg_rd_addr),
	.reg_rdata(dma7_reg_rdata),
	.d_addr(dma7_addr), .d_wdata(dma7_wdata), .d_be(dma7_be),
	.d_rd(dma7_rd), .d_wr(dma7_wr), .d_ready(dma7_ready),
	.d_rdata(dma7_rdata),
	.vblank(vblank_t), .hblank(hblank_t),
	.irq_set(dma7_irq)
);

//------------------------------------------------------------------
// helpers
//------------------------------------------------------------------
integer errors = 0;
task check;
	input [8*52:1] name;
	input cond;
	begin
		if (cond !== 1'b1) begin
			$display("FAIL %0s", name);
			errors = errors + 1;
		end else
			$display("ok   %0s", name);
	end
endtask

task m9_write;
	input [31:0] a;
	input [31:0] d;
	input  [3:0] be;
	begin
		@(posedge clk);
		m9_addr <= a; m9_wdata <= d; m9_be <= be;
		m9_wr <= 1; m9_rd <= 0;
		@(posedge clk);
		while (!m9_ready) @(posedge clk);
		m9_wr <= 0;
		@(posedge clk);
	end
endtask

task m9_read;
	input  [31:0] a;
	output [31:0] d;
	begin
		@(posedge clk);
		m9_addr <= a; m9_be <= 4'hF;
		m9_rd <= 1; m9_wr <= 0;
		@(posedge clk);
		while (!m9_ready) @(posedge clk);
		d = m9_rdata;
		m9_rd <= 0;
		@(posedge clk);
	end
endtask

task m7_write;
	input [31:0] a;
	input [31:0] d;
	input  [3:0] be;
	begin
		@(posedge clk);
		m7_addr <= a; m7_wdata <= d; m7_be <= be;
		m7_wr <= 1; m7_rd <= 0;
		@(posedge clk);
		while (!m7_ready) @(posedge clk);
		m7_wr <= 0;
		@(posedge clk);
	end
endtask

task m7_read;
	input  [31:0] a;
	output [31:0] d;
	begin
		@(posedge clk);
		m7_addr <= a; m7_be <= 4'hF;
		m7_rd <= 1; m7_wr <= 0;
		@(posedge clk);
		while (!m7_ready) @(posedge clk);
		d = m7_rdata;
		m7_rd <= 0;
		@(posedge clk);
	end
endtask

task m9_wr16;
	input [31:0] a;
	input [15:0] d;
	begin m9_write(a, {16'd0, d}, 4'b0011); end
endtask

task m7_wr16;
	input [31:0] a;
	input [15:0] d;
	begin m7_write(a, {16'd0, d}, 4'b0011); end
endtask

task m9_rd16;
	input  [31:0] a;
	output [15:0] d;
	reg [31:0] tmp;
	begin m9_read(a, tmp); d = tmp[15:0]; end
endtask

task m7_rd16;
	input  [31:0] a;
	output [15:0] d;
	reg [31:0] tmp;
	begin m7_read(a, tmp); d = tmp[15:0]; end
endtask

task line_pulse;
	begin
		@(negedge clk); line_tick = 1'b1;
		@(negedge clk); line_tick = 1'b0;
	end
endtask

task hblank_pulse;
	begin
		@(negedge clk); hblank_level = 1'b1;
		@(negedge clk); hblank_level = 1'b0;
	end
endtask

integer i;
reg [31:0] r32;
reg [15:0] r16, r16b;

initial begin
	repeat (5) @(posedge clk);
	reset = 0;
	repeat (2) @(posedge clk);

	// WRAMCNT mode 1: ARM9 gets the second 16 KB, ARM7 the first 16 KB.
	m9_wr16(32'h0400_0247, 16'h0001);

	// ARM9 copy: 0x03000000 -> 0x03000020, two 32-bit words
	m9_write(32'h0300_0000, 32'h1122_3344, 4'hF);
	m9_write(32'h0300_0004, 32'h5566_7788, 4'hF);
	m9_write(32'h0300_0020, 32'h0000_0000, 4'hF);
	m9_write(32'h0300_0024, 32'h0000_0000, 4'hF);
	m9_write(32'h0300_0030, 32'h0000_0000, 4'hF);
	m9_write(32'h0300_0034, 32'h0000_0000, 4'hF);

	// ARM7 copy: 0x03000010 -> 0x03000030, different data
	m7_write(32'h0300_0010, 32'hA1B2_C3D4, 4'hF);
	m7_write(32'h0300_0014, 32'hE5F6_0718, 4'hF);
	m7_write(32'h0300_0020, 32'h0000_0000, 4'hF);
	m7_write(32'h0300_0024, 32'h0000_0000, 4'hF);
	m7_write(32'h0300_0030, 32'h0000_0000, 4'hF);
	m7_write(32'h0300_0034, 32'h0000_0000, 4'hF);

	// NDS9 DMA0 registers (0x040000B0..BA)
	m9_wr16(32'h0400_00B0, 16'h0000); // SAD lo
	m9_wr16(32'h0400_00B2, 16'h0300); // SAD hi
	m9_wr16(32'h0400_00B4, 16'h0020); // DAD lo
	m9_wr16(32'h0400_00B6, 16'h0300); // DAD hi
	m9_wr16(32'h0400_00B8, 16'h0002); // CNT_L = 2 words

	// NDS7 DMA0 registers: same addresses, separate bank
	m7_wr16(32'h0400_00B0, 16'h0010); // SAD lo
	m7_wr16(32'h0400_00B2, 16'h0300); // SAD hi
	m7_wr16(32'h0400_00B4, 16'h0030); // DAD lo
	m7_wr16(32'h0400_00B6, 16'h0300); // DAD hi
	m7_wr16(32'h0400_00B8, 16'h0002); // CNT_L = 2 words

	m9_rd16(32'h0400_00B0, r16);
	m7_rd16(32'h0400_00B0, r16b);
	check("NDS9 and NDS7 SAD banks are separate",
	      r16 === 16'h0000 && r16b === 16'h0010);
	m9_rd16(32'h0400_00B4, r16);
	m7_rd16(32'h0400_00B4, r16b);
	check("NDS9 and NDS7 DAD banks are separate",
	      r16 === 16'h0020 && r16b === 16'h0030);
	m9_rd16(32'h0400_00B8, r16);
	m7_rd16(32'h0400_00B8, r16b);
	check("NDS9 and NDS7 CNT_L banks agree on length",
	      r16 === 16'h0002 && r16b === 16'h0002);

	// Completion IRQ enables: IE bit 8 + IME on both CPUs.
	m9_write(32'h0400_0210, 32'h0000_0100, 4'b0011);
	m9_write(32'h0400_0208, 32'h0000_0001, 4'b0011);
	m7_write(32'h0400_0210, 32'h0000_0100, 4'b0011);
	m7_write(32'h0400_0208, 32'h0000_0001, 4'b0011);

	// Arm both: enable + IRQ + 32-bit + immediate = 0xC400.
	m9_wr16(32'h0400_00BA, 16'hC400);
	m7_wr16(32'h0400_00BA, 16'hC400);
	i = 0;
	while (!(irq9_cpu && irq7_cpu) && i < 1000) begin
		@(posedge clk);
		i = i + 1;
	end
	check("both DMA engines finish before timeout",
	      irq9_cpu === 1'b1 && irq7_cpu === 1'b1);

	m9_read(32'h0300_0020, r32);
	check("NDS9 DMA copied word 0 into ARM9 WRAM",
	      r32 === 32'h1122_3344);
	m9_read(32'h0300_0024, r32);
	check("NDS9 DMA copied word 1 into ARM9 WRAM",
	      r32 === 32'h5566_7788);
	m9_read(32'h0300_0030, r32);
	check("NDS9 view of 0x03000030 stayed clear",
	      r32 === 32'h0000_0000);

	m7_read(32'h0300_0030, r32);
	check("NDS7 DMA copied word 0 into ARM7 WRAM",
	      r32 === 32'hA1B2_C3D4);
	m7_read(32'h0300_0034, r32);
	check("NDS7 DMA copied word 1 into ARM7 WRAM",
	      r32 === 32'hE5F6_0718);
	m7_read(32'h0300_0020, r32);
	check("NDS7 view of 0x03000020 stayed clear",
	      r32 === 32'h0000_0000);

	m9_rd16(32'h0400_00BA, r16);
	m7_rd16(32'h0400_00BA, r16b);
	check("both one-shot DMA enables cleared",
	      r16 === 16'h4400 && r16b === 16'h4400);

	m9_read(32'h0400_0214, r32);
	check("NDS9 DMA completion sets ARM9 IF.8",
	      (r32 & 32'h0000_0100) === 32'h0000_0100);
	check("NDS9 DMA completion raises irq9_cpu", irq9_cpu === 1'b1);
	m7_read(32'h0400_0214, r32);
	check("NDS7 DMA completion sets ARM7 IF.8",
	      (r32 & 32'h0000_0100) === 32'h0000_0100);
	check("NDS7 DMA completion raises irq7_cpu", irq7_cpu === 1'b1);

	m9_write(32'h0400_0214, 32'h0000_0100, 4'b0011);
	check("ARM9 DMA IRQ acknowledge drops irq9_cpu",
	      irq9_cpu === 1'b0 && irq7_cpu === 1'b1);
	m7_write(32'h0400_0214, 32'h0000_0100, 4'b0011);
	check("ARM7 DMA IRQ acknowledge drops irq7_cpu",
	      irq7_cpu === 1'b0);
	m9_write(32'h0400_0210, 32'h0000_0000, 4'b0011);
	m9_write(32'h0400_0208, 32'h0000_0000, 4'b0011);
	m7_write(32'h0400_0210, 32'h0000_0000, 4'b0011);
	m7_write(32'h0400_0208, 32'h0000_0000, 4'b0011);

	// Display IRQs: ARM9 VBlank, then ARM7 HBlank, then ARM9 VCount match.
	m9_write(32'h0400_0004, 32'h0000_0008, 4'b0011);
	m9_write(32'h0400_0210, 32'h0000_0001, 4'b0011);
	m9_write(32'h0400_0208, 32'h0000_0001, 4'b0011);
	repeat (191) line_pulse();
	line_pulse();
	m9_read(32'h0400_0006, r32);
	check("VCOUNT reached 192 before VBlank IRQ", r32 === 32'd192);
	m9_read(32'h0400_0214, r32);
	check("VBlank sets ARM9 IF.0",
	      (r32 & 32'h1) === 32'h1 && irq9_cpu === 1'b1);
	m7_read(32'h0400_0214, r32);
	check("VBlank leaves ARM7 IF.0 clear", (r32 & 32'h1) === 32'h0);
	m9_read(32'h0400_0004, r32);
	check("ARM9 DISPSTAT shows VBlank flag", r32 === 32'h0000_0009);
	m9_write(32'h0400_0214, 32'h0000_0001, 4'b0011);
	check("VBlank IRQ acknowledge drops irq9_cpu", irq9_cpu === 1'b0);

	m9_write(32'h0400_0004, 32'h0000_0000, 4'b0011);
	m7_write(32'h0400_0004, 32'h0000_0010, 4'b0011);
	m7_write(32'h0400_0210, 32'h0000_0002, 4'b0011);
	m7_write(32'h0400_0208, 32'h0000_0001, 4'b0011);
	hblank_pulse();
	m7_read(32'h0400_0214, r32);
	check("HBlank sets ARM7 IF.1",
	      (r32 & 32'h2) === 32'h2 && irq7_cpu === 1'b1);
	m9_read(32'h0400_0214, r32);
	check("HBlank leaves ARM9 IF.1 clear", (r32 & 32'h2) === 32'h0);
	m7_write(32'h0400_0214, 32'h0000_0002, 4'b0011);
	check("HBlank IRQ acknowledge drops irq7_cpu", irq7_cpu === 1'b0);

	m7_write(32'h0400_0004, 32'h0000_0000, 4'b0011);
	m9_write(32'h0400_0004, 32'h0000_61A0, 4'b0011); // LYC 195 + enable
	m9_write(32'h0400_0210, 32'h0000_0004, 4'b0011);
	m9_write(32'h0400_0208, 32'h0000_0001, 4'b0011);
	repeat (3) line_pulse();
	m9_read(32'h0400_0006, r32);
	check("VCOUNT reached LYC 195", r32 === 32'd195);
	m9_read(32'h0400_0214, r32);
	check("VCount match sets ARM9 IF.2",
	      (r32 & 32'h4) === 32'h4 && irq9_cpu === 1'b1);
	m7_read(32'h0400_0214, r32);
	check("VCount match leaves ARM7 IF.2 clear", (r32 & 32'h4) === 32'h0);
	m9_read(32'h0400_0004, r32);
	check("ARM9 DISPSTAT shows VBlank + VCount match",
	      r32 === 32'h0000_61A5);
	m9_write(32'h0400_0214, 32'h0000_0004, 4'b0011);

	// WRAMCNT mode 0: ARM7's 0x03000000 window mirrors its private WRAM.
	m9_wr16(32'h0400_0247, 16'h0000);
	m7_write(32'h0380_0000, 32'h1357_2468, 4'hF);
	m7_write(32'h0400_0210, 32'h0000_0100, 4'b0011); // IE7 = IF.8
	m7_write(32'h0400_0208, 32'h0000_0001, 4'b0011); // IME7
	m7_wr16(32'h0400_00B0, 16'h0000); // SAD lo = 0x03000000
	m7_wr16(32'h0400_00B2, 16'h0300); // SAD hi
	m7_wr16(32'h0400_00B4, 16'h0010); // DAD lo = 0x03800010
	m7_wr16(32'h0400_00B6, 16'h0380); // DAD hi
	m7_wr16(32'h0400_00B8, 16'h0001); // CNT_L = 1 word
	m7_wr16(32'h0400_00BA, 16'hC400);
	i = 0;
	while (!irq7_cpu && i < 1000) begin
		@(posedge clk);
		i = i + 1;
	end
	m7_read(32'h0380_0010, r32);
	check("NDS7 DMA runs from mode-0 mirror to private WRAM",
	      irq7_cpu === 1'b1 && r32 === 32'h1357_2468);

	if (errors == 0) $display("tb_dma_display: PASS");
	else             $display("tb_dma_display: FAIL (%0d errors)", errors);
	$finish;
end

initial begin
	#5_000_000;
	$display("tb_dma_display: FAIL — timeout");
	$finish;
end

endmodule
