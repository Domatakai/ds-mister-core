//============================================================================
// NDS MiSTer Test — real hps_io SD save-image timing through cart_slot
//
// Models the framework hps_io SD mailbox and buffer timing (WIDE=1,
// VDNUM=1, BLKSZ=2) beside the real cart_slot, save_file and save_spi. It
// copies the hps_io 0x16/0x17/0x18/0x1c/0x1d decode, the 3-cycle b_wr
// write pipeline and the registered sd_buff_din read. A small HPS bus
// model copies sys_top's GPIO synchronizer and io_strobe/io_ack
// handshake, and drives the same Main register sequences:
//   mount   0x1d image size, then 0x1c disk mount with bit 7 read-only
//   status  0x16 + three zero words (status, dummy, lba low, lba high)
//   load    0x17 command + fast block write (data GPO, data|strobe GPO)
//   save    0x18 command + fast block read (strobe high/low GPO, GPI low)
// The fast block paths run at the minimum legal spacing: 3 clk_sys
// between 0x17 data word strobes (the b_wr pipeline) and 2 clk_sys
// between 0x18 read strobes (the registered sd_buff_din read).
//
//   checks
//   cart     a ROM download creates a probed FLASH 512K slot
//   load     a 600-byte writable image loads through hps_io 0x17 and
//            cart_slot; all 1024 sector bytes match (600 data + FF tail)
//   save     a 64 KB chip pattern is read through hps_io 0x18 in 128
//            sectors; every word and LBA matches
//   readonly a 0x1c read-only mount flows through cart_slot: the image
//            still loads, all 512 bytes match, save_ready stays low and
//            the OSD Save action is ignored; a writable remount clears it
//   spacing  every 0x17 block has 3-clock data strobes and every 0x18
//            block has 2-clock read strobes
//
//   iverilog -g2012 -o /tmp/tb_hps_io_sd tb/tb_hps_io_sd.sv \
//            rtl/cart/cart_slot.sv rtl/cart/save_file.sv \
//            rtl/cart/save_spi.sv rtl/cart/save_probe.sv \
//            rtl/cart/save_type_map.sv
//   vvp /tmp/tb_hps_io_sd
//============================================================================
`timescale 1ns / 1ps

module tb_hps_io_sd;

reg clk = 0;
always #10 clk = ~clk;

reg reset = 1;

//------------------------------------------------------------------
// sys_top HPS GPIO model: two-flop gp_out synchronizer, mailbox select
// and io_strobe/io_ack. io_wait and vs_wait are tied low.
//------------------------------------------------------------------
localparam [31:0] SSPI_STROBE = 32'h0002_0000;
localparam [31:0] SSPI_IO_EN  = 32'h0010_0000;

reg [31:0] gp_out = 32'd0;
reg [31:0] gp_out_d = 32'd0;
reg [31:0] gp_out_r = 32'd0;

always @(posedge clk) begin
	gp_out_r <= gp_out_d;
	gp_out_d <= gp_out;
end

wire io_clk = gp_out_r[17];
wire io_ss0 = gp_out_r[18];
wire io_ss1 = gp_out_r[19];
wire io_ss2 = gp_out_r[20];
wire io_fpga = ~io_ss1 & io_ss0;
wire io_uio  = ~io_ss1 & io_ss2;

reg rack = 1'b0;
reg io_ack = 1'b0;
wire io_strobe = ~rack & io_clk;

always @(posedge clk) begin
	rack   <= io_clk;
	io_ack <= rack;
end

//------------------------------------------------------------------
// hps_io SD timing model: the same mailbox decode and SD buffer
// pipeline as sys/hps_io.sv (WIDE=1, VDNUM=1, BLKSZ=2). It is kept
// local because the vendored hps_io uses forward references that
// Icarus does not elaborate; the timing below is copied from it.
//------------------------------------------------------------------
wire        io_enable = io_uio;
wire [15:0] io_din = gp_out_r[15:0];
wire [15:0] io_dout;

wire        img_mounted;
wire        img_readonly;
wire [63:0] img_size;
wire        sd_ack;
wire [12:0] sd_buff_addr;
wire [15:0] sd_buff_dout;
wire        sd_buff_wr;
wire        sd_rd, sd_wr;
wire [31:0] sd_lba;
wire [5:0]  sd_blk_cnt;
wire [15:0] sd_buff_din;

hps_io_sd_model u_hps_io (
	.clk_sys(clk),
	.io_strobe(io_strobe), .io_enable(io_enable),
	.io_din(io_din), .io_dout(io_dout),
	.img_mounted(img_mounted), .img_readonly(img_readonly),
	.img_size(img_size),
	.sd_lba(sd_lba), .sd_blk_cnt(sd_blk_cnt),
	.sd_rd(sd_rd), .sd_wr(sd_wr), .sd_ack(sd_ack),
	.sd_buff_addr(sd_buff_addr), .sd_buff_dout(sd_buff_dout),
	.sd_buff_din(sd_buff_din), .sd_buff_wr(sd_buff_wr)
);

//------------------------------------------------------------------
// real cart_slot, save_file and save_spi
//------------------------------------------------------------------
reg         ioctl_download = 1'b0;
reg  [26:0] ioctl_addr = 27'd0;
reg  [15:0] ioctl_dout = 16'd0;
reg         ioctl_wr = 1'b0;
reg         save_action = 1'b0;
reg  [3:0]  save_osd = 4'd0;      // set to OSD 6 = FLASH 512K at start

wire [3:0]  save_type;
save_type_map u_save_type_map (.osd(save_osd), .kind(save_type));

wire        ioctl_wait;
wire [1:0]  load_slot;
wire [3:0]  slot_valid;
wire [31:0] slot_caps;
wire [15:0] slot_save;
wire [15:0] slot_save_det;
wire [7:0]  hdr_data;
wire [31:0] slot9_entry, slot7_entry;
wire [7:0]  ddr_burstcnt;
wire [28:0] ddr_addr;
wire [63:0] ddr_din;
wire [7:0]  ddr_be;
wire        ddr_we, ddr_rd;
wire        win_valid;
wire [15:0] win_data;
wire        save_ready;
wire        save_req, save_wr;
wire [24:0] save_addr;
wire [15:0] save_din;
wire        cart_loaded;
wire [31:0] rom_bytes;
wire [31:0] slot_code;

wire        busy, mem_own, ready, img_ro;

cart_slot u_cart (
	.clk(clk), .reset(reset),
	.ioctl_download(ioctl_download), .ioctl_addr(ioctl_addr),
	.ioctl_dout(ioctl_dout), .ioctl_wr(ioctl_wr),
	.ioctl_index(16'd1), .ioctl_wait(ioctl_wait),
	.ddr_burstcnt(ddr_burstcnt), .ddr_addr(ddr_addr), .ddr_din(ddr_din),
	.ddr_be(ddr_be), .ddr_we(ddr_we), .ddr_rd(ddr_rd),
	.ddr_busy(1'b0), .ddr_dout_ready(1'b0), .ddr_dout(64'd0),
	.win_req(1'b0), .win_addr(26'd0),
	.win_valid(win_valid), .win_data(win_data),
	.save_type(save_type),
	.img_mounted(img_mounted), .img_readonly(img_readonly),
	.img_size(img_size), .sd_ack(sd_ack),
	.sd_rd(sd_rd), .sd_wr(sd_wr), .sd_lba(sd_lba),
	.sd_blk_cnt(sd_blk_cnt), .sd_buff_addr(sd_buff_addr),
	.sd_buff_dout(sd_buff_dout), .sd_buff_wr(sd_buff_wr),
	.sd_buff_din(sd_buff_din),
	.ioctl_file_ext(32'hFFFF_FFFF),
	.save_ready(save_ready),
	.save_req(save_req), .save_wr(save_wr),
	.save_addr(save_addr), .save_din(save_din), .save_done(1'b0),
	.cart_loaded(cart_loaded), .rom_bytes(rom_bytes),
	.slot_code(slot_code),
	.boot_slot(2'd0), .load_slot(load_slot), .slot_valid(slot_valid),
	.slot_clear(1'b0),
	.hdr_slot(2'd0), .hdr_char(4'd0), .hdr_data(hdr_data),
	.slot_caps(slot_caps), .slot9_entry(slot9_entry),
	.slot7_entry(slot7_entry), .slot_save(slot_save),
	.slot_save_det(slot_save_det),
	.erase_save(1'b0),
	.save_action(save_action)
);

assign busy    = u_cart.sav_busy;
assign mem_own = u_cart.sav_mem_own;
assign ready   = u_cart.sav_img_ready;
assign img_ro  = u_cart.sav_img_ro;

//------------------------------------------------------------------
// checks
//------------------------------------------------------------------
integer errors = 0;

task check;
	input [8*64:1] name;
	input          cond;
	begin
		if (cond !== 1'b1) begin
			$display("FAIL %0s", name);
			errors = errors + 1;
		end else
			$display("ok   %0s", name);
	end
endtask

// image byte pattern for the 600-byte writable image: FFh past the end
function [7:0] img_byte;
	input integer a;
	begin
		if (a < 600) img_byte = (a * 13 + 8'h21) & 8'hFF;
		else         img_byte = 8'hFF;
	end
endfunction

function [15:0] img_word_at;
	input [31:0] lba;
	input integer k;
	begin
		img_word_at = {img_byte(lba * 512 + 2*k + 1),
		               img_byte(lba * 512 + 2*k)};
	end
endfunction

function [7:0] chip_pat;
	input integer a;
	begin
		chip_pat = (a * 5 + 8'hC3) & 8'hFF;
	end
endfunction

//------------------------------------------------------------------
// HPS register access model. Each gp_out update is one clk_sys.
//------------------------------------------------------------------
function [31:0] gp_in_val;
	begin
		gp_in_val = {1'b0, 2'b00, 1'b0, 7'd0, 1'b0, 2'b01,
		             io_ack, 1'b1, io_dout};
	end
endfunction

task gpo_write;
	input [31:0] v;
	begin
		@(negedge clk);
		gp_out = v;
	end
endtask

task gpi_read;
	output [31:0] v;
	begin
		@(negedge clk);
		v = gp_in_val();
	end
endtask

task hps_enable_io;
	input on;
	reg [31:0] gpo;
	begin
		gpo = gp_out | 32'h8000_0000;
		if (on) gpo = gpo | SSPI_IO_EN;
		else    gpo = gpo & ~SSPI_IO_EN;
		gpo_write(gpo);
	end
endtask

// Main fpga_spi: data, data|strobe, poll ACK high, data, poll ACK low.
task hps_spi_word;
	input  [15:0] w;
	output [15:0] r;
	integer guard;
	reg [31:0] gpo, gpi;
	begin
		gpo = (gp_out & ~(32'h0000_FFFF | SSPI_STROBE)) | {16'd0, w};
		gpo_write(gpo);
		gpo_write(gpo | SSPI_STROBE);
		guard = 0;
		gpi_read(gpi);
		while (gpi[17] !== 1'b1 && guard < 100) begin
			gpi_read(gpi);
			guard = guard + 1;
		end
		if (gpi[17] !== 1'b1) begin
			$display("FAIL HPS ACK high timeout");
			errors = errors + 1;
		end
		gpo_write(gpo);
		guard = 0;
		gpi_read(gpi);
		while (gpi[17] !== 1'b0 && guard < 100) begin
			gpi_read(gpi);
			guard = guard + 1;
		end
		if (gpi[17] !== 1'b0) begin
			$display("FAIL HPS ACK low timeout");
			errors = errors + 1;
		end
		r = gpi[15:0];
	end
endtask

//------------------------------------------------------------------
// exact 0x17/0x18 block spacing monitors (clk_sys period 20 ns)
//------------------------------------------------------------------
reg mon17_active = 1'b0;
reg mon18_active = 1'b0;
integer mon17_count = 0;
integer mon18_count = 0;
integer mon17_err = 0;
integer mon18_err = 0;
integer spacing_17_bad = 0;
integer spacing_18_bad = 0;
integer load17_blocks = 0;
integer read18_blocks = 0;
time last17_t = 0;
time last18_t = 0;

always @(posedge clk) begin
	if (mon17_active && io_strobe &&
	    u_hps_io.cmd[7:0] == 8'h17 && u_hps_io.byte_cnt != 8'd0) begin
		if (mon17_count > 0 && ($time - last17_t) != 60)
			mon17_err = mon17_err + 1;
		last17_t = $time;
		mon17_count = mon17_count + 1;
	end
	if (mon18_active && io_strobe &&
	    u_hps_io.cmd[7:0] == 8'h18 && u_hps_io.byte_cnt != 8'd0) begin
		if (mon18_count > 0 && ($time - last18_t) != 40)
			mon18_err = mon18_err + 1;
		last18_t = $time;
		mon18_count = mon18_count + 1;
	end
end

// Main fpga_spi_fast_block_write: data low, then data|strobe high per
// word. One extra low clk_sys holds the 0x17 data strobes 3 clocks
// apart (the minimum the hps_io b_wr pipeline accepts).
task hps_block_write_image;
	input [31:0] lba;
	integer k;
	reg [31:0] gpo_base;
	begin
		gpo_base = gp_out & ~(32'h0000_FFFF | SSPI_STROBE);
		mon17_active = 1'b1;
		mon17_count = 0;
		mon17_err = 0;
		gpo_write(gpo_base | {16'd0, img_word_at(lba, 0)});
		for (k = 0; k < 256; k = k + 1) begin
			gpo_write(gpo_base | {16'd0, img_word_at(lba, k)} |
			          SSPI_STROBE);
			if (k < 255) begin
				gpo_write(gpo_base |
				          {16'd0, img_word_at(lba, k + 1)});
				@(negedge clk);
			end else begin
				gpo_write(gpo_base |
				          {16'd0, img_word_at(lba, k)});
			end
		end
		repeat (4) @(negedge clk);
		mon17_active = 1'b0;
		load17_blocks = load17_blocks + 1;
		if (mon17_count != 256 || mon17_err != 0)
			spacing_17_bad = spacing_17_bad + 1;
	end
endtask

// Main fpga_spi_fast_block_read: strobe high/low per word. Alternating
// GPO values hold the 0x18 read strobes 2 clocks apart (the minimum the
// registered sd_buff_din read accepts).
reg [15:0] host_words [0:255];
task hps_block_read_sector;
	integer k;
	reg [31:0] gpo_base;
	begin
		gpo_base = gp_out & ~(32'h0000_FFFF | SSPI_STROBE);
		mon18_active = 1'b1;
		mon18_count = 0;
		mon18_err = 0;
		gpo_write(gpo_base | SSPI_STROBE);
		for (k = 0; k < 256; k = k + 1) begin
			gpo_write(gpo_base);
			if (k > 0)
				host_words[k - 1] = io_dout;
			if (k < 255)
				gpo_write(gpo_base | SSPI_STROBE);
		end
		repeat (2) @(negedge clk);
		host_words[255] = io_dout;
		mon18_active = 1'b0;
		read18_blocks = read18_blocks + 1;
		if (mon18_count != 256 || mon18_err != 0)
			spacing_18_bad = spacing_18_bad + 1;
	end
endtask

// Main sd status poll: 0x16 returns status, then dummy and two LBA words.
task hps_poll_status;
	output [15:0] stat;
	output [31:0] lba;
	reg [15:0] dummy, lo, hi;
	begin
		hps_enable_io(1);
		hps_spi_word(16'h0016, stat);
		hps_spi_word(16'h0000, dummy);
		hps_spi_word(16'h0000, lo);
		hps_spi_word(16'h0000, hi);
		lba = {hi, lo};
		hps_enable_io(0);
	end
endtask

// Main mount: 0x1d image size, then 0x1c disk mount with bit 7 readonly.
task hps_mount;
	input [63:0] size;
	input        ro;
	reg [15:0] tmp;
	begin
		hps_enable_io(1);
		hps_spi_word(16'h001d, tmp);
		hps_spi_word(size[15:0], tmp);
		hps_spi_word(size[31:16], tmp);
		hps_spi_word(size[47:32], tmp);
		hps_spi_word(size[63:48], tmp);
		hps_enable_io(0);
		hps_enable_io(1);
		hps_spi_word(16'h001c, tmp);
		hps_spi_word(16'h0001 | (ro ? 16'h0080 : 16'h0000), tmp);
		check("HPS: hps_io latches image info and read-only",
		      img_mounted === 1'b1 && img_size === size &&
		      img_readonly === ro);
		hps_enable_io(0);
		repeat (4) @(negedge clk);
	end
endtask

task pulse_save_action;
	begin
		@(negedge clk);
		save_action = 1'b1;
		@(negedge clk);
		save_action = 1'b0;
	end
endtask

//------------------------------------------------------------------
// minimal ROM download: gives slot 0 a valid record and lets the
// cart's own probe classify the FLASH 512K save chip
//------------------------------------------------------------------
task send_rom_word;
	input [26:0] a;
	input [15:0] d;
	begin
		@(posedge clk);
		ioctl_addr <= a;
		ioctl_dout <= d;
		ioctl_wr   <= 1'b1;
		@(posedge clk);
		ioctl_wr   <= 1'b0;
	end
endtask

integer probe_guard = 0;
task load_slot0_rom;
	integer w;
	begin
		@(posedge clk);
		ioctl_download <= 1'b1;
		for (w = 0; w < 8; w = w + 1)
			send_rom_word(w * 2, 16'hA000 + w[15:0]);
		@(posedge clk);
		ioctl_download <= 1'b0;
		probe_guard = 0;
		while (slot_save_det[3:0] !== 4'd3 && probe_guard < 40000) begin
			@(posedge clk);
			probe_guard = probe_guard + 1;
		end
		check("CART: slot 0 probe finds the FLASH 512K save chip",
		      cart_loaded === 1'b1 && slot_valid[0] === 1'b1 &&
		      slot_save_det[3:0] === 4'd3 && u_cart.probing === 1'b0);
	end
endtask

// Serve SD requests the way Main user_io_poll does: poll 0x16, then move
// one sector through 0x17 (core loads from SD) or 0x18 (core saves to SD).
integer load_sectors = 0;
integer save_lba_err = 0;
integer save_word_err = 0;
integer save_sectors = 0;
reg [31:0] save_expected_lba = 32'd0;

task hps_service;
	input load_mode;
	integer guard, k;
	reg [15:0] stat, dummy, want;
	reg [31:0] lba;
	reg [7:0] op;
	begin
		op = 8'd0;
		guard = 0;
		while (guard < 2000000 &&
		       (load_mode ? (ready !== 1'b1) : (busy === 1'b1))) begin
			hps_poll_status(stat, lba);
			if (stat[15] === 1'b1) begin
				op = stat[1:0];
				if (op === 2'b01) begin
					hps_enable_io(1);
					hps_spi_word(16'h0017, dummy);
					hps_block_write_image(lba);
					hps_enable_io(0);
					load_sectors = load_sectors + 1;
				end else if (op === 2'b10) begin
					hps_enable_io(1);
					hps_spi_word(16'h0018, dummy);
					hps_block_read_sector();
					hps_enable_io(0);
					if (lba !== save_expected_lba)
						save_lba_err = save_lba_err + 1;
					for (k = 0; k < 256; k = k + 1) begin
						want = {chip_pat(lba * 512 + 2*k + 1),
						        chip_pat(lba * 512 + 2*k)};
						if (host_words[k] !== want)
							save_word_err = save_word_err + 1;
					end
					save_sectors = save_sectors + 1;
					save_expected_lba = save_expected_lba + 32'd1;
				end
			end
			guard = guard + 1;
		end
		if (guard >= 2000000) begin
			$display("FAIL HPS service timeout (load=%0d ready=%b busy=%b op=%b)",
			         load_mode, ready, busy, op);
			errors = errors + 1;
		end
	end
endtask

integer k, load_err;

initial begin
	// keep the fake HPS bus idle while hps_io clears its I/O state
	save_osd = 4'd6;
	gp_out = 32'd0;
	repeat (8) @(negedge clk);
	reset = 1'b0;
	repeat (4) @(negedge clk);

	load_slot0_rom();

	// ---------------------------------------------------------- load 0x17
	// 600-byte image: two 512-byte sectors, tail past 600 stays FFh.
	// Pre-fill with A5h so the FFh tail bytes must also be written.
	for (k = 0; k < 65536; k = k + 1)
		u_cart.u_chip.mem[k] = 8'hA5;
	hps_mount(64'd600, 1'b0);
	check("LOAD: mounted image starts the cart load", busy === 1'b1);
	hps_service(1'b1);
	repeat (4) @(negedge clk);
	check("LOAD: two sectors moved over 0x17", load_sectors == 2);
	load_err = 0;
	for (k = 0; k < 1024; k = k + 1)
		if (u_cart.u_chip.mem[k] !== img_byte(k))
			load_err = load_err + 1;
	check("LOAD: all 1024 loaded bytes match (600 data + FF tail)",
	      load_err == 0);
	check("LOAD: writable image reaches save_ready through cart_slot",
	      ready === 1'b1 && save_ready === 1'b1 && img_ro === 1'b0);

	// ---------------------------------------------------------- save 0x18
	// Fill the whole window, save 128 sectors, and check every word.
	for (k = 0; k < 65536; k = k + 1)
		u_cart.u_chip.mem[k] = chip_pat(k);
	save_expected_lba = 32'd0;
	pulse_save_action();
	#1;
	check("SAVE: OSD action starts the job through cart_slot",
	      busy === 1'b1 && mem_own === 1'b1 && save_ready === 1'b0);
	hps_service(1'b0);
	repeat (8) @(negedge clk);
	check("SAVE: all 128 sectors moved over 0x18", save_sectors == 128);
	check("SAVE: every sector LBA matches", save_lba_err == 0);
	check("SAVE: every word matches the chip", save_word_err == 0);
	check("SAVE: job ends and image stays ready",
	      busy === 1'b0 && mem_own === 1'b0 && ready === 1'b1 &&
	      save_ready === 1'b1);

	// ---------------------------------------------------------- read-only
	// The real 0x1c read-only bit must load through cart_slot but block Save.
	hps_mount(64'd512, 1'b1);
	check("RO: read-only image starts the cart load", busy === 1'b1);
	hps_service(1'b1);
	repeat (4) @(negedge clk);
	load_err = 0;
	for (k = 0; k < 512; k = k + 1)
		if (u_cart.u_chip.mem[k] !== img_byte(k))
			load_err = load_err + 1;
	check("RO: read-only image still loads all 512 bytes through 0x17",
	      load_sectors == 3 && ready === 1'b1 && load_err == 0);
	check("RO: cart_slot blocks save_ready for a read-only image",
	      img_ro === 1'b1 && save_ready === 1'b0);
	pulse_save_action();
	repeat (8) @(negedge clk);
	check("RO: cart_slot ignores the OSD Save action",
	      busy === 1'b0 && sd_wr === 1'b0 && mem_own === 1'b0);
	hps_mount(64'd0, 1'b0);
	check("RO: writable remount clears the flag through cart_slot",
	      img_ro === 1'b0 && ready === 1'b1 && save_ready === 1'b1);

	// ---------------------------------------------------------- spacing
	check("SPACING: every 0x17 block used 3-clock data strobes",
	      load17_blocks == 3 && spacing_17_bad == 0);
	check("SPACING: every 0x18 block used 2-clock read strobes",
	      read18_blocks == 128 && spacing_18_bad == 0);

	if (errors == 0) $display("TB HPS IO SD PASS");
	else             $display("TB HPS IO SD FAIL (%0d errors)", errors);
	$finish;
end

endmodule

//------------------------------------------------------------------
// sys/hps_io.sv SD timing subset (WIDE=1, VDNUM=1, BLKSZ=2)
//------------------------------------------------------------------
module hps_io_sd_model (
	input              clk_sys,
	input              io_strobe,
	input              io_enable,
	input      [15:0]  io_din,
	output reg [15:0]  io_dout = 16'd0,
	output reg         img_mounted = 1'b0,
	output reg         img_readonly = 1'b0,
	output reg [63:0]  img_size = 64'd0,
	input      [31:0]  sd_lba,
	input      [5:0]   sd_blk_cnt,
	input              sd_rd,
	input              sd_wr,
	output reg         sd_ack = 1'b0,
	output reg [12:0]  sd_buff_addr = 13'd0,
	output reg [15:0]  sd_buff_dout = 16'd0,
	input      [15:0]  sd_buff_din,
	output reg         sd_buff_wr = 1'b0
);

	reg [2:0]  b_wr = 3'd0;
	reg [15:0] cmd = 16'd0;
	reg  [7:0] byte_cnt = 8'd0;

	// VDNUM=1: sdn is always 0; disk[0] is set only for disk nibble 0.
	wire [15:0] disk = 16'd1 << io_din[11:8];

	always @(posedge clk_sys) begin
		// hps_io SD write pipeline: one sd_buff_wr pulse and one
		// address step, three clocks after each 0x17 data word.
		sd_buff_wr <= b_wr[0];
		if (b_wr[2] && (~&sd_buff_addr))
			sd_buff_addr <= sd_buff_addr + 1'b1;
		b_wr <= b_wr << 1;

		if (~io_enable) begin
			cmd        <= 16'd0;
			byte_cnt   <= 8'd0;
			sd_ack     <= 1'b0;
			io_dout    <= 16'd0;
			img_mounted <= 1'b0;
		end else if (io_strobe) begin
			io_dout <= 16'd0;
			if (byte_cnt != 8'hFF) byte_cnt <= byte_cnt + 8'd1;

			if (byte_cnt == 8'd0) begin
				cmd <= io_din;
				case (io_din[7:0])
				8'h16:
					if (io_din[15:12] == 4'd0)
						io_dout <= {1'b1, sd_blk_cnt, 3'd2, 4'd0,
						            sd_wr, sd_rd};
				8'h17, 8'h18:
					if (io_din[15:12] == 4'd0)
						sd_ack <= disk[0];
				default: ;
				endcase
				sd_buff_addr <= 13'd0;
			end else begin
				case (cmd[7:0])
				8'h16: if (byte_cnt < 8'd4) begin
					case (byte_cnt[1:0])
					2'd2: io_dout <= sd_lba[15:0];
					2'd3: io_dout <= sd_lba[31:16];
					default: ;
					endcase
				end
				8'h17: begin
					sd_buff_dout <= io_din[15:0];
					b_wr <= 3'd1;
				end
				8'h18: begin
					if (~&sd_buff_addr)
						sd_buff_addr <= sd_buff_addr + 1'b1;
					io_dout <= sd_buff_din;
				end
				8'h1c: begin
					img_mounted  <= io_din[0] ? io_din[0] : 1'b1;
					img_readonly <= io_din[7];
				end
				8'h1d: if (byte_cnt < 8'd5)
					img_size[(byte_cnt - 8'd1) * 16 +: 16] <= io_din;
				default: ;
				endcase
			end
		end
	end

endmodule
