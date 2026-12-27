//============================================================================
// NDS MiSTer Test — real-BIOS boot at the NDS.sv level
//
// Instantiates the real emu top with a PLL stub and drives the HPS-facing
// wires directly (status rows [28]/[29], F3/F4 ioctl pipe) to check the boot
// path NDS.sv owns:
//   - both BIOS rows set with no images keeps HLE mode and both CPUs held
//   - one image alone keeps both CPUs held (real BIOS needs both)
//   - a complete F3 (ARM7) and F4 (ARM9) transfer enters real-BIOS mode
//     without a cartridge and leaves reset_hold alone
//   - the ARM7 starts at 0x00000000 and the ARM9 at 0xFFFF0000 with SP 0
//   - an SWI from each CPU vectors to its stub BIOS handler (ARM7 0x00000008,
//     ARM9 0xFFFF0008) instead of the HLE bank, and the handlers write a
//     marker into WRAM
//
// The stub BIOSes are hand-assembled in this file; no real BIOS dump is
// needed. The video frame pulse is injected to skip the first frame wait.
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

module tb_bios_boot;

reg clk = 0;
always #5 clk = ~clk;

reg reset = 1;

emu dut (
	.CLK_50M(clk),
	.RESET(reset)
);

// HPS-facing values forced onto the emu's wires (the missing framework
// blocks are ignored by iverilog -i, like tb_nds_top)
reg [127:0] status_r = 128'd0;
reg         ioctl_download_r = 1'b0;
reg  [26:0] ioctl_addr_r = 27'd0;
reg  [15:0] ioctl_dout_r = 16'd0;
reg         ioctl_wr_r = 1'b0;
reg  [15:0] ioctl_index_r = 16'd0;

// ---- stub BIOS images (16-bit halfwords, low half of each 32-bit word
// first) ------------------------------------------------------------
reg [15:0] bios7 [0:8191];   // 16 KB ARM7 BIOS
reg [15:0] bios9 [0:2047];   // 4 KB ARM9 BIOS

task put7;
	input [13:0] a;
	input [31:0] w;
	begin
		bios7[{a[13:2], 1'b0}] = w[15:0];
		bios7[{a[13:2], 1'b1}] = w[31:16];
	end
endtask

task put9;
	input [11:0] a;
	input [31:0] w;
	begin
		bios9[{a[11:2], 1'b0}] = w[15:0];
		bios9[{a[11:2], 1'b1}] = w[31:16];
	end
endtask

// stream one image through the F3 / F4 ioctl pipe, as WIDE=1 delivers it:
// two bytes per word, byte address steps by 2, wr a one-clock pulse
task stream_image;
	input cpu7;
	integer n, w;
	begin
		n = cpu7 ? 8192 : 2048;
		ioctl_download_r = 1'b1;
		ioctl_index_r = cpu7 ? 16'd3 : 16'd4;
		for (w = 0; w < n; w = w + 1) begin
			@(negedge clk);
			ioctl_addr_r = w * 2;
			ioctl_dout_r = cpu7 ? bios7[w] : bios9[w];
			ioctl_wr_r = 1'b1;
			@(negedge clk);
			ioctl_wr_r = 1'b0;
		end
		ioctl_download_r = 1'b0;
		ioctl_index_r = 16'd0;
		ioctl_addr_r = 27'd0;
		ioctl_dout_r = 16'd0;
	end
endtask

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

// the HLE bank must never be granted while the real BIOS owns the CPUs
reg hle_seen = 1'b0;
always @(posedge clk)
	if (dut.bios_boot && dut.swi_share.owned) hle_seen <= 1'b1;

integer i;
initial begin
	// quiet the missing HPS block and unused inputs
	force dut.status = status_r;
	force dut.buttons = 2'd0;
	force dut.joystick_0 = 32'd0;
	force dut.joystick_1 = 32'd0;
	force dut.stick0 = 16'd0;
	force dut.stick1 = 16'd0;
	force dut.rtc_hps = 65'd0;
	force dut.ps2_key = 11'd0;
	force dut.ps2_mouse = 25'd0;
	force dut.forced_scandoubler = 1'b0;
	force dut.ioctl_download = ioctl_download_r;
	force dut.ioctl_addr = ioctl_addr_r;
	force dut.ioctl_dout = ioctl_dout_r;
	force dut.ioctl_wr = ioctl_wr_r;
	force dut.ioctl_index = ioctl_index_r;
	force dut.ioctl_file_ext = 32'd0;
	force dut.img_mounted = 1'd0;
	force dut.img_readonly = 1'b0;
	force dut.img_size = 64'd0;
	force dut.sd_ack = 1'd0;
	force dut.sd_buff_dout = 16'd0;
	force dut.sd_buff_addr = 13'd0;
	force dut.sd_buff_wr = 1'b0;

	for (i = 0; i < 8192; i = i + 1) bios7[i] = 16'h0000;
	for (i = 0; i < 2048; i = i + 1) bios9[i] = 16'h0000;

	// ARM7 stub: reset vector -> init; SWI vector -> handler
	put7(14'h0, 32'hEA00_000E);   // B   +0x38 -> 0x40
	put7(14'h8, 32'hEA00_001C);   // B   +0x70 -> 0x80
	put7(14'h40, 32'hE3A0_0064);  // MOV r0, #100
	put7(14'h44, 32'hE3A0_1007);  // MOV r1, #7
	put7(14'h48, 32'hEF00_0009);  // SWI 0x09
	put7(14'h4C, 32'hEAFF_FFFE);  // B   .
	put7(14'h80, 32'hE3A0_0403);  // MOV r0, #0x03000000
	put7(14'h84, 32'hE3A0_1077);  // MOV r1, #0x77
	put7(14'h88, 32'hE580_1000);  // STR r1, [r0]
	put7(14'h8C, 32'hEAFF_FFFE);  // B   .

	// ARM9 stub: same shape, with the ARM9 SWI vector at 0xFFFF0008
	put9(12'h0, 32'hEA00_000E);   // B   +0x38 -> +0x40
	put9(12'h8, 32'hEA00_001C);   // B   +0x70 -> +0x80
	put9(12'h40, 32'hE3A0_0064);  // MOV r0, #100
	put9(12'h44, 32'hE3A0_1007);  // MOV r1, #7
	put9(12'h48, 32'hEF00_0009);  // SWI 0x09
	put9(12'h4C, 32'hEAFF_FFFE);  // B   .
	put9(12'h80, 32'hE3A0_0403);  // MOV r0, #0x03000000
	put9(12'h84, 32'hE3A0_1099);  // MOV r1, #0x99
	put9(12'h88, 32'hE580_1004);  // STR r1, [r0, #4]
	put9(12'h8C, 32'hEAFF_FFFE);  // B   .

	repeat (20) @(posedge clk);
	@(negedge clk);
	reset = 0;
	// skip reset_hold's frame-boundary release to keep the bench short
	force dut.frame_start = 1'b1;
	@(posedge clk);
	@(negedge clk);
	force dut.frame_start = 1'b0;

	check("no BIOS keeps both CPUs held in reset",
	      dut.reset_hold === 1'b0 && dut.bios_boot === 1'b0 &&
	      dut.arm7_reset === 1'b1 && dut.arm9_reset === 1'b1);

	// both rows on, no image yet: still HLE boot, so the CPUs wait for a cart
	status_r[28] = 1'b1;
	status_r[29] = 1'b1;
	repeat (2) @(posedge clk);
	@(negedge clk);
	check("BIOS rows with no image keep HLE mode",
	      dut.bios_boot === 1'b0 &&
	      dut.arm7_reset === 1'b1 && dut.arm9_reset === 1'b1);

	// one image alone is not enough: both CPUs stay in reset
	stream_image(1'b1);
	repeat (2) @(posedge clk);
	@(negedge clk);
	check("one BIOS image does not start the CPUs",
	      dut.bios7_ok === 1'b1 && dut.bios9_ok === 1'b0 &&
	      dut.bios_boot === 1'b0 &&
	      dut.arm7_reset === 1'b1 && dut.arm9_reset === 1'b1);

	// the ARM9 image completes the pair: real-BIOS mode, no cart needed
	stream_image(1'b0);
	while (dut.arm7_reset !== 1'b0) @(negedge clk);
	check("both images start real-BIOS mode without a cart",
	      dut.bios7_ok === 1'b1 && dut.bios9_ok === 1'b1 &&
	      dut.bios_boot === 1'b1 && dut.reset_hold === 1'b0 &&
	      dut.arm7_reset === 1'b0 && dut.arm9_reset === 1'b0);
	check("ARM7 reset PC is the ARM7 BIOS vector",
	      dut.arm7_boot_pc === 32'h0000_0000 &&
	      dut.m7_pc === 32'h0000_0000);
	check("ARM9 reset PC is the ARM9 BIOS vector",
	      dut.arm9_boot_pc === 32'hFFFF_0000 &&
	      dut.m9_pc === 32'hFFFF_0000);

	// let both stub BIOSes reach the SWI and its vector handler
	repeat (4000) @(posedge clk);
	check("ARM7 SWI enters the BIOS vector handler",
	      dut.main_bus.wram_70[0] === 8'h77);
	check("ARM9 SWI enters the BIOS vector handler",
	      dut.main_bus.wram_s0[1] === 8'h99);
	check("the SWI HLE bank is never granted", hle_seen === 1'b0);

	if (errors == 0) $display("tb_bios_boot: PASS");
	else             $display("tb_bios_boot: FAIL (%0d errors)", errors);
	$finish;
end

initial begin
	#2_000_000;
	$display("tb_bios_boot: TIMEOUT");
	$finish;
end

endmodule
