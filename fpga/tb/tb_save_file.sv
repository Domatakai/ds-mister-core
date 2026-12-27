//============================================================================
// NDS MiSTer Test — cartridge save file (SD save image)
//
// Drives save_file the way hps_io and stock Main do, with the real save_spi
// behind it:
//   load    a .sav download writes both bytes of every word into the chip
//   ignore  a download with any other extension writes nothing
//   ceiling a .sav longer than 64 KB is dropped past the window
//   image   img_mounted with img_size=600 loads two 512-byte sectors over
//           sd_rd/sd_ack/sd_buff_* into the chip; the second sector's tail
//           stays FFh; ready rises when the load ends
//   save    save_go fills the sector buffer from the chip and writes all
//           128 sectors over sd_wr/sd_ack/sd_buff_*; every word matches
//   blank   img_size=0 is ready at once and asks for no load
//   reset   the mounted image stays ready across a core reset, and a reset
//           during a load restarts it from sector 0
//   prime   word 0 is on sd_buff_din while sd_wr is high, before sd_ack
//   readonly a read-only image still loads, but save_go is refused, and
//           the flag survives reset until a writable remount
//
//   iverilog -g2012 -o /tmp/tb_savefile tb/tb_save_file.sv \
//            rtl/cart/save_file.sv rtl/cart/save_spi.sv
//   vvp /tmp/tb_savefile
//============================================================================
`timescale 1ns / 1ps

module tb_save_file;

reg clk = 0;
always #10 clk = ~clk;

reg reset = 1;

// save_file side of the HPS pipe
reg         ioctl_download = 0;
reg  [26:0] ioctl_addr = 0;
reg  [15:0] ioctl_dout = 0;
reg         ioctl_wr = 0;
reg  [31:0] ioctl_file_ext = 32'hFFFF_FFFF;

reg         img_mounted = 0;
reg         img_readonly = 0;
reg  [63:0] img_size = 64'd0;
reg         sd_ack = 0;
reg  [12:0] sd_buff_addr = 0;
reg  [15:0] sd_buff_dout = 0;
reg         sd_buff_wr = 0;
wire        sd_rd, sd_wr;
wire [31:0] sd_lba;
wire  [5:0] sd_blk_cnt;
wire [15:0] sd_buff_din;

reg         save_go = 0;
reg         load_go = 0;
wire        load_req, ready, busy, mem_own, img_ro;
wire        ld_we;
wire [15:0] ld_addr;
wire  [7:0] ld_byte;
wire        chip_wrote;
wire        up_en;
wire [15:0] up_addr;
wire  [7:0] up_data;

// chip side
reg  [3:0] cfg = 4'd1;          // EEPROM 512K (M95512): 16-bit addresses, 64 KB
reg        cs_n = 1, slot = 0;
reg  [7:0] din = 8'h00;
wire [7:0] dout, chip_status;
wire       resp, present;

save_spi u_chip (
	.clk(clk), .reset(reset), .cfg(cfg),
	.cs_n(cs_n), .din(din), .slot(slot),
	.dout(dout), .resp(resp),
	.status_o(chip_status), .present(present),
	.ld_we(ld_we), .ld_addr(ld_addr), .ld_byte(ld_byte),
	.wrote(chip_wrote),
	.up_en(up_en), .up_addr(up_addr), .up_data(up_data)
);

save_file u_file (
	.clk(clk), .reset(reset),
	.ioctl_download(ioctl_download), .ioctl_addr(ioctl_addr),
	.ioctl_dout(ioctl_dout), .ioctl_wr(ioctl_wr),
	.ioctl_file_ext(ioctl_file_ext),
	.img_mounted(img_mounted), .img_readonly(img_readonly),
	.img_size(img_size), .sd_ack(sd_ack),
	.sd_rd(sd_rd), .sd_wr(sd_wr), .sd_lba(sd_lba),
	.sd_blk_cnt(sd_blk_cnt), .sd_buff_addr(sd_buff_addr),
	.sd_buff_dout(sd_buff_dout), .sd_buff_wr(sd_buff_wr),
	.sd_buff_din(sd_buff_din),
	.save_go(save_go), .load_go(load_go),
	.load_req(load_req), .ready(ready), .img_ro(img_ro),
	.busy(busy), .mem_own(mem_own),
	.up_en(up_en), .up_addr(up_addr), .up_data(up_data),
	.ld_we(ld_we), .ld_addr(ld_addr), .ld_byte(ld_byte)
);

integer errors = 0;
task check;
	input [8*56:1] name;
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
// SPI byte driver, the same framing the other save benches use
//------------------------------------------------------------------
reg [7:0] r0;

task xfer;
	input  [7:0] b;
	output [7:0] r;
	integer guard;
	begin
		@(negedge clk);
		din  = b;
		slot = 1;
		@(negedge clk);
		slot = 0;
		guard = 0;
		while (!resp && guard < 16) begin
			@(negedge clk);
			guard = guard + 1;
		end
		r = dout;
		@(negedge clk);
	end
endtask

task beg_txn;
	begin
		@(negedge clk);
		cs_n = 0;
		@(negedge clk);
	end
endtask

task end_txn;
	begin
		@(negedge clk);
		cs_n = 1;
		repeat (3) @(negedge clk);
	end
endtask

task rd1;
	input  [15:0] a;
	output [7:0]  d;
	begin
		beg_txn;
		xfer(8'h03, r0);
		xfer(a[15:8], r0);
		xfer(a[7:0],  r0);
		xfer(8'h00, d);
		end_txn;
	end
endtask

task rd2;
	input  [15:0] a;
	output [7:0]  d0;
	output [7:0]  d1;
	begin
		beg_txn;
		xfer(8'h03, r0);
		xfer(a[15:8], r0);
		xfer(a[7:0],  r0);
		xfer(8'h00, d0);
		xfer(8'h00, d1);
		end_txn;
	end
endtask

// one download word: the HPS presents it with ioctl_wr for a cycle
task word;
	input [26:0] a;
	input [15:0] d;
	begin
		@(negedge clk);
		ioctl_addr = a;
		ioctl_dout = d;
		ioctl_wr   = 1;
		@(negedge clk);
		ioctl_wr   = 0;
		repeat (2) @(negedge clk);
	end
endtask

// image byte pattern for the load test: 600-byte file, FFh after
function [7:0] img_byte;
	input integer a;
	begin
		if (a < 600) img_byte = (a + 8'h21) & 8'hFF;
		else         img_byte = 8'hFF;
	end
endfunction

// save pattern written into the chip before the save test
function [7:0] chip_byte;
	input integer a;
	begin
		chip_byte = (a ^ 8'hA5) & 8'hFF;
	end
endfunction

//------------------------------------------------------------------
// host model: mount, load_go, serve sector loads, serve sector saves
//------------------------------------------------------------------
task mount_image;
	input [63:0] size;
	input        ro;
	begin
		@(negedge clk);
		img_size     = size;
		img_readonly = ro;
		img_mounted  = 1'b1;
		@(negedge clk);
		img_mounted = 1'b0;
		@(negedge clk);
	end
endtask

task pulse_load_go;
	begin
		@(negedge clk);
		load_go = 1'b1;
		@(negedge clk);
		load_go = 1'b0;
	end
endtask

task pulse_save_go;
	begin
		@(negedge clk);
		save_go = 1'b1;
		@(negedge clk);
		save_go = 1'b0;
	end
endtask

// hps_io's 0x17 block write: one sd_buff_wr pulse per 16-bit word
task host_load_sector;
	input [31:0] lba;
	integer k, guard;
	reg [15:0] w;
	begin
		guard = 0;
		while (sd_rd !== 1'b1 && guard < 4000) begin
			@(negedge clk);
			guard = guard + 1;
		end
		check("LOAD: core requests the sector", sd_rd === 1'b1);
		check("LOAD: lba names the sector", sd_lba === lba);
		check("LOAD: one sector per request", sd_blk_cnt === 6'd0);
		@(negedge clk);
		sd_ack = 1'b1;
		guard = 0;
		while (sd_rd === 1'b1 && guard < 20) begin
			@(negedge clk);
			guard = guard + 1;
		end
		check("LOAD: sd_rd clears on sd_ack", sd_rd === 1'b0);
		for (k = 0; k < 256; k = k + 1) begin
			w = {img_byte(lba * 512 + 2*k + 1), img_byte(lba * 512 + 2*k)};
			@(negedge clk);
			sd_buff_addr = k[7:0];
			sd_buff_dout = w;
			sd_buff_wr   = 1'b1;
			@(negedge clk);
			sd_buff_wr   = 1'b0;
		end
		repeat (4) @(negedge clk);
		sd_ack = 1'b0;
		@(negedge clk);
	end
endtask

// hps_io's 0x18 block read: sample each word after its address is set
integer save_word_err = 0;
task host_save_sector;
	input [31:0] lba;
	integer k, guard;
	reg [15:0] got, want;
	begin
		guard = 0;
		while (sd_wr !== 1'b1 && guard < 20000) begin
			@(negedge clk);
			guard = guard + 1;
		end
		check("SAVE: core offers the sector", sd_wr === 1'b1);
		check("SAVE: lba names the sector", sd_lba === lba);
		check("SAVE: word 0 is primed before sd_ack",
		      sd_buff_din === {chip_byte(lba * 512 + 1), chip_byte(lba * 512)});
		@(negedge clk);
		sd_ack = 1'b1;
		guard = 0;
		while (sd_wr === 1'b1 && guard < 20) begin
			@(negedge clk);
			guard = guard + 1;
		end
		check("SAVE: sd_wr clears on sd_ack", sd_wr === 1'b0);
		for (k = 0; k < 256; k = k + 1) begin
			@(negedge clk);
			sd_buff_addr = k[7:0];
			@(posedge clk);
			#1;
			got = sd_buff_din;
			want = {chip_byte(lba * 512 + 2*k + 1), chip_byte(lba * 512 + 2*k)};
			if (got !== want) save_word_err = save_word_err + 1;
		end
		@(negedge clk);
		sd_ack = 1'b0;
		@(negedge clk);
	end
endtask

task wait_ready;
	integer guard;
	begin
		guard = 0;
		while (ready !== 1'b1 && guard < 20000) begin
			@(posedge clk);
			guard = guard + 1;
		end
		check("JOB: ready rises when the load ends", ready === 1'b1);
	end
endtask

reg [7:0] b0, b1, b2, b3;
integer k;

initial begin
	reset = 1;
	repeat (3) @(negedge clk);
	reset = 0;
	repeat (3) @(negedge clk);
	check("INIT: no image, no request, not ready",
	      ready === 1'b0 && load_req === 1'b0 && busy === 1'b0 &&
	      sd_rd === 1'b0 && sd_wr === 1'b0);

	// ---------------------------------------------------------- .sav load
	ioctl_file_ext = 32'h2E73_6176;      // ".sav"
	ioctl_download = 1;
	word(27'd0, 16'h2211);
	word(27'd2, 16'h4433);
	word(27'd4, 16'hABCD);
	word(27'hFFFE, 16'h1234);
	@(negedge clk);
	ioctl_download = 0;
	repeat (4) @(negedge clk);

	rd1(16'h0000, b0);
	rd1(16'h0001, b1);
	rd1(16'h0002, b2);
	rd1(16'h0003, b3);
	check("SAVE FILE: a .sav load lands in the chip",
	      b0 === 8'h11 && b1 === 8'h22 && b2 === 8'h33 && b3 === 8'h44);

	// ---------------------------------------------------------- read cadence
	rd2(16'h0000, b0, b1);
	rd2(16'h0004, b2, b3);
	check("SAVE FILE: two-byte reads align after extra stage",
	      b0 === 8'h11 && b1 === 8'h22 && b2 === 8'hCD && b3 === 8'hAB);
	rd2(16'hFFFE, b0, b1);
	check("SAVE FILE: read at the end of the 64 KB window",
	      b0 === 8'h34 && b1 === 8'h12);

	// ---------------------------------------------------------- other files
	ioctl_file_ext = 32'h2E6E_6473;      // ".nds"
	ioctl_download = 1;
	word(27'h10, 16'hAAAA);
	@(negedge clk);
	ioctl_download = 0;
	repeat (4) @(negedge clk);
	rd1(16'h0010, b0);
	check("SAVE FILE: a download that is not .sav is ignored", b0 === 8'hFF);

	// ---------------------------------------------------------- 64 KB ceiling
	ioctl_file_ext = 32'h2E73_6176;      // ".sav" again
	ioctl_download = 1;
	word(27'h10000, 16'hDEAD);
	@(negedge clk);
	ioctl_download = 0;
	repeat (4) @(negedge clk);
	rd1(16'h0000, b0);
	rd1(16'h0001, b1);
	check("SAVE FILE: a .sav past 64 KB is dropped, not wrapped",
	      b0 === 8'h11 && b1 === 8'h22);

	// ---------------------------------------------------------- image load
	// 600-byte save: sectors 0 and 1, the tail of sector 1 is FFh
	mount_image(64'd600, 1'b0);
	@(negedge clk);
	check("MOUNT: sectors to load raise load_req", load_req === 1'b1);
	check("MOUNT: ready stays low until the load ends", ready === 1'b0);
	pulse_load_go;
	#1;
	check("LOAD: job starts, chip memory owned", busy === 1'b1);
	host_load_sector(32'd0);
	host_load_sector(32'd1);
	wait_ready;
	repeat (4) @(negedge clk);
	check("LOAD: job ends and load_req stays low",
	      busy === 1'b0 && load_req === 1'b0);
	check("LOAD: engine releases the chip memory", mem_own === 1'b0);
	rd1(16'd0, b0);
	rd1(16'd1, b1);
	rd1(16'd512, b2);
	rd1(16'd599, b3);
	check("LOAD: sector 0 lands in the chip",
	      b0 === img_byte(0) && b1 === img_byte(1));
	check("LOAD: sector 1 lands in the chip",
	      b2 === img_byte(512) && b3 === img_byte(599));
	rd1(16'd600, b0);
	rd1(16'd1023, b1);
	check("LOAD: tail past the file size stays FFh",
	      b0 === 8'hFF && b1 === 8'hFF);

	// ---------------------------------------------------------- reset
	// Main does not remount the save image on a core reset: the mounted
	// image must stay ready, and the save action must still work.
	@(negedge clk); reset = 1'b1;
	repeat (3) @(negedge clk);
	reset = 1'b0;
	repeat (4) @(negedge clk);
	check("RESET: mounted image stays ready",
	      ready === 1'b1 && load_req === 1'b0 && busy === 1'b0);

	// ---------------------------------------------------------- image save
	for (k = 0; k < 65536; k = k + 1)
		u_chip.mem[k] = chip_byte(k);
	pulse_save_go;
	#1;
	check("SAVE: job starts, chip memory owned", busy === 1'b1 && mem_own === 1'b1);
	for (k = 0; k < 128; k = k + 1)
		host_save_sector(k[31:0]);
	repeat (8) @(negedge clk);
	check("SAVE: all 128 sectors match the chip", save_word_err == 0);
	check("SAVE: job ends and releases the chip",
	      busy === 1'b0 && mem_own === 1'b0 && ready === 1'b1);
	check("SAVE: sd_wr and sd_rd are low at idle",
	      sd_wr === 1'b0 && sd_rd === 1'b0);

	// ---------------------------------------------------------- reset mid-load
	mount_image(64'd600, 1'b0);
	@(negedge clk);
	check("RESET: new mount asks for a load",
	      load_req === 1'b1 && ready === 1'b0);
	pulse_load_go;
	#1;
	host_load_sector(32'd0);
	repeat (4) @(negedge clk);
	reset = 1'b1;
	repeat (3) @(negedge clk);
	reset = 1'b0;
	repeat (4) @(negedge clk);
	check("RESET: interrupted load asks to restart",
	      load_req === 1'b1 && ready === 1'b0);
	pulse_load_go;
	#1;
	host_load_sector(32'd0);
	host_load_sector(32'd1);
	wait_ready;
	repeat (4) @(negedge clk);
	rd1(16'd0, b0);
	rd1(16'd599, b3);
	check("RESET: reload after reset restores both sectors",
	      b0 === img_byte(0) && b3 === img_byte(599));

	// ---------------------------------------------------------- blank image
	mount_image(64'd0, 1'b0);
	repeat (4) @(negedge clk);
	check("MOUNT: a blank save (size 0) is ready at once",
	      ready === 1'b1 && load_req === 1'b0 && busy === 1'b0);

	// ---------------------------------------------------------- read-only image
	// A read-only mount still loads into the chip, but every save request is
	// refused and the flag survives reset until a writable image is mounted.
	mount_image(64'd600, 1'b1);
	@(negedge clk);
	check("RO: mount latches read-only and asks to load",
	      img_ro === 1'b1 && ready === 1'b0 && load_req === 1'b1);
	pulse_load_go;
	#1;
	host_load_sector(32'd0);
	host_load_sector(32'd1);
	wait_ready;
	repeat (4) @(negedge clk);
	rd1(16'd0, b0);
	rd1(16'd599, b3);
	check("RO: read-only image still loads into the chip",
	      img_ro === 1'b1 && b0 === img_byte(0) && b3 === img_byte(599));
	pulse_save_go;
	@(negedge clk);
	repeat (4) @(negedge clk);
	check("RO: loaded read-only image refuses Save",
	      busy === 1'b0 && sd_wr === 1'b0 && mem_own === 1'b0);
	@(negedge clk); reset = 1'b1;
	repeat (3) @(negedge clk);
	reset = 1'b0;
	repeat (4) @(negedge clk);
	check("RO: read-only flag and ready survive reset",
	      img_ro === 1'b1 && ready === 1'b1);
	mount_image(64'd0, 1'b0);
	repeat (4) @(negedge clk);
	check("RO: writable remount clears the flag",
	      img_ro === 1'b0 && ready === 1'b1);

	if (errors == 0) $display("TB SAVE FILE PASS");
	else             $display("TB SAVE FILE FAIL (%0d errors)", errors);
	$finish;
end

endmodule
