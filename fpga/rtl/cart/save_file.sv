//============================================================================
// NDS MiSTer Test — cartridge save file (SD save image)
//
// The save chip (save_spi) holds the cart's backup memory, but it is not a
// file. The HPS mounts the game's save image on SD slot 0 and pulses
// img_mounted; with the S flag on its F1 row the host path is
// /media/fat/saves/NDS/<rom>.sav. This module loads the first 64 KB of that
// image into the chip memory when it is mounted, and writes the whole 64 KB
// window back to the image when the OSD "Save save data" action fires. One
// 512-byte sector is requested at a time (sd_blk_cnt = 0) over hps_io's
// sd_* block interface (sector data moves through its 16-bit buffer port).
//
// A .sav file sent over the ioctl download stream still fills the chip too
// (recognised by its extension, not a guessed index).
//
// One 256 x 16 sector buffer carries a sector between the chip memory and
// the SD byte-level port. The chip's RAM has one read port; this engine owns
// it while filling a save sector. cart_slot holds the chip in reset while
// the engine touches its memory, and blocks probe, erase and a new save
// action while the engine is busy.
//
// The mounted image and its ready state survive a core reset (Main does not
// remount it); a reset during a load restarts the copy from sector 0. While
// a save request is offered, the buffer output is primed on word 0 so the
// host cannot read a stale first word. A read-only mounted image still loads,
// but it refuses every save request until a writable image is mounted.
//============================================================================
module save_file (
	input             clk,
	input             reset,

	// HPS download stream (WIDE=1): a .sav download fills the chip
	input             ioctl_download,
	input      [26:0] ioctl_addr,
	input      [15:0] ioctl_dout,
	input             ioctl_wr,
	input      [31:0] ioctl_file_ext,

	// SD save image (slot 0)
	input             img_mounted,
	input             img_readonly,
	input      [63:0] img_size,
	input             sd_ack,
	output reg        sd_rd = 1'b0,
	output reg        sd_wr = 1'b0,
	output reg [31:0] sd_lba = 32'd0,
	output     [5:0]  sd_blk_cnt,
	input      [12:0] sd_buff_addr,
	input      [15:0] sd_buff_dout,
	input             sd_buff_wr,
	output     [15:0] sd_buff_din,

	// OSD action and job handshake with cart_slot
	input             save_go,    // one-cycle: save the chip to the image
	input             load_go,    // one-cycle: load the mounted image
	output            load_req,   // mounted image has sectors to load
	output            ready,      // image mounted and load finished
	output reg        img_ro = 1'b0, // mounted image is read-only
	output            busy,       // a file job is running
	output            mem_own,    // engine owns the chip memory now

	// chip memory read port (one registered address inside save_spi)
	output            up_en,
	output     [15:0] up_addr,
	input      [7:0]  up_data,

	// save memory write port
	output            ld_we,
	output     [15:0] ld_addr,
	output      [7:0]  ld_byte
);

	//------------------------------------------------------------------
	// 512-byte sector buffer: one simple dual-port 256 x 16 RAM. Port A
	// is write-only (the HPS while loading, this engine while saving);
	// port B is a registered read (this engine while loading, the HPS
	// while saving). sd_buff_addr counts 16-bit words inside the sector.
	//------------------------------------------------------------------
	reg  [15:0] sec_buf [0:255];
	reg  [15:0] buf_q;

	//------------------------------------------------------------------
	// Download path (.sav by extension): same as before, writes pairs of
	// bytes through the save memory write port.
	//------------------------------------------------------------------
	// ".sav" as two 16-bit halves: hps_io fills [31:16] with the extension's
	// first two characters and [15:0] with the next two. ORing 20h folds the
	// case of the three letters for free and leaves '.' alone.
	wire [15:0] e_hi = ioctl_file_ext[31:16] | 16'h2020;
	wire [15:0] e_lo = ioctl_file_ext[15:0]  | 16'h2020;
	wire is_sav = (e_hi == 16'h2E73 && e_lo == 16'h6176) ||
	              (e_hi == 16'h6176 && e_lo == 16'h2E73);
	wire dl     = ioctl_download && is_sav;

	// The chip is backed by 64 KB, so a longer file loads its first 64 KB.
	// Truncating the address here would fold the rest back onto the start and
	// overwrite what was already loaded, so the tail is dropped instead.
	wire in_win = (ioctl_addr[26:16] == 11'd0);

	reg        pend = 1'b0;
	reg [15:0] paddr = 16'd0;
	reg  [7:0] pbyte = 8'hFF;
	reg        dl_we_r = 1'b0;
	reg [15:0] dl_addr_r = 16'd0;
	reg  [7:0] dl_byte_r = 8'hFF;

	always @(posedge clk) begin
		dl_we_r <= 1'b0;
		if (reset) begin
			pend <= 1'b0;
		end else begin
			if (pend) begin
				dl_we_r   <= 1'b1;
				dl_addr_r <= paddr;
				dl_byte_r <= pbyte;
				pend      <= 1'b0;
			end
			if (dl && ioctl_wr && in_win) begin
				dl_we_r   <= 1'b1;
				dl_addr_r <= ioctl_addr[15:0];
				dl_byte_r <= ioctl_dout[7:0];
				pend      <= 1'b1;
				paddr     <= ioctl_addr[15:0] + 16'd1;
				pbyte     <= ioctl_dout[15:8];
			end
		end
	end

	//------------------------------------------------------------------
	// Image mount: latch how many 512-byte sectors to load (0..128).
	// A blank save (no file yet) arrives with img_size == 0: there is
	// nothing to load, so the image is ready at once and the first save
	// creates it (Main's save image grows on sector 0).
	//------------------------------------------------------------------
	reg  img_mounted_d = 1'b0;
	always @(posedge clk) img_mounted_d <= img_mounted;
	wire img_mount_p = img_mounted && !img_mounted_d;

	wire [8:0] mnt_secs = (img_size[63:16] != 48'd0) ? 9'd128 :
	                      ({1'b0, img_size[15:9]} +
	                       (|img_size[8:0] ? 9'd1 : 9'd0));

	//------------------------------------------------------------------
	// Job state machine
	//------------------------------------------------------------------
	localparam [3:0] J_IDLE  = 4'd0, J_LSET  = 4'd1, J_LWAITH = 4'd2,
	                 J_LWAITL = 4'd3, J_LCOPY = 4'd4,
	                 J_SFILL = 4'd5, J_SREQ  = 4'd6,
	                 J_SWAITH = 4'd7, J_SWAITL = 4'd8;
	reg  [3:0] jstate = J_IDLE;
	reg  [6:0] sec    = 7'd0;   // sector 0..127
	reg  [7:0] widx   = 8'd0;   // word 0..255 inside the sector
	reg  [1:0] lb     = 2'd0;   // load copy sub-state
	reg  [1:0] rf     = 2'd0;   // save fill sub-state
	reg  [2:0] waitc  = 3'd0;   // settle after sd_ack falls
	reg  [7:0] lo_byte = 8'hFF;
	reg  [8:0] img_secs = 9'd0;
	reg         load_pending = 1'b0;
	reg         img_ready = 1'b0;

	// registered save-memory write values while copying the buffer
	reg         f_we = 1'b0;
	reg  [15:0] f_addr = 16'd0;
	reg   [7:0] f_byte = 8'hFF;

	assign ld_we   = (jstate == J_LCOPY) ? f_we   : dl_we_r;
	assign ld_addr = (jstate == J_LCOPY) ? f_addr : dl_addr_r;
	assign ld_byte = (jstate == J_LCOPY) ? f_byte : dl_byte_r;

	assign load_req   = load_pending && !ioctl_download && (jstate == J_IDLE);
	assign ready      = img_ready;
	assign busy       = (jstate != J_IDLE);
	assign mem_own    = (jstate == J_LCOPY) || (jstate == J_SFILL);
	assign sd_blk_cnt = 6'd0;
	assign sd_buff_din = buf_q;

	// Save fill reads the chip's RAM through its one read port: two
	// registered cycles (up_addr -> raddr -> mout) then two capture
	// cycles for the low and high byte of the word.
	wire [15:0] fill_base = {sec, widx, 1'b0};
	assign up_en   = (jstate == J_SFILL);
	assign up_addr = fill_base + ((rf == 2'd1 || rf == 2'd2) ? 16'd1 : 16'd0);

	// Sector-buffer port select
	wire        sf_wr     = (jstate == J_SFILL) && (rf == 2'd3);
	wire        buf_we    = sf_wr | sd_buff_wr;
	wire  [7:0] buf_waddr = sf_wr ? widx : sd_buff_addr[7:0];
	wire [15:0] buf_wdata = sf_wr ? {up_data, lo_byte} : sd_buff_dout;
	// Hold the buffer read on word 0 while a save request is offered so
	// word 0 is on sd_buff_din before the host can answer with sd_ack.
	wire        save_prime = (jstate == J_SREQ) || (jstate == J_SWAITH);
	wire  [7:0] buf_raddr = (jstate == J_LCOPY) ? widx :
	                        save_prime ? 8'd0 : sd_buff_addr[7:0];

	always @(posedge clk) begin
		if (buf_we) sec_buf[buf_waddr] <= buf_wdata;
	end
	always @(posedge clk) begin
		buf_q <= sec_buf[buf_raddr];
	end

	always @(posedge clk) begin : job
		if (reset) begin
			jstate       <= J_IDLE;
			sec          <= 7'd0;
			widx         <= 8'd0;
			lb           <= 2'd0;
			rf           <= 2'd0;
			waitc        <= 3'd0;
			lo_byte      <= 8'hFF;
			// Main does not remount the save image on a core reset, so
			// keep img_secs and img_ready; restart an interrupted load.
			load_pending <= (img_secs != 9'd0) && !img_ready;
			sd_rd        <= 1'b0;
			sd_wr        <= 1'b0;
			sd_lba       <= 32'd0;
			f_we         <= 1'b0;
			f_addr       <= 16'd0;
			f_byte       <= 8'hFF;
		end else begin
			f_we <= 1'b0;

			case (jstate)
			J_IDLE: begin
				sd_rd <= 1'b0;
				sd_wr <= 1'b0;
				if (load_go) begin
					load_pending <= 1'b0;
					img_ready    <= 1'b0;
					sec          <= 7'd0;
					waitc        <= 3'd0;
					jstate       <= J_LSET;
				end else if (save_go && !img_ro) begin
					sec          <= 7'd0;
					widx         <= 8'd0;
					rf           <= 2'd0;
					jstate       <= J_SFILL;
				end
			end

			J_LSET: begin
				sd_lba <= {25'd0, sec};
				sd_rd  <= 1'b1;
				jstate <= J_LWAITH;
			end

			J_LWAITH: begin
				if (sd_ack) begin
					sd_rd  <= 1'b0;
					jstate <= J_LWAITL;
				end
			end

			J_LWAITL: begin
				if (!sd_ack) begin
					if (waitc == 3'd7) begin
						waitc  <= 3'd0;
						widx   <= 8'd0;
						lb     <= 2'd0;
						jstate <= J_LCOPY;
					end else waitc <= waitc + 3'd1;
				end else waitc <= 3'd0;
			end

			J_LCOPY: begin
				case (lb)
				2'd0: begin
					// buf_q picks up buf[widx] at this edge
					lb <= 2'd1;
				end
				2'd1: begin
					f_we   <= 1'b1;
					f_addr <= {sec, widx, 1'b0};
					f_byte <= buf_q[7:0];
					lb     <= 2'd2;
				end
				2'd2: begin
					f_we   <= 1'b1;
					f_addr <= {sec, widx, 1'b1};
					f_byte <= buf_q[15:8];
					if (widx == 8'hFF) lb <= 2'd3;
					else begin
						widx <= widx + 8'd1;
						lb   <= 2'd0;
					end
				end
				default: begin // lb == 3: the high byte is written here
					if (({2'b00, sec} + 9'd1) == img_secs) begin
						img_ready <= 1'b1;
						jstate    <= J_IDLE;
					end else begin
						sec    <= sec + 7'd1;
						jstate <= J_LSET;
					end
				end
				endcase
			end

			J_SFILL: begin
				case (rf)
				2'd0: rf <= 2'd1;
				2'd1: rf <= 2'd2;
				2'd2: begin
					lo_byte <= up_data;
					rf      <= 2'd3;
				end
				default: begin // rf == 3: word written to the buffer here
					if (widx == 8'hFF) begin
						jstate <= J_SREQ;
					end else begin
						widx <= widx + 8'd1;
						rf   <= 2'd0;
					end
				end
				endcase
			end

			J_SREQ: begin
				sd_lba <= {25'd0, sec};
				sd_wr  <= 1'b1;
				jstate <= J_SWAITH;
			end

			J_SWAITH: begin
				if (sd_ack) begin
					sd_wr  <= 1'b0;
					jstate <= J_SWAITL;
				end
			end

			J_SWAITL: begin
				if (!sd_ack) begin
					if (waitc == 3'd7) begin
						waitc <= 3'd0;
						if (sec == 7'd127) begin
							jstate <= J_IDLE;
						end else begin
							sec    <= sec + 7'd1;
							widx   <= 8'd0;
							rf     <= 2'd0;
							jstate <= J_SFILL;
						end
					end else waitc <= waitc + 3'd1;
				end else waitc <= 3'd0;
			end

			default: jstate <= J_IDLE;
			endcase
		end

		// A mount pulse is accepted even while reset is held: Main can
		// mount the save image before the core leaves reset.
		if (img_mount_p) begin
			img_ro   <= img_readonly;
			img_secs <= mnt_secs;
			if (mnt_secs == 9'd0) begin
				img_ready    <= 1'b1;
				load_pending <= 1'b0;
			end else begin
				img_ready    <= 1'b0;
				load_pending <= 1'b1;
			end
		end
	end

endmodule
