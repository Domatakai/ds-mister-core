//============================================================================
// NDS MiSTer Test — cart slot testbench
//
//   iverilog -g2012 -o /tmp/tb_cart tb/tb_cart_slot.sv \
//            rtl/cart/cart_slot.sv && vvp /tmp/tb_cart
//
// Drives a simulated .nds download into the line FIFO, models the DDRAM
// handshake with Avalon waitrequest semantics (a write/read is accepted
// only on a cycle with BUSY low), and verifies:
//   - packing of full 64-bit lines and the partial-line tail flush
//     (download size not a multiple of 8 bytes) with byte enables
//   - hold-until-accept: a strobe granted just before BUSY rises must
//     be held, never dropped (regression: a lost write wedged the drain)
//   - header byte 0x14 capacity detection, 32-bit (128 KB << 12 = 512 MB)
//   - CPU window reads, including a request whose accept cycle is
//     covered by BUSY (RD held until the controller takes it)
//   - the pending latch that keeps a request alive across DDR busy
//============================================================================
`timescale 1ns / 1ps

module tb_cart_slot;

reg clk = 0;
always #10 clk = ~clk; // 50 MHz

reg reset = 1;
reg ioctl_download = 0;
reg [26:0] ioctl_addr = 0;
reg [15:0] ioctl_dout = 0;
reg ioctl_wr = 0;
reg [15:0] ioctl_index = 1;
reg [31:0] ioctl_file_ext = 32'hFFFF_FFFF;
reg save_action = 0;
reg img_mounted = 0;
reg img_readonly = 0;
reg [63:0] img_size = 0;
reg sd_ack = 0;
reg [12:0] sd_buff_addr = 0;
reg [15:0] sd_buff_dout = 0;
reg sd_buff_wr = 0;
wire sd_rd, sd_wr;
wire [31:0] sd_lba;
wire [5:0] sd_blk_cnt;
wire [15:0] sd_buff_din;

wire ioctl_wait;
wire [7:0] ddr_burstcnt;
wire [28:0] ddr_addr;
wire [63:0] ddr_din;
wire [7:0] ddr_be;
wire ddr_we, ddr_rd;
reg ddr_busy = 0;
reg ddr_dout_ready = 0;
reg [63:0] ddr_dout = 0;

reg win_req = 0;
reg [25:0] win_addr = 0;
wire win_valid;
wire [15:0] win_data;

reg erase_save = 0;
reg [3:0] save_osd = 0;
wire [3:0] save_type;
save_type_map u_save_type_map (.osd(save_osd), .kind(save_type));
wire save_req, save_wr;
wire [24:0] save_addr;
wire [15:0] save_din;
wire cart_loaded;
wire [31:0] rom_bytes;
wire [31:0] slot_code;
wire save_ready;
reg saw_mem_own = 0;
always @(posedge clk) if (dut.sav_mem_own) saw_mem_own <= 1'b1;

// game slots
reg  [1:0] boot_slot = 2'd0;
reg        slot_clear = 0;
reg  [1:0] hdr_slot = 0;
reg  [3:0] hdr_char = 0;
wire [3:0] slot_valid;
wire [1:0] load_slot;
wire [31:0] slot_caps;
wire [15:0] slot_save;
wire [15:0] slot_save_det;
wire [7:0] hdr_data;
wire [31:0] slot9_entry, slot7_entry;

// the boot entry points the header carries (0x24 ARM9, 0x34 ARM7)
reg  [31:0] entry9_val = 32'h0200_0800;
reg  [31:0] entry7_val = 32'h0238_0000;

// address the controller was given on the last accepted READ
reg [28:0] rd_addr_seen = 0;
always @(posedge clk) if (ddr_rd && !ddr_busy) rd_addr_seen <= ddr_addr;

cart_slot dut (
	.clk(clk), .reset(reset),
	.ioctl_download(ioctl_download), .ioctl_addr(ioctl_addr),
	.ioctl_dout(ioctl_dout), .ioctl_wr(ioctl_wr),
	.ioctl_index(ioctl_index), .ioctl_wait(ioctl_wait),
	.ddr_burstcnt(ddr_burstcnt), .ddr_addr(ddr_addr), .ddr_din(ddr_din),
	.ddr_be(ddr_be), .ddr_we(ddr_we), .ddr_rd(ddr_rd),
	.ddr_busy(ddr_busy), .ddr_dout_ready(ddr_dout_ready), .ddr_dout(ddr_dout),
	.win_req(win_req), .win_addr(win_addr),
	.win_valid(win_valid), .win_data(win_data),
	.erase_save(erase_save), .save_type(save_type),
	.save_action(save_action),
	.img_mounted(img_mounted), .img_readonly(img_readonly),
	.img_size(img_size), .sd_ack(sd_ack),
	.sd_rd(sd_rd), .sd_wr(sd_wr), .sd_lba(sd_lba),
	.sd_blk_cnt(sd_blk_cnt), .sd_buff_addr(sd_buff_addr),
	.sd_buff_dout(sd_buff_dout), .sd_buff_wr(sd_buff_wr),
	.sd_buff_din(sd_buff_din),
	.ioctl_file_ext(ioctl_file_ext),
	.save_ready(save_ready),
	.save_req(save_req), .save_wr(save_wr),
	.save_addr(save_addr), .save_din(save_din), .save_done(1'b0),
	.cart_loaded(cart_loaded), .rom_bytes(rom_bytes), .slot_code(slot_code),
	.boot_slot(boot_slot), .load_slot(load_slot), .slot_valid(slot_valid),
	.slot_clear(slot_clear),
	.hdr_slot(hdr_slot), .hdr_char(hdr_char), .hdr_data(hdr_data),
	.slot_caps(slot_caps), .slot_save(slot_save),
	.slot9_entry(slot9_entry), .slot7_entry(slot7_entry),
	.slot_save_det(slot_save_det)
);

//------------------------------------------------------------------
// behavioral DDR3: accepts strobes only on cycles with !busy
// (Avalon waitrequest), returns lines on read; captures byte enables
//------------------------------------------------------------------
reg [63:0] mem [0:255];
reg  [7:0] mem_be [0:255];
integer wr_beats = 0;
reg     seen_wr = 0;
reg [28:0] first_wr = 0;
integer rd_beats = 0;   // accepted READs: proves a cache hit never asks DDR
always @(posedge clk) begin
	if (ddr_we && !ddr_busy) begin
		mem[ddr_addr[7:0]]    <= ddr_din;
		mem_be[ddr_addr[7:0]] <= ddr_be;
		wr_beats = wr_beats + 1;
		if (!seen_wr) begin
			first_wr <= ddr_addr;
			seen_wr  <= 1;
		end
	end
	ddr_dout_ready <= 0;
	if (ddr_rd && !ddr_busy) begin
		ddr_dout <= mem[ddr_addr[7:0]];
		ddr_dout_ready <= 1;
		rd_beats = rd_beats + 1;
	end
end

// the probe walks the valid slots, so let it finish before reading back
integer wd;
task wait_det;
	input [1:0] s;
	input [3:0] want;
	begin
		wd = 0;
		while (slot_save_det[{s, 2'b00} +: 4] !== {1'b0, want} && wd < 40000) begin
			@(posedge clk);
			wd = wd + 1;
		end
	end
endtask

integer errors = 0;
task check;
	input [8*40:1] name;
	input cond;
	begin
		if (cond !== 1'b1) begin
			$display("FAIL %0s", name);
			errors = errors + 1;
		end else begin
			$display("ok   %0s", name);
		end
	end
endtask

task send_word;
	input [26:0] a;
	input [15:0] d;
	begin
		@(posedge clk);
		ioctl_addr <= a;
		ioctl_dout <= d;
		ioctl_wr   <= 1;
		@(posedge clk);
		ioctl_wr   <= 0;
	end
endtask

// SD save-image host model: mount, and serve sector requests until the
// save_file job ends. A load feeds pat+k into the sector buffer; a save
// only handshakes (the data path is checked in tb_save_file).
task mount_test_image;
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

task serve_sd_job;
	input [15:0] pat;
	integer guard, k;
	reg [15:0] w;
	begin
		guard = 0;
		while (dut.sav_busy === 1'b1 && guard < 400000) begin
			if (sd_rd === 1'b1) begin
				@(negedge clk);
				sd_ack = 1'b1;
				for (k = 0; k < 256; k = k + 1) begin
					w = pat + k[15:0];
					@(negedge clk);
					sd_buff_addr = k[7:0];
					sd_buff_dout = w;
					sd_buff_wr   = 1'b1;
					@(negedge clk);
					sd_buff_wr   = 1'b0;
				end
				repeat (2) @(negedge clk);
				sd_ack = 1'b0;
				@(negedge clk);
			end else if (sd_wr === 1'b1) begin
				@(negedge clk);
				sd_ack = 1'b1;
				repeat (4) @(negedge clk);
				sd_ack = 1'b0;
				@(negedge clk);
			end else begin
				@(negedge clk);
				guard = guard + 1;
			end
		end
	end
endtask

// one-cycle request pulse, then wait for the response
reg [15:0] got;
task win_read;
	input [25:0] a;
	begin
		@(posedge clk);
		win_addr <= a;
		win_req  <= 1;
		@(posedge clk);
		win_req  <= 0;
		wait (win_valid);
		got = win_data;
		@(posedge clk);
	end
endtask

//------------------------------------------------------------------
// game slots: a ROM whose header carries the title in tdat[]
//------------------------------------------------------------------
reg [7:0] tdat [0:11];
reg [7:0] cdat [0:3];    // 0x0C..0x0F: the game code
integer   title_err = 0;

task set_title;
	input [8*12-1:0] s;
	integer k;
	begin
		for (k = 0; k < 12; k = k + 1) tdat[k] = s[8*(11-k) +: 8];
	end
endtask

task set_code;
	input [8*4-1:0] s;
	integer k;
	begin
		for (k = 0; k < 4; k = k + 1) cdat[k] = s[8*(3-k) +: 8];
	end
endtask

// header byte k: 0x00..0x0B from the title, 0x0C..0x0F from the code
function [7:0] hbyte;
	input integer k;
	begin
		hbyte = (k < 12) ? tdat[k] : cdat[k-12];
	end
endfunction

task load_rom;
	input [7:0] cap;      // header byte 0x14: 128 KB << cap
	integer w;
	begin
		@(posedge clk); ioctl_download <= 1;
		// eight words = the 16 header bytes (title + game code), then payload;
		// word at address 0x14 carries the GBATEK capacity byte
		for (w = 0; w < 8; w = w + 1)
			send_word(w * 2, {hbyte(2*w+1), hbyte(2*w)});
		for (w = 8; w < 14; w = w + 1) begin
			if (w == 10) begin
				// 0xFF means the file has no such byte, so leave it out
				if (cap != 8'hFF) send_word(27'h14, {8'h00, cap});
			end else
				send_word(w * 2, 16'hA000 + w[15:0]);
		end
		// header 0x24 / 0x34: the ARM9 and ARM7 entry points, two halfwords each
		send_word(27'h24, entry9_val[15:0]);
		send_word(27'h26, entry9_val[31:16]);
		send_word(27'h34, entry7_val[15:0]);
		send_word(27'h36, entry7_val[31:16]);
		@(posedge clk); ioctl_download <= 0;
		repeat (80) @(posedge clk);
		if (load_slot == boot_slot) begin
			check("ARM9 entry latched from header 0x24", slot9_entry === entry9_val);
			check("ARM7 entry latched from header 0x34", slot7_entry === entry7_val);
		end
	end
endtask

// read a slot's 16 header bytes back through the header port
task check_hdr;
	input [1:0] s;
	integer k;
	reg [7:0] want;
	begin
		hdr_slot = s;
		for (k = 0; k < 16; k = k + 1) begin
			want = hbyte(k);
			hdr_char = k[3:0];
			@(posedge clk);
			if (hdr_data !== want) begin
				$display("  slot %0d char %0d: %02x, expected %02x",
				         s, k, hdr_data, want);
				title_err = title_err + 1;
			end
		end
	end
endtask

integer rd_seen = 0;
integer i;
initial begin
	for (i = 0; i < 256; i = i + 1) begin
		mem[i] = 64'd0;
		mem_be[i] = 8'd0;
	end

	repeat (5) @(posedge clk);
	reset = 0;
	repeat (2) @(posedge clk);

	// --- download with BUSY covering the drain window except one cycle:
	//     the grant lands on the free cycle and the accept cycle is
	//     busy — the strobe must be HELD, not dropped.
	@(posedge clk); ioctl_download <= 1;
	ddr_busy = 1;
	for (i = 0; i < 4; i = i + 1) send_word(i * 2, 16'h1000 + i[15:0]);
	repeat (2) @(posedge clk);
	@(posedge clk); ddr_busy <= 0;  // one cycle visible-low: grant lands here
	@(posedge clk); ddr_busy <= 1;  // accept cycle is busy: must be held
	repeat (4) @(posedge clk);
	@(posedge clk); ddr_busy <= 0;

	// second line + header word (byte 0x14 -> capacity 8 = 256 Mbit)
	for (i = 4; i < 8; i = i + 1) send_word(i * 2, 16'h1000 + i[15:0]);
	send_word(27'h14, 16'h0008); // 128 KB << 8 = 32 MB = 256 Mbit
	@(posedge clk); ioctl_download <= 0;
	repeat (400) @(posedge clk);

	check("download -> 3 DDR lines (2 full + tail)", wr_beats == 3);
	check("line 0 packing {w3,w2,w1,w0}",
		mem[0] === {16'h1003, 16'h1002, 16'h1001, 16'h1000});
	check("line 1 packing {w7,w6,w5,w4}",
		mem[1] === {16'h1007, 16'h1006, 16'h1005, 16'h1004});
	check("full lines carry BE=FF", mem_be[0] === 8'hFF && mem_be[1] === 8'hFF);
	check("tail line flush {0,header word}",
		mem[2] === {48'd0, 16'h0008});
	check("tail line BE=03 (one word)", mem_be[2] === 8'h03);
	check("cart loaded", cart_loaded === 1'b1);
	check("256 Mbit capacity detected", rom_bytes == 32'd33554432);

	// --- window read: byte 4 -> line0 halfword2 = 0x1002
	win_read(26'd4);
	check("window byte 4 -> 0x1002", got === 16'h1002);

	// --- M1 cache: a line is 8 bytes, so byte 6 shares line 0 with byte 4
	//     and must be answered without a second DDR read.
	rd_seen = rd_beats;
	win_read(26'd6);
	check("cached line returns the right halfword", got === 16'h1003);
	check("second read in the same line costs no DDR access",
	      rd_beats === rd_seen);

	// --- window read: byte 8 -> line1 halfword0 = 0x1004
	repeat (4) @(posedge clk);
	win_read(26'd8);
	check("window byte 8 -> 0x1004", got === 16'h1004);

	// --- busy backpressure: request arrives while DDR is busy; the
	//     pending latch must carry it through and answer correctly.
	repeat (4) @(posedge clk);
	ddr_busy = 1;
	@(posedge clk);
	win_addr <= 26'd16;          // line 2: not in the cache, so DDR is used
	win_req  <= 1;
	@(posedge clk);
	win_req  <= 0;
	rd_seen = rd_beats;
	repeat (8) @(posedge clk);
	ddr_busy = 0;
	wait (win_valid);
	check("pending request survives DDR busy", win_data === 16'h0008);
	check("the pending path really did go to DDR", rd_beats === rd_seen + 1);
	@(posedge clk);

	// --- post-grant BUSY: RD is granted with BUSY low, then BUSY
	//     covers the accept cycle — RD must be held, not dropped.
	repeat (4) @(posedge clk);
	@(posedge clk);
	win_addr <= 26'd24;          // line 3: a cold line, so RD is really used
	win_req  <= 1;
	@(posedge clk);        // FSM grants here (ddr_rd goes high)
	win_req  <= 0;
	rd_seen = rd_beats;
	ddr_busy <= 1;         // accept cycle is busy: must be held
	repeat (3) @(posedge clk);
	@(posedge clk); ddr_busy <= 0;
	wait (win_valid);
	check("RD held across post-grant BUSY", win_data === 16'h0000);
	check("the post-grant path really did go to DDR", rd_beats === rd_seen + 1);
	@(posedge clk);

	// --- save master stays idle until M4
	repeat (4) @(posedge clk);
	check("save master idle", save_req === 1'b0 && save_wr === 1'b0);

	// --- second load: capacity byte 0x14 = 12 -> 128 KB << 12 = 512 MB.
	//     A 28-bit rom_bytes would truncate this to 0 (regression).
	@(posedge clk); ioctl_download <= 1;
	send_word(27'h14, 16'h000C);
	@(posedge clk); ioctl_download <= 0;
	repeat (100) @(posedge clk);
	check("reload sets cart_loaded", cart_loaded === 1'b1);
	check("512 MB capacity detected (32-bit)", rom_bytes == 32'd536870912);

	// ------------------------------------------------ game slots
	// Each download lands in its own 64 MB region, its title is taken from
	// the ROM header, and the cart window follows boot_slot. The slot list
	// deliberately survives a core reset, since booting a game resets the
	// core and the menu must still be able to offer the others.
	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	check("clear forgets every slot", slot_valid === 4'd0);
	check("next load goes to slot 0", load_slot === 2'd0);

	save_osd = 4'd6;                // OSD 6 = FLASH 512K for the game loaded
	set_title("FIRST GAME  ");
	set_code("AMCE");
	seen_wr = 0;
	load_rom(8'd8);                  // 32 MB
	check("first game fills slot 0", slot_valid === 4'b0001);
	check("slot 0 download starts at line 0", first_wr === 29'd0);
	title_err = 0; check_hdr(2'd0);
	check("slot 0 title + game code are read back", title_err == 0);
	check("slot 0 keeps its declared size", slot_caps[7:0] === 8'd8);
	check("slot 0 records its save type", slot_save[3:0] === 4'd3);
	// the game code reaches the per-game overclock lookup as a 32-bit key
	check("slot 0 game code reads as AMCE", slot_code === 32'h414D4345);
	wait_det(2'd0, 3'd3);
	check("the probe classifies slot 0's chip as FLASH 512K",
	      slot_save_det[3:0] === 4'd3);

	// --- save image arbiter: the SD save job owns the chip's read port
	//     and memory while it runs. Probe, erase and a new save action wait,
	//     and they recover when the job ends.
	dut.u_chip.mem[16'h0100] = 8'hA1;
	dut.u_chip.mem[16'h0101] = 8'hB2;
	dut.u_chip.mem[16'h0102] = 8'hC3;
	dut.u_chip.mem[16'h0103] = 8'hD4;
	check("SAVE: no image -> save_ready low", save_ready === 1'b0);
	mount_test_image(64'd0, 1'b0); // blank save: ready at once, no load
	repeat (5) @(posedge clk);
	check("SAVE: blank image -> save_ready high", save_ready === 1'b1);
	// a core reset clears the probe verdicts, not the mounted image:
	// after the probe runs again, the save action is available once more
	reset = 1'b1;
	repeat (4) @(posedge clk);
	reset = 1'b0;
	repeat (4) @(posedge clk);
	wait_det(2'd0, 3'd3);
	repeat (4) @(posedge clk);
	check("SAVE: save_ready returns after a core reset", save_ready === 1'b1);
	// a read-only image loads, but Save must stay blocked, also across reset
	mount_test_image(64'd0, 1'b1);
	repeat (5) @(posedge clk);
	check("SAVE: read-only image blocks save_ready", save_ready === 1'b0);
	@(negedge clk); save_action = 1'b1;
	@(negedge clk); save_action = 1'b0;
	repeat (4) @(posedge clk);
	check("SAVE: read-only image ignores the OSD action",
	      dut.sav_busy === 1'b0 && dut.sav_mem_own === 1'b0);
	reset = 1'b1;
	repeat (4) @(posedge clk);
	reset = 1'b0;
	repeat (4) @(posedge clk);
	wait_det(2'd0, 3'd3);
	repeat (4) @(posedge clk);
	check("SAVE: read-only guard survives a core reset", save_ready === 1'b0);
	mount_test_image(64'd0, 1'b0);
	repeat (5) @(posedge clk);
	check("SAVE: writable remount allows Save again", save_ready === 1'b1);
	@(negedge clk); save_action = 1'b1;
	@(negedge clk); save_action = 1'b0;
	#1;
	check("SAVE: OSD action starts the job",
	      dut.sav_busy === 1'b1 && dut.sav_mem_own === 1'b1);
	begin : hold_chip
		integer k;
		reg cs_ok;
		cs_ok = 1'b1;
		for (k = 0; k < 30; k = k + 1) begin
			@(posedge clk);
			if (dut.chip_cs !== 1'b1 || dut.u_chip.cs_n !== 1'b1)
				cs_ok = 1'b0;
		end
		check("SAVE: chip select high, chip reset",
		      cs_ok && dut.chip_reset === 1'b1 && dut.u_chip.ph === 2'd0);
	end
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (20) @(posedge clk);
	check("SAVE: erase blocked during the job",
	      dut.er_own === 1'b0 && dut.er_state === 3'd0 &&
	      dut.u_chip.mem[16'h0100] === 8'hA1);
	save_osd = 4'd7;                // FLASH 1M: needs a new probe
	repeat (100) @(posedge clk);
	check("SAVE: probe waits during the job",
	      dut.probing === 1'b0 && slot_save_det[3:0] === 4'd3);
	serve_sd_job(16'h0000);
	repeat (8) @(posedge clk);
	check("SAVE: job ends, chip released",
	      dut.sav_busy === 1'b0 && dut.chip_reset === 1'b0);
	wait_det(2'd0, 4'd4);
	check("SAVE: probe runs after the job", slot_save_det[3:0] === 4'd4);
	check("SAVE: save_ready high after probe", save_ready === 1'b1);
	save_osd = 4'd6;                // back to FLASH 512K for the erase tests
	wait_det(2'd0, 4'd3);
	check("SAVE: chip classifies again", slot_save_det[3:0] === 4'd3);

	// --- a mounted image loads on its own; the copy owns the memory
	saw_mem_own = 1'b0;
	mount_test_image(64'd512, 1'b0);
	begin : wait_load
		integer k;
		k = 0;
		while (dut.sav_busy !== 1'b1 && k < 1000) begin
			@(posedge clk);
			k = k + 1;
		end
	end
	check("LOAD: mount starts the load job", dut.sav_busy === 1'b1);
	serve_sd_job(16'hBEEF);
	repeat (8) @(posedge clk);
	check("LOAD: pattern bytes land in chip",
	      dut.u_chip.mem[0] === 8'hEF && dut.u_chip.mem[1] === 8'hBE &&
	      dut.u_chip.mem[510] === 8'hEE && dut.u_chip.mem[511] === 8'hBF);
	check("LOAD: load job owns memory and ends",
	      saw_mem_own === 1'b1 && dut.sav_busy === 1'b0);

	// --- erase row: the OSD action runs the chip's real command path.
	//     Slot 0 is FLASH 512K: WREN then chip erase (60h) clears its 64 KB
	//     backed window; the small EEPROM below has no erase command, so it
	//     takes WREN + page WR (02h) of FFh with WIP waits.
	dut.u_chip.mem[0]     = 8'h11;
	dut.u_chip.mem[1234]  = 8'h22;
	dut.u_chip.mem[32767] = 8'h33;
	dut.u_chip.mem[65535] = 8'h44;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (66000) @(posedge clk);
	check("erase row clears the FLASH window to FF",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[1234] === 8'hFF &&
	      dut.u_chip.mem[32767] === 8'hFF && dut.u_chip.mem[65535] === 8'hFF);
	save_osd = 4'd2;                // OSD 2 = EEPROM 8K
	wait_det(2'd0, 3'd2);
	dut.u_chip.mem[8191] = 8'hAA;
	dut.u_chip.mem[8192] = 8'h55;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (170000) @(posedge clk);
	check("erase row stops at the 8 KB EEPROM end",
	      dut.u_chip.mem[8191] === 8'hFF && dut.u_chip.mem[8192] === 8'h55);
	save_osd = 4'd10;               // OSD 10 = FRAM 32K: streaming erase
	wait_det(2'd0, 3'd5);
	dut.u_chip.mem[0]     = 8'h11;
	dut.u_chip.mem[32767] = 8'h22;
	dut.u_chip.mem[32768] = 8'h66;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (100000) @(posedge clk);
	check("erase row streams the 32 KB FRAM to FF",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[32767] === 8'hFF &&
	      dut.u_chip.mem[32768] === 8'h66);
	save_osd = 4'd6;                // OSD 6 = FLASH 512K for the next loads
	wait_det(2'd0, 3'd3);

	set_title("SECOND GAME ");
	set_code("AZEP");
	seen_wr = 0;
	load_rom(8'd20);                 // declares 2^20 KB: clamps to 512 MB
	check("second game fills slot 1", slot_valid === 4'b0011);
	check("slot 1 download is 64 MB higher",
	      first_wr === 29'd8388608);
	title_err = 0; check_hdr(2'd1);
	check("slot 1 title + game code are read back", title_err == 0);
	check("slot 1 size clamps to 512 MB", slot_caps[15:8] === 8'd12);
	check("slot 0 size is untouched by slot 1", slot_caps[7:0] === 8'd8);
	check("slot 1 records its own save type", slot_save[7:4] === 4'd3);
	wait_det(2'd1, 3'd3);
	check("the probe classifies slot 1's chip too", slot_save_det[7:4] === 4'd3);
	check("slot 0 save type is untouched by slot 1", slot_save[3:0] === 4'd3);
	// the mounted image belongs to the most recent F1 load (slot 1), while
	// the boot slot is still 0: Save must stay blocked until the boot slot
	// matches, or it would write slot 0's data into slot 1's file
	check("SAVE: guard blocks save on a different boot slot",
	      save_ready === 1'b0);

	// the OSD row describes the game in the active slot, so it edits that
	// record alone: slot 0 changes, slot 1 keeps what it was given
	save_osd = 4'd10;               // OSD 10 = FRAM 32K
	repeat (4) @(posedge clk);
	check("the OSD row edits the active slot", slot_save[3:0] === 4'd5);
	wait_det(2'd0, 3'd5);
	check("the probe follows the record it was given", slot_save_det[3:0] === 4'd5);
	check("the other slot keeps its save type", slot_save[7:4] === 4'd3);

	set_title("FIRST GAME  ");
	set_code("AMCE");
	title_err = 0; check_hdr(2'd0);
	check("slot 0 keeps its own title", title_err == 0);

	// the cart window follows the chosen slot
	boot_slot = 2'd1;
	repeat (4) @(posedge clk);
	check("SAVE: guard allows save on the last-loaded slot",
	      save_ready === 1'b1);
	win_read(26'd0);
	check("window reads slot 1's region", rd_addr_seen === 29'd8388608);
	set_title("SECOND GAME ");
	check("slot 1 data comes back", got === {tdat[1], tdat[0]});

	// the OSD save-type row edits the game that is running, so slot 1
	// changes and slot 0 keeps what it was given
	save_osd = 4'd11;               // OSD 11 = NAND
	repeat (4) @(posedge clk);
	check("editing the save type follows the active slot",
	      slot_save[7:4] === 4'd6);
	check("the previously active slot is left alone", slot_save[3:0] === 4'd5);

	boot_slot = 2'd0;
	repeat (4) @(posedge clk);
	check("SAVE: guard blocks save after returning to an older slot",
	      save_ready === 1'b0);
	win_read(26'd0);
	check("window reads slot 0 again", rd_addr_seen === 29'd0);

	// a core reset must not empty the slot list
	reset = 1; repeat (4) @(posedge clk); reset = 0;
	repeat (4) @(posedge clk);
	check("slots survive a core reset", slot_valid === 4'b0011);
	set_title("SECOND GAME ");
	set_code("AZEP");
	title_err = 0; check_hdr(2'd1);
	check("titles + codes survive a core reset", title_err == 0);
	check("declared sizes survive a core reset",
	      slot_caps[7:0] === 8'd8 && slot_caps[15:8] === 8'd12);
	check("save types survive a core reset",
	      slot_save[3:0] === 4'd5 && slot_save[7:4] === 4'd6);

	// a file that never presents byte 0x14 leaves the size unknown
	set_title("THIRD GAME  ");
	set_code("AYCE");
	load_rom(8'hFF);
	check("third game fills slot 2", slot_valid === 4'b0111);
	check("a file without 0x14 has no declared size", slot_caps[23:16] === 8'hFF);
	check("the third game records its save type", slot_save[11:8] === 4'd6);
	// NAND is not SPI backup memory: the chip answers nothing, so the probe
	// reports no save type for that slot instead of echoing the OSD row
	wait_det(2'd2, 3'd0);
	check("NAND reports no SPI save chip", slot_save_det[11:8] === 4'd0);

	// with all four slots full the next download overwrites one, so the type
	// detected for that slot described the game that just left: it must be
	// dropped and measured again, not carried over to the new one
	save_osd = 4'd7;                // OSD 7 = FLASH 1M
	set_title("FOURTH GAME ");
	set_code("AZWE");
	load_rom(8'd10);
	check("fourth game fills the last slot", slot_valid === 4'b1111);
	check("the fourth slot records its save type", slot_save[15:12] === 4'd4);

	set_title("FIFTH GAME  ");
	set_code("AVUE");
	load_rom(8'd10);
	check("a full cart overwrites a slot", slot_valid === 4'b1111);
	check("the overwritten slot takes the new record", slot_save[3:0] === 4'd4);
	wait_det(2'd0, 3'd4);
	check("the overwritten slot is probed again", slot_save_det[3:0] === 4'd4);

	// a clear that lands while a probe is running must not leave the probe
	// mid-transaction: the next game still gets classified
	save_osd = 4'd10;               // OSD 10 = FRAM 32K
	set_title("SIXTH GAME  ");
	set_code("ARDE");
	load_rom(8'd10);
	repeat (30) @(posedge clk);     // the probe is a couple of hundred cycles
	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	set_title("SEVENTH GAM");
	set_code("ASXE");
	save_osd = 4'd10;
	load_rom(8'd10);
	wait_det(2'd0, 3'd5);
	check("a probe abandoned by clear does not block the next one",
	      slot_save_det[3:0] === 4'd5);

	// clearing the slots drops the records with them
	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	check("clear drops every save type", slot_save === 16'd0);
	repeat (8) @(posedge clk);
	check("clear drops every detected type", slot_save_det === 16'd0);

	// ------------------------------------------------ new save families
	// Each one is seeded through the OSD row, classified by the probe and
	// cleared through the chip's own command path.
	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);

	save_osd = 4'd1;                // OSD 1 = EEPROM 0.5K (8+1-bit)
	set_title("HALFK GAME  ");
	set_code("AKIE");
	load_rom(8'd8);
	wait_det(2'd0, 4'd7);
	check("the probe classifies EEPROM 0.5K", slot_save_det[3:0] === 4'd7);
	dut.u_chip.mem[0]   = 8'hAA;
	dut.u_chip.mem[255] = 8'hBB;
	dut.u_chip.mem[256] = 8'hCC;
	dut.u_chip.mem[511] = 8'hDD;
	dut.u_chip.mem[512] = 8'hEE;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (40000) @(posedge clk);
	check("erase row clears both 256-byte halves of the 0.5K part",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[255] === 8'hFF &&
	      dut.u_chip.mem[256] === 8'hFF && dut.u_chip.mem[511] === 8'hFF &&
	      dut.u_chip.mem[512] === 8'hEE);

	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	save_osd = 4'd4;                // OSD 4 = EEPROM 128K (24-bit)
	set_title("BIGGAME     ");
	set_code("AOLE");
	load_rom(8'd8);
	wait_det(2'd0, 4'd8);
	check("the probe classifies EEPROM 128K", slot_save_det[3:0] === 4'd8);
	dut.u_chip.mem[0]     = 8'h11;
	dut.u_chip.mem[65535] = 8'h22;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (420000) @(posedge clk);
	check("erase row clears the 64 KB window of the 128K EEPROM",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[65535] === 8'hFF &&
	      dut.chip_status[0] === 1'b0);

	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	save_osd = 4'd9;                // OSD 9 = FRAM 8K
	set_title("FRAM8 GAME  ");
	set_code("AFCJ");
	load_rom(8'd8);
	wait_det(2'd0, 4'd9);
	check("the probe classifies FRAM 8K", slot_save_det[3:0] === 4'd9);
	dut.u_chip.mem[0]    = 8'h33;
	dut.u_chip.mem[8191] = 8'h44;
	dut.u_chip.mem[8192] = 8'h55;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (30000) @(posedge clk);
	check("erase row streams the 8 KB FRAM to FF",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[8191] === 8'hFF &&
	      dut.u_chip.mem[8192] === 8'h55);

	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	save_osd = 4'd5;                // OSD 5 = FLASH 256K
	set_title("FLASH256    ");
	set_code("ABYE");
	load_rom(8'd8);
	wait_det(2'd0, 4'd10);
	check("the probe classifies FLASH 256K", slot_save_det[3:0] === 4'd10);
	dut.u_chip.mem[0]     = 8'h66;
	dut.u_chip.mem[65535] = 8'h77;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (75000) @(posedge clk);
	check("erase row clears the FLASH 256K window",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[65535] === 8'hFF);

	slot_clear = 1;
	repeat (3) @(negedge clk);
	slot_clear = 0;
	repeat (4) @(posedge clk);
	save_osd = 4'd8;                // OSD 8 = FLASH 8M
	set_title("FLASH8M     ");
	set_code("AVAV");
	load_rom(8'd8);
	wait_det(2'd0, 4'd11);
	check("the probe classifies FLASH 8M", slot_save_det[3:0] === 4'd11);
	dut.u_chip.mem[0]     = 8'h88;
	dut.u_chip.mem[65535] = 8'h99;
	@(negedge clk); erase_save = 1;
	@(negedge clk); erase_save = 0;
	repeat (75000) @(posedge clk);
	check("erase row clears the FLASH 8M window",
	      dut.u_chip.mem[0] === 8'hFF && dut.u_chip.mem[65535] === 8'hFF);

	if (errors == 0) $display("tb_cart_slot: PASS");
	else             $display("tb_cart_slot: FAIL (%0d errors)", errors);
	$finish;
end

initial begin
	#50_000_000;
	$display("tb_cart_slot: FAIL — timeout");
	$finish;
end

endmodule
