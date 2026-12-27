//============================================================================
// NDS MiSTer Test — SPI backup chip + AUXSPI save-type probe
//
//   iverilog -g2012 -o /tmp/tb_sp tb/tb_save_probe.sv \
//            rtl/cart/save_spi.sv rtl/cart/save_probe.sv && vvp /tmp/tb_sp
//
// Part 1 drives the emulated chip by hand — WREN/RD/WR/RDSR/RDID at the byte
// level — and checks the GBATEK behaviour it depends on: write-enable latch,
// page-program WIP (which FRAM never raises), the JEDEC identity of the two
// FLASH parts, reads past the end folding onto the addresses they mirror, and
// and that a blank 24-bit FLASH reads FFh.
//
// Part 2 runs the probe against each modelled part and checks the type it
// reports: the internal codes (1 EEPROM 512K, 2 EEPROM 8K, 3 FLASH 512K,
// 4 FLASH 1M, 5 FRAM 32K, 7 EEPROM 0.5K, 8 EEPROM 128K, 9 FRAM 8K,
// 10 FLASH 256K, 11 FLASH 8M), and 0 for a cart with no chip (Auto) or a
// NAND type, which is not SPI backup memory at all. A final sweep drives
// all 12 OSD option indices through save_type_map into the chip and probe.
//============================================================================
`timescale 1ns / 1ps

module tb_save_probe;

reg clk = 0;
always #10 clk = ~clk;

reg         reset = 1;
reg  [3:0]  cfg = 4'd0;
reg  [3:0]  osd = 4'd0;
reg         use_map = 1'b0;
wire [3:0]  osd_cfg;
wire [3:0]  cfg_sel = use_map ? osd_cfg : cfg;
save_type_map u_save_type_map (.osd(osd), .kind(osd_cfg));
reg         start = 0;

wire        p_cs_n, p_slot;
wire [7:0]  p_din;
wire [7:0]  dout;
wire        resp;

// the bus the chip sees: the manual phase drives it, the probe takes over
reg         manual = 1;
reg         m_cs_n = 1;
reg         m_slot = 0;
reg  [7:0]  m_din = 8'h00;
wire        cs_n = manual ? m_cs_n : p_cs_n;
wire [7:0]  din  = manual ? m_din  : p_din;
wire        slot = manual ? m_slot : p_slot;
wire [7:0]  chip_status;
wire        present;

wire [3:0]  det_type;
wire        valid, done;
wire [7:0]  seen_status;
wire [31:0] seen_id;
wire [2:0]  seen_cap;

save_spi u_chip (
	.clk(clk), .reset(reset), .cfg(cfg_sel),
	.cs_n(cs_n), .din(din), .slot(slot),
	.dout(dout), .resp(resp),
	.status_o(chip_status), .present(present),
	.ld_we(1'b0), .ld_addr(16'd0), .ld_byte(8'hFF),
	.wrote()
);

save_probe u_probe (
	.clk(clk), .reset(reset), .start(start),
	.cs_n(p_cs_n), .din(p_din), .slot(p_slot), .dout(dout), .resp(resp),
	.det_type(det_type), .valid(valid), .done(done),
	.seen_status(seen_status), .seen_id(seen_id), .seen_cap(seen_cap)
);

localparam [3:0] T_EEP64 = 4'd1, T_EEP8 = 4'd2,
                 T_FL512 = 4'd3, T_FL1M = 4'd4, T_FRAM = 4'd5,
                 T_NAND = 4'd6, T_EEP512B = 4'd7, T_EEP128 = 4'd8,
                 T_FRAM8 = 4'd9, T_FL256 = 4'd10, T_FL8M = 4'd11;

integer errors = 0;
task check;
	input [8*46:1] name;
	input          cond;
	begin
		if (cond !== 1'b1) begin
			$display("FAIL %0s", name);
			errors = errors + 1;
		end else
			$display("ok   %0s", name);
	end
endtask

//------------------------------------------------------------------
// hand-driven byte transfers (the probe is idle in this phase)
//------------------------------------------------------------------
task xfer;
	input  [7:0] b;
	output [7:0] r;
	integer guard;
	begin
		@(negedge clk);
		m_din  = b;
		m_slot = 1;
		@(negedge clk);
		m_slot = 0;
		guard = 0;
		while (!resp && guard < 16) begin
			@(negedge clk);
			guard = guard + 1;
		end
		r = dout;
		@(negedge clk);
	end
endtask

reg [7:0] r0;

task cmd1;                       // one command byte, framed
	input [7:0] c;
	begin
		@(negedge clk); m_cs_n = 0;
		xfer(c, r0);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task rd_byte;
	input  [23:0] a;
	input  [1:0]  ab;               // address bytes: 2 for EEPROM/FRAM
	output [7:0]  d;
	reg    [7:0]  x;
	begin
		@(negedge clk); m_cs_n = 0;
		xfer(8'h03, x);
		if (ab == 2'd3) xfer(a[23:16], x);
		xfer(a[15:8], x);
		xfer(a[7:0], x);
		xfer(8'h00, d);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task wr_byte;
	input [23:0] a;
	input [1:0]  ab;
	input [7:0]  d;
	reg   [7:0]  x;
	begin
		cmd1(8'h06);                 // WREN
		@(negedge clk); m_cs_n = 0;
		xfer(8'h02, x);
		if (ab == 2'd3) xfer(a[23:16], x);
		xfer(a[15:8], x);
		xfer(a[7:0], x);
		xfer(d, x);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task wr_byte_512;
	input  [7:0] c;
	input  [7:0] ab;
	input  [7:0] d;
	reg    [7:0] x;
	begin
		cmd1(8'h06);                 // WREN
		@(negedge clk); m_cs_n = 0;
		xfer(c, x);
		xfer(ab, x);
		xfer(d, x);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task rd_byte_512;
	input  [7:0] c;
	input  [7:0] ab;
	output [7:0] d;
	reg    [7:0] x;
	begin
		@(negedge clk); m_cs_n = 0;
		xfer(c, x);
		xfer(ab, x);
		xfer(8'h00, d);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task rdsr;
	output [7:0] s;
	reg    [7:0] x;
	begin
		@(negedge clk); m_cs_n = 0;
		xfer(8'h05, x);
		xfer(8'h00, s);
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

task rdid;
	output [31:0] id;
	reg    [7:0]  a, b, c, d;
	begin
		@(negedge clk); m_cs_n = 0;
		xfer(8'h9F, a);
		xfer(8'h00, a);
		xfer(8'h00, b);
		xfer(8'h00, c);
		xfer(8'h00, d);
		id = {a, b, c, d};
		@(negedge clk); m_cs_n = 1;
		@(negedge clk);
	end
endtask

// run the probe and report what it concluded
reg [3:0] ptype;
reg       pok;
task probe_cfg;
	input [3:0] c;
	integer guard;
	begin
		manual = 0;
		cfg = c;
		repeat (3) @(posedge clk);
		@(negedge clk); start = 1;
		@(negedge clk); start = 0;
		guard = 0;
		while (!done && guard < 200000) begin
			@(posedge clk);
			guard = guard + 1;
		end
		ptype = det_type;
		pok   = valid;
		repeat (4) @(posedge clk);
	end
endtask

reg [7:0]  s;
reg [31:0] id;
reg [7:0]  d;

initial begin
	repeat (4) @(posedge clk);
	reset = 0;
	repeat (4) @(posedge clk);

	// ------------------------------------------------ EEPROM 8K, by hand
	cfg = T_EEP8;
	repeat (2) @(posedge clk);
	rdsr(s);
	check("EEPROM 8K: RDSR is 00h, not the 0.5K pattern", s === 8'h00);
	rdid(id);
	check("EEPROM 8K: RDID answers FFh x4", id === 32'hFFFF_FFFF);

	wr_byte(24'h000000, 2'd2, 8'hA5);
	rdsr(s);
	check("EEPROM 8K: WIP raised by a page write", s[0] === 1'b1);
	check("EEPROM 8K: WEL cleared when the write ends", s[1] === 1'b0);
	repeat (700) @(posedge clk);
	rdsr(s);
	check("EEPROM 8K: WIP clears", s[0] === 1'b0);

	rd_byte(24'h000000, 2'd2, d);
	check("EEPROM 8K: the byte written reads back", d === 8'hA5);
	rd_byte(24'h002000, 2'd2, d);
	check("EEPROM 8K: 8 KB folds back onto address 0", d === 8'hA5);
	u_chip.mem[16'h0007] = 8'h3C;
	rd_byte(24'h002007, 2'd2, d);
	check("EEPROM 8K: 8 KB + 7 mirrors address 7", d === 8'h3C);

	// ------------------------------------------------ EEPROM 64K
	cfg = T_EEP64;
	u_chip.mem[16'h2000] = 8'h22;
	repeat (2) @(posedge clk);
	rd_byte(24'h002000, 2'd2, d);
	check("EEPROM 64K: 8 KB is inside the chip, not aliased", d === 8'h22);

	// ------------------------------------------------ FRAM 32K
	cfg = T_FRAM;
	repeat (2) @(posedge clk);
	rdid(id);
	check("FRAM: RDID answers FFh x4", id === 32'hFFFF_FFFF);
	wr_byte(24'h000000, 2'd2, 8'h5E);
	rdsr(s);
	check("FRAM: no WIP after a write", s[0] === 1'b0);
	rd_byte(24'h000000, 2'd2, d);
	check("FRAM: the byte written reads back", d === 8'h5E);
	u_chip.mem[16'h4000] = 8'h77;
	rd_byte(24'h008000, 2'd2, d);
	check("FRAM: 32 KB aliases its low half", d === 8'h5E);

	// ------------------------------------------------ EEPROM 0.5K
	cfg = T_EEP512B;
	repeat (2) @(posedge clk);
	rdsr(s);
	check("EEPROM 0.5K: RDSR top nibble is F",
	      s[7:4] === 4'hF && s[3:0] === 4'h0);
	rdid(id);
	check("EEPROM 0.5K: RDID answers FFh x4", id === 32'hFFFF_FFFF);
	wr_byte_512(8'h02, 8'h10, 8'hA6);    // WRLO page 1
	rdsr(s);
	check("EEPROM 0.5K: WIP raised by a low-half write", s[0] === 1'b1);
	repeat (700) @(posedge clk);
	wr_byte_512(8'h0A, 8'h10, 8'h5B);    // WRHI address 110h = 100h + 10h
	rdsr(s);
	check("EEPROM 0.5K: WIP raised by a high-half write", s[0] === 1'b1);
	repeat (700) @(posedge clk);
	rdsr(s);
	check("EEPROM 0.5K: WIP clears", s[0] === 1'b0);
	rd_byte_512(8'h03, 8'h10, d);
	check("EEPROM 0.5K: WRLO/RDLO land in the low 256 bytes", d === 8'hA6);
	rd_byte_512(8'h0B, 8'h10, d);
	check("EEPROM 0.5K: WRHI/RDHI land in the high 256 bytes", d === 8'h5B);
	u_chip.mem[16'h0000] = 8'h77;
	rd_byte_512(8'h03, 8'h00, d);
	check("EEPROM 0.5K: RDLO address 0 reads memory 0", d === 8'h77);

	// ------------------------------------------------ EEPROM 128K
	cfg = T_EEP128;
	repeat (2) @(posedge clk);
	u_chip.mem[0] = 8'h12;
	u_chip.mem[1] = 8'h34;
	rdsr(s);
	check("EEPROM 128K: RDSR is 00h", s === 8'h00);
	rdid(id);
	check("EEPROM 128K: RDID answers FFh x4", id === 32'hFFFF_FFFF);
	wr_byte(24'h0000FE, 2'd3, 8'h9E);
	rdsr(s);
	check("EEPROM 128K: 24-bit write raises WIP", s[0] === 1'b1);
	repeat (700) @(posedge clk);
	rd_byte(24'h0000FE, 2'd3, d);
	check("EEPROM 128K: 24-bit address reads back", d === 8'h9E);
	rd_byte(24'h010000, 2'd3, d);
	check("EEPROM 128K: above the 64 KB window reads FFh", d === 8'hFF);
	rd_byte(24'h020000, 2'd3, d);
	check("EEPROM 128K: 128 KB capacity mirrors address 0", d === 8'h12);

	// ------------------------------------------------ FRAM 8K
	cfg = T_FRAM8;
	repeat (2) @(posedge clk);
	rdid(id);
	check("FRAM 8K: RDID answers FFh x4", id === 32'hFFFF_FFFF);
	wr_byte(24'h000000, 2'd2, 8'h4D);
	rdsr(s);
	check("FRAM 8K: no WIP after a write", s[0] === 1'b0);
	rd_byte(24'h000000, 2'd2, d);
	check("FRAM 8K: the byte written reads back", d === 8'h4D);
	rd_byte(24'h002000, 2'd2, d);
	check("FRAM 8K: 8 KB aliases its start", d === 8'h4D);

	// ------------------------------------------------ FLASH 256K / 512K / 1M / 8M
	cfg = T_FL256;
	repeat (2) @(posedge clk);
	u_chip.mem[16'h0010] = 8'hFF;
	rdid(id);
	check("FLASH 256K: JEDEC id 20 20 12", id === 32'h202012FF);
	rd_byte(24'h000010, 2'd3, d);
	check("FLASH 256K: a blank part reads FFh", d === 8'hFF);

	cfg = T_FL512;
	repeat (2) @(posedge clk);
	u_chip.mem[16'h0010] = 8'hFF;
	rdid(id);
	check("FLASH 512K: JEDEC id 20 20 13", id === 32'h202013FF);
	rd_byte(24'h000010, 2'd3, d);
	check("FLASH 512K: a blank part reads FFh", d === 8'hFF);

	cfg = T_FL1M;
	repeat (2) @(posedge clk);
	rdid(id);
	check("FLASH 1M: JEDEC id 20 20 14", id === 32'h202014FF);

	cfg = T_FL8M;
	repeat (2) @(posedge clk);
	rdid(id);
	check("FLASH 8M: JEDEC id 20 20 17", id === 32'h202017FF);
	wr_byte(24'h000100, 2'd3, 8'h6F);
	wr_byte(24'h010000, 2'd3, 8'h6F);
	repeat (700) @(posedge clk);
	rd_byte(24'h000100, 2'd3, d);
	check("FLASH 8M: the backed window holds data", d === 8'h6F);
	rd_byte(24'h010000, 2'd3, d);
	check("FLASH 8M: above 64 KB reads FFh", d === 8'hFF);
	rd_byte(24'h800100, 2'd3, d);
	check("FLASH 8M: 8 MB capacity mirrors the window", d === 8'h6F);

	// ------------------------------------------------ probe each part
	// a save image the probe must leave alone
	cfg = T_EEP8;
	u_chip.mem[16'h0000] = 8'h12;
	u_chip.mem[16'h0001] = 8'h34;
	probe_cfg(T_EEP8);
	check("probe: EEPROM 8K -> type 2", pok === 1'b1 && ptype === 4'd2);
	check("probe: 8K capacity found by mirroring", seen_cap === 3'd1);
	check("probe: the save image is restored", 
	      u_chip.mem[16'h0000] === 8'h12 && u_chip.mem[16'h0001] === 8'h34);

	probe_cfg(T_EEP64);
	check("probe: EEPROM 512K (64 KB) -> type 1", pok === 1'b1 && ptype === 4'd1);
	check("probe: 64 KB capacity found by elimination", seen_cap === 3'd3);

	probe_cfg(T_FRAM);
	check("probe: FRAM 32K -> type 5", pok === 1'b1 && ptype === 4'd5);
	check("probe: 32 KB capacity found by mirroring", seen_cap === 3'd2);

	probe_cfg(T_EEP512B);
	check("probe: EEPROM 0.5K -> type 7",
	      pok === 1'b1 && ptype === 4'd7 && seen_status[7:4] === 4'hF);

	u_chip.mem[16'h0000] = 8'h12;
	u_chip.mem[16'h0001] = 8'h34;
	u_chip.mem[16'h005A] = 8'h6B;
	probe_cfg(T_EEP128);
	check("probe: EEPROM 128K -> type 8", pok === 1'b1 && ptype === 4'd8);
	check("probe: 128 KB capacity found with 24-bit reads",
	      seen_cap === 3'd4);
	check("probe: 128K save image is restored",
	      u_chip.mem[16'h0000] === 8'h12 &&
	      u_chip.mem[16'h0001] === 8'h34 &&
	      u_chip.mem[16'h005A] === 8'h6B);

	u_chip.mem[16'h0000] = 8'h45;
	u_chip.mem[16'h0001] = 8'h67;
	probe_cfg(T_FRAM8);
	check("probe: FRAM 8K -> type 9", pok === 1'b1 && ptype === 4'd9);
	check("probe: FRAM 8K capacity found by mirroring", seen_cap === 3'd1);
	check("probe: FRAM 8K save image is restored",
	      u_chip.mem[16'h0000] === 8'h45 && u_chip.mem[16'h0001] === 8'h67);

	// with the FLASH data path real, the probe's signature write and restore now
	// actually land in memory, so a saved image must survive it unchanged
	u_chip.mem[16'h0000] = 8'h9C;
	u_chip.mem[16'h0001] = 8'h3D;
	u_chip.mem[16'h0100] = 8'h5A;
	probe_cfg(T_FL256);
	check("probe: FLASH 256K -> type 10", pok === 1'b1 && ptype === 4'd10);
	check("probe: FLASH 256K id byte is 12h", seen_id[15:8] === 8'h12);

	probe_cfg(T_FL512);
	check("probe: FLASH 512K -> type 3", pok === 1'b1 && ptype === 4'd3);
	check("probe: FLASH capacity from the JEDEC id", seen_id[15:8] === 8'h13);
	check("probe: FLASH signature bytes are restored",
	      u_chip.mem[16'h0000] === 8'h9C && u_chip.mem[16'h0001] === 8'h3D);
	check("probe: FLASH data past signature untouched",
	      u_chip.mem[16'h0100] === 8'h5A);

	probe_cfg(T_FL1M);
	check("probe: FLASH 1M -> type 4", pok === 1'b1 && ptype === 4'd4);
	check("probe: FLASH 1M id byte is 14h", seen_id[15:8] === 8'h14);

	probe_cfg(T_FL8M);
	check("probe: FLASH 8M -> type 11", pok === 1'b1 && ptype === 4'd11);
	check("probe: FLASH 8M id byte is 17h", seen_id[15:8] === 8'h17);

	probe_cfg(4'd0);
	check("probe: Auto = no chip fitted -> none", pok === 1'b1 && ptype === 4'd0);
	check("probe: open bus reads FFh", seen_status === 8'hFF);

	probe_cfg(T_NAND);
	check("probe: NAND is not SPI backup memory -> none",
	      pok === 1'b1 && ptype === 4'd0);
	check("probe: NAND reports no chip present", present === 1'b0);

	// Every OSD row option, through save_type_map into the chip and probe.
	// The expected internal codes are written out from the OSD labels, so a
	// swapped menu order cannot pass by agreeing with the RTL's own table.
	use_map = 1'b1;
	osd = 4'd0;  probe_cfg(osd_cfg);
	check("OSD 0 Auto -> none", pok === 1'b1 && ptype === 4'd0);
	osd = 4'd1;  probe_cfg(osd_cfg);
	check("OSD 1 EEPROM 0.5K -> 7", pok === 1'b1 && ptype === 4'd7);
	osd = 4'd2;  probe_cfg(osd_cfg);
	check("OSD 2 EEPROM 8K -> 2", pok === 1'b1 && ptype === 4'd2);
	osd = 4'd3;  probe_cfg(osd_cfg);
	check("OSD 3 EEPROM 512K -> 1", pok === 1'b1 && ptype === 4'd1);
	osd = 4'd4;  probe_cfg(osd_cfg);
	check("OSD 4 EEPROM 128K -> 8", pok === 1'b1 && ptype === 4'd8);
	osd = 4'd5;  probe_cfg(osd_cfg);
	check("OSD 5 FLASH 256K -> 10", pok === 1'b1 && ptype === 4'd10);
	osd = 4'd6;  probe_cfg(osd_cfg);
	check("OSD 6 FLASH 512K -> 3", pok === 1'b1 && ptype === 4'd3);
	osd = 4'd7;  probe_cfg(osd_cfg);
	check("OSD 7 FLASH 1M -> 4", pok === 1'b1 && ptype === 4'd4);
	osd = 4'd8;  probe_cfg(osd_cfg);
	check("OSD 8 FLASH 8M -> 11", pok === 1'b1 && ptype === 4'd11);
	osd = 4'd9;  probe_cfg(osd_cfg);
	check("OSD 9 FRAM 8K -> 9", pok === 1'b1 && ptype === 4'd9);
	osd = 4'd10; probe_cfg(osd_cfg);
	check("OSD 10 FRAM 32K -> 5", pok === 1'b1 && ptype === 4'd5);
	osd = 4'd11; probe_cfg(osd_cfg);
	check("OSD 11 NAND -> none", pok === 1'b1 && ptype === 4'd0);
	osd = 4'd15; probe_cfg(osd_cfg);
	check("OSD 15 unknown -> none", pok === 1'b1 && ptype === 4'd0);

	if (errors == 0) $display("TB SAVE PROBE PASS");
	else             $display("TB SAVE PROBE FAIL (%0d errors)", errors);
	$finish;
end

initial begin
	#40_000_000;
	$display("TB SAVE PROBE FAIL - timeout");
	$finish;
end

endmodule
