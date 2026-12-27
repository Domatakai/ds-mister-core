//============================================================================
// NDS MiSTer Test — NDS top-level scanline, display IRQ and DMA wiring
//
//   iverilog -g2012 -i -I . -I rtl -I sys -s tb_nds_top \
//            -o /tmp/tb_nds_top tb/tb_nds_top.sv NDS.sv rtl/*/*.sv
//   vvp /tmp/tb_nds_top
//
// Instantiates the real emu top from NDS.sv with a PLL stub. The missing
// framework blocks (hps_io, ltc2308, mt32pi) are ignored by -i; the HPS
// inputs are forced to idle values, and the CPU bus wires are driven as a
// test master. This checks the wiring NDS.sv owns:
//   - ds_line_ph: 4260 clocks per line, HBlank from phase 3072, tick at
//     phase 4259, and the VCOUNT increment through main_bus
//   - per-CPU HBlank/VBlank display IRQs reach irq7_cpu / irq9_cpu
//   - hblank_t and vblank_t trigger the real NDS7 and NDS9 DMA
//   - the real NDS9 and NDS7 DMA register banks and WRAMCNT mode 1
//============================================================================
`timescale 1ns / 1ps

module pll(
	input  refclk,
	input  rst,
	output outclk_0,
	output locked
);
	assign outclk_0 = refclk;
	assign locked = ~rst;
endmodule

module tb_nds_top;

reg clk = 0;
always #5 clk = ~clk;

reg reset = 1;

emu dut (
	.CLK_50M(clk),
	.RESET(reset)
);

//------------------------------------------------------------------
// forced bus masters on the NDS.sv wires between the CPU bridges and
// main_bus. The CPU cores are held in reset (no cart), so these wires
// have no active driver in this test.
//------------------------------------------------------------------
reg [31:0] f9_addr = 0, f9_wdata = 0;
reg  [3:0] f9_be = 0;
reg        f9_rd = 0, f9_wr = 0;
reg [31:0] f7_addr = 0, f7_wdata = 0;
reg  [3:0] f7_be = 0;
reg        f7_rd = 0, f7_wr = 0;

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

task bus_write;
	input cpu7;
	input [31:0] a;
	input [31:0] d;
	input  [3:0] be;
	begin
		@(posedge clk);
		if (cpu7) begin
			f7_addr <= a; f7_wdata <= d; f7_be <= be;
			f7_wr <= 1; f7_rd <= 0;
		end else begin
			f9_addr <= a; f9_wdata <= d; f9_be <= be;
			f9_wr <= 1; f9_rd <= 0;
		end
		@(posedge clk);
		while (!(cpu7 ? dut.m7_ready : dut.m9_ready)) @(posedge clk);
		if (cpu7) f7_wr <= 0; else f9_wr <= 0;
		@(posedge clk);
	end
endtask

task bus_read;
	input cpu7;
	input [31:0] a;
	output [31:0] d;
	begin
		@(posedge clk);
		if (cpu7) begin
			f7_addr <= a; f7_be <= 4'hF;
			f7_rd <= 1; f7_wr <= 0;
		end else begin
			f9_addr <= a; f9_be <= 4'hF;
			f9_rd <= 1; f9_wr <= 0;
		end
		@(posedge clk);
		while (!(cpu7 ? dut.m7_ready : dut.m9_ready)) @(posedge clk);
		d = cpu7 ? dut.m7_rdata : dut.m9_rdata;
		if (cpu7) f7_rd <= 0; else f9_rd <= 0;
		@(posedge clk);
	end
endtask

task m9_write;
	input [31:0] a;
	input [31:0] d;
	input  [3:0] be;
	begin bus_write(1'b0, a, d, be); end
endtask

task m9_read;
	input  [31:0] a;
	output [31:0] d;
	begin bus_read(1'b0, a, d); end
endtask

task m7_write;
	input [31:0] a;
	input [31:0] d;
	input  [3:0] be;
	begin bus_write(1'b1, a, d, be); end
endtask

task m7_read;
	input  [31:0] a;
	output [31:0] d;
	begin bus_read(1'b1, a, d); end
endtask

task bus_wr16;
	input cpu7;
	input [31:0] a;
	input [15:0] d;
	begin bus_write(cpu7, a, {16'd0, d}, 4'b0011); end
endtask

task m9_wr16;
	input [31:0] a;
	input [15:0] d;
	begin bus_wr16(1'b0, a, d); end
endtask

task m7_wr16;
	input [31:0] a;
	input [15:0] d;
	begin bus_wr16(1'b1, a, d); end
endtask

task bus_rd16;
	input cpu7;
	input  [31:0] a;
	output [15:0] d;
	reg [31:0] tmp;
	begin bus_read(cpu7, a, tmp); d = tmp[15:0]; end
endtask

task m9_rd16;
	input  [31:0] a;
	output [15:0] d;
	begin bus_rd16(1'b0, a, d); end
endtask

task m7_rd16;
	input  [31:0] a;
	output [15:0] d;
	begin bus_rd16(1'b1, a, d); end
endtask

task dma_setup;
	input cpu7;
	input [31:0] src, dst;
	input [15:0] cnt, ctrl;
	begin
		bus_wr16(cpu7, 32'h0400_00B0, src[15:0]);
		bus_wr16(cpu7, 32'h0400_00B2, src[31:16]);
		bus_wr16(cpu7, 32'h0400_00B4, dst[15:0]);
		bus_wr16(cpu7, 32'h0400_00B6, dst[31:16]);
		bus_wr16(cpu7, 32'h0400_00B8, cnt);
		bus_wr16(cpu7, 32'h0400_00BA, ctrl);
	end
endtask

task dma9_setup;
	input [31:0] src, dst;
	input [15:0] cnt, ctrl;
	begin dma_setup(1'b0, src, dst, cnt, ctrl); end
endtask

task dma7_setup;
	input [31:0] src, dst;
	input [15:0] cnt, ctrl;
	begin dma_setup(1'b1, src, dst, cnt, ctrl); end
endtask

integer i;
reg [31:0] r32;
reg [15:0] r16;

initial begin
	// keep the missing HPS block and unused inputs quiet
	force dut.status = 128'd0;
	force dut.buttons = 2'd0;
	force dut.joystick_0 = 32'd0;
	force dut.joystick_1 = 32'd0;
	force dut.stick0 = 16'd0;
	force dut.stick1 = 16'd0;
	force dut.rtc_hps = 65'd0;
	force dut.ps2_key = 11'd0;
	force dut.ps2_mouse = 25'd0;
	force dut.forced_scandoubler = 1'b0;
	force dut.ioctl_download = 1'b0;
	force dut.ioctl_addr = 27'd0;
	force dut.ioctl_dout = 16'd0;
	force dut.ioctl_wr = 1'b0;
	force dut.ioctl_index = 16'd0;
	force dut.ioctl_file_ext = 32'd0;
	force dut.img_mounted = 1'd0;
	force dut.img_readonly = 1'b0;
	force dut.img_size = 64'd0;
	force dut.sd_ack = 1'd0;
	force dut.sd_buff_dout = 16'd0;
	force dut.sd_buff_addr = 13'd0;
	force dut.sd_buff_wr = 1'b0;

	force dut.m9_addr = f9_addr;
	force dut.m9_wdata = f9_wdata;
	force dut.m9_be = f9_be;
	force dut.m9_rd = f9_rd;
	force dut.m9_wr = f9_wr;
	force dut.m7_addr = f7_addr;
	force dut.m7_wdata = f7_wdata;
	force dut.m7_be = f7_be;
	force dut.m7_rd = f7_rd;
	force dut.m7_wr = f7_wr;

	repeat (5) @(posedge clk);
	@(negedge clk);
	reset = 0;
	// skip reset_hold's frame-boundary release to keep the test short
	force dut.reset = 1'b0;

	// ---- scanline timer: one full line, measured through NDS.sv
	check("scanline timer starts at phase 0",
	      dut.ds_line_ph === 13'd0);
	repeat (3071) @(negedge clk);
	check("phase 3071 is still visible",
	      dut.ds_line_ph === 13'd3071 &&
	      dut.ds_hblank_level === 1'b0);
	@(negedge clk);
	check("HBlank starts at phase 3072",
	      dut.ds_line_ph === 13'd3072 &&
	      dut.ds_hblank_level === 1'b1);
	check("main_bus hblank_t pulses at HBlank start",
	      dut.hblank_t === 1'b1);
	repeat (1187) @(negedge clk);
	check("line tick lands at phase 4259",
	      dut.ds_line_ph === 13'd4259 &&
	      dut.ds_line_tick === 1'b1);
	check("VCOUNT waits for the line tick edge",
	      dut.main_bus.vcount === 9'd0);
	@(posedge clk);
	@(negedge clk);
	check("line tick wraps phase to 0",
	      dut.ds_line_ph === 13'd0 &&
	      dut.ds_line_tick === 1'b0);
	check("line tick increments VCOUNT",
	      dut.main_bus.vcount === 9'd1);
	check("HBlank clears at line start",
	      dut.ds_hblank_level === 1'b0);

	// ---- NDS9 immediate DMA through the real dma9 instance
	m9_wr16(32'h0400_0247, 16'h0001); // WRAMCNT mode 1
	m9_write(32'h0300_0020, 32'h1122_3344, 4'hF);
	m9_write(32'h0300_0030, 32'h0000_0000, 4'hF);
	m9_write(32'h0300_0070, 32'h0000_0000, 4'hF);
	m9_wr16(32'h0400_0210, 16'h0100); // IE9 bit 8: DMA0
	m9_wr16(32'h0400_0208, 16'h0001); // IME9
	// enable, IRQ, 32-bit, immediate
	dma9_setup(32'h0300_0020, 32'h0300_0030, 16'h0001, 16'hC400);
	i = 0;
	while (dut.irq9_cpu !== 1'b1 && i < 200) begin
		@(posedge clk);
		i = i + 1;
	end
	check("NDS9 DMA completion reaches irq9_cpu",
	      dut.irq9_cpu === 1'b1);
	m9_read(32'h0300_0030, r32);
	check("NDS9 DMA copied its WRAM word",
	      r32 === 32'h1122_3344);
	m9_read(32'h0400_0214, r32);
	check("NDS9 DMA completion sets ARM9 IF.8",
	      (r32 & 32'h0000_0100) === 32'h0000_0100);
	m9_wr16(32'h0400_0214, 16'h0100);
	@(posedge clk);
	@(negedge clk);
	check("NDS9 DMA IRQ acknowledge drops irq9_cpu",
	      dut.irq9_cpu === 1'b0);

	// ---- HBlank display IRQ and hblank-triggered NDS7 DMA
	m7_write(32'h0300_0040, 32'hA5A5_5A5A, 4'hF);
	m7_write(32'h0300_0050, 32'h0000_0000, 4'hF);
	// enable, hblank, 32-bit
	dma7_setup(32'h0300_0040, 32'h0300_0050, 16'h0001, 16'hA400);
	m7_rd16(32'h0400_00BA, r16);
	check("HBlank DMA stays armed before the line edge",
	      r16[15] === 1'b1);
	m7_read(32'h0300_0050, r32);
	check("HBlank DMA has not copied before HBlank",
	      r32 === 32'h0000_0000);

	// NDS9 HBlank-triggered DMA, channel 0: enable, IRQ, 32-bit
	m9_write(32'h0300_00A0, 32'h5A5A_A5A5, 4'hF);
	m9_write(32'h0300_00B0, 32'h0000_0000, 4'hF);
	dma9_setup(32'h0300_00A0, 32'h0300_00B0, 16'h0001, 16'hE400);
	m9_rd16(32'h0400_00BA, r16);
	check("NDS9 HBlank DMA stays armed before the line edge",
	      r16[15] === 1'b1);
	m9_read(32'h0300_00B0, r32);
	check("NDS9 HBlank DMA has not copied before HBlank",
	      r32 === 32'h0000_0000);

	m7_wr16(32'h0400_0214, 16'h0002); // clear ARM7 IF.1
	m7_wr16(32'h0400_0004, 16'h0010); // DISPSTAT7: HBlank IRQ
	m7_wr16(32'h0400_0210, 16'h0002); // IE7 bit 1
	m7_wr16(32'h0400_0208, 16'h0001); // IME7

	while (dut.hblank_t !== 1'b1) @(negedge clk);
	check("scanline HBlank reaches the main_bus pulse",
	      dut.ds_line_ph === 13'd3072);
	@(posedge clk);
	@(negedge clk);
	check("HBlank raises irq7_cpu",
	      dut.irq7_cpu === 1'b1);
	m7_read(32'h0400_0214, r32);
	check("HBlank sets ARM7 IF.1",
	      (r32 & 32'h2) === 32'h2);
	m9_read(32'h0400_0214, r32);
	check("HBlank leaves ARM9 IF.1 clear",
	      (r32 & 32'h2) === 32'h0);

	i = 0;
	r16 = 16'h8000;
	while (r16[15] === 1'b1 && i < 100) begin
		m7_rd16(32'h0400_00BA, r16);
		i = i + 1;
	end
	check("hblank_t starts NDS7 DMA", r16[15] === 1'b0);
	m7_read(32'h0300_0050, r32);
	check("NDS7 HBlank DMA copied its WRAM word",
	      r32 === 32'hA5A5_5A5A);
	m7_wr16(32'h0400_0214, 16'h0002);
	@(posedge clk);
	@(negedge clk);
	check("HBlank IRQ acknowledge drops irq7_cpu",
	      dut.irq7_cpu === 1'b0);

	i = 0;
	r16 = 16'h8000;
	while (r16[15] === 1'b1 && i < 100) begin
		m9_rd16(32'h0400_00BA, r16);
		i = i + 1;
	end
	check("hblank_t starts NDS9 DMA", r16[15] === 1'b0);
	m9_read(32'h0300_00B0, r32);
	check("NDS9 HBlank DMA copied its WRAM word",
	      r32 === 32'h5A5A_A5A5);
	m9_read(32'h0400_0214, r32);
	check("NDS9 DMA completion sets ARM9 IF.8 on HBlank",
	      (r32 & 32'h0000_0100) === 32'h0000_0100);
	check("hblank_t NDS9 DMA raises irq9_cpu",
	      dut.irq9_cpu === 1'b1);
	m9_wr16(32'h0400_0214, 16'h0100);
	@(posedge clk);
	@(negedge clk);
	check("NDS9 HBlank DMA IRQ acknowledge drops irq9_cpu",
	      dut.irq9_cpu === 1'b0);

	// ---- VBlank display IRQ and vblank-triggered NDS7 DMA
	// Skip the remaining visible lines by placing VCOUNT at the last
	// visible line, then let the real scanline tick raise VBlank.
	while (dut.ds_line_ph >= 13'd4000) @(negedge clk);
	dut.main_bus.vcount = 9'd191;

	m7_write(32'h0300_0060, 32'hCAFE_BABE, 4'hF);
	m7_write(32'h0300_0070, 32'h0000_0000, 4'hF);
	// enable, IRQ, 32-bit, vblank
	dma7_setup(32'h0300_0060, 32'h0300_0070, 16'h0001, 16'hD400);

	m9_write(32'h0300_0080, 32'hDEAD_BEEF, 4'hF);
	m9_write(32'h0300_0090, 32'h0000_0000, 4'hF);
	dma9_setup(32'h0300_0080, 32'h0300_0090, 16'h0001, 16'hD400);
	m7_wr16(32'h0400_0004, 16'h0000); // DISPSTAT7: display IRQs off
	m7_wr16(32'h0400_0214, 16'h0102); // clear IF.8 and IF.1
	m7_wr16(32'h0400_0210, 16'h0100); // IE7 bit 8: DMA0
	m7_wr16(32'h0400_0208, 16'h0001); // IME7

	m9_wr16(32'h0400_0004, 16'h0008); // DISPSTAT9: VBlank IRQ
	m9_wr16(32'h0400_0214, 16'h0001); // clear ARM9 IF.0
	m9_wr16(32'h0400_0210, 16'h0001); // IE9 bit 0
	m9_wr16(32'h0400_0208, 16'h0001); // IME9

	m7_read(32'h0300_0070, r32);
	check("VBlank DMA has not copied before VBlank",
	      r32 === 32'h0000_0000);
	m9_read(32'h0300_0090, r32);
	check("NDS9 VBlank DMA has not copied before VBlank",
	      r32 === 32'h0000_0000);

	while (dut.vblank_t !== 1'b1) @(negedge clk);
	check("VBlank pulse comes from line 191 tick",
	      dut.main_bus.vcount === 9'd191 &&
	      dut.ds_line_tick === 1'b1);
	@(posedge clk);
	@(negedge clk);
	check("VBlank tick advances VCOUNT to 192",
	      dut.main_bus.vcount === 9'd192);
	check("VBlank raises irq9_cpu", dut.irq9_cpu === 1'b1);
	i = 0;
	while (dut.irq7_cpu !== 1'b1 && i < 200) begin
		@(posedge clk);
		i = i + 1;
	end
	check("vblank_t starts NDS7 DMA", dut.irq7_cpu === 1'b1);

	i = 0;
	r32 = 32'h0000_8000;
	while (r32[15] === 1'b1 && i < 100) begin
		m9_rd16(32'h0400_00BA, r16);
		r32 = {16'd0, r16};
		i = i + 1;
	end
	check("vblank_t starts NDS9 DMA", r32[15] === 1'b0);
	m9_read(32'h0300_0090, r32);
	check("NDS9 VBlank DMA copied its WRAM word",
	      r32 === 32'hDEAD_BEEF);

	m9_read(32'h0400_0214, r32);
	check("VBlank sets ARM9 IF.0",
	      (r32 & 32'h1) === 32'h1);
	m7_read(32'h0400_0214, r32);
	check("NDS7 DMA completion sets ARM7 IF.8",
	      (r32 & 32'h100) === 32'h100);
	check("VBlank leaves ARM7 IF.0 clear",
	      (r32 & 32'h1) === 32'h0);
	m7_read(32'h0300_0070, r32);
	check("NDS7 VBlank DMA copied its WRAM word",
	      r32 === 32'hCAFE_BABE);
	m9_read(32'h0300_0070, r32);
	check("ARM9 view of ARM7 WRAM stayed clear",
	      r32 === 32'h0000_0000);

	m9_wr16(32'h0400_0214, 16'h0101); // clear ARM9 IF.0 and IF.8
	m7_wr16(32'h0400_0214, 16'h0100);
	@(posedge clk);
	@(negedge clk);
	check("display and DMA IRQ acknowledge drop both lines",
	      dut.irq9_cpu === 1'b0 && dut.irq7_cpu === 1'b0);

	// --- OSD "Save save data" action -> one-cycle pulse to the cart slot
	@(negedge clk);
	check("save action: idle before the action", dut.save_action_p === 1'b0);
	force dut.status = (128'd1 << 122);
	#1;
	check("save action: OSD action pulses", dut.save_action_p === 1'b1);
	@(posedge clk);
	#1;
	check("save action: pulse is one cycle", dut.save_action_p === 1'b0);

	if (errors == 0) $display("tb_nds_top: PASS");
	else             $display("tb_nds_top: FAIL (%0d errors)", errors);
	$finish;
end

initial begin
	#2_000_000;
	$display("tb_nds_top: TIMEOUT");
	$finish;
end

endmodule
