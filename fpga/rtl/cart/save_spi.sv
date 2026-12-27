//============================================================================
// NDS MiSTer Test — emulated SPI backup chip (cart save memory)
//
// GBATEK, *DS Cartridge Backup*: a DS cart's save chip hangs on the AUX SPI
// bus and speaks the SPI command set — WREN, WRDI, RDSR, WRSR, RDID, RD and
// WR, with the address bus 8+1, 16 or 24 bits wide depending on the part.
// This module is that chip, and it is what the core's probe talks to instead
// of trusting the OSD row.
//
// It speaks *bytes*, not bits: the bit shifter belongs to the AUXSPI port,
// and every command below is defined by the byte stream it produces, so the
// port can drive this unchanged once the ARM cores run. A transaction is one
// `cs_n` low stretch; each byte is offered with `slot` and answered two
// cycles later with `resp`, which is the stall a real chip answers with.
//
// Modelled parts, by internal code (the OSD save-type row picks which one
// the cart contains, through save_type_map):
//   1 EEPROM 512K  ST M95512      64 KB, 16-bit address, 128-byte pages
//   2 EEPROM 8K    ST M95640       8 KB, 16-bit address,  32-byte pages
//   3 FLASH 512K   ST 45PE40V6   512 KB, 24-bit address, 256-byte pages
//   4 FLASH 1M     ST 45PE80V6     1 MB, 24-bit address, 256-byte pages
//   5 FRAM 32K     Ramtron FM25L256 32 KB, 16-bit address, no page limit
//   6 NAND         (not SPI backup memory: never present)
//   7 EEPROM 0.5K  ST M95040-W    512 B, 8+1-bit address, 16-byte pages
//   8 EEPROM 128K  Explorers of Sky 128 KB, 24-bit address, 256-byte pages
//   9 FRAM 8K      (GBATEK)        8 KB, 16-bit address, no page limit
//  10 FLASH 256K   ST M45PE20    256 KB, 24-bit address, 256-byte pages
//  11 FLASH 8M     MX25L6445E    8 MB, 24-bit address, 256-byte pages
//
// Data lives in a 64 KB block RAM. Every EEPROM and FRAM part up to 64 KB
// fits whole, and that is what the capacity mirror test needs (an address
// past the chip's end reads back the low address it folds onto). Parts
// larger than 64 KB — EEPROM 128K and the four FLASH sizes — answer their
// identity where GBATEK gives one (FLASH: manufacturer 20h, memory type 20h,
// capacity 12h 256 KB, 13h 512 KB, 14h 1 MB, 17h 8 MB) and back the first
// 64 KB of their address space in the same RAM: programmed bytes read back,
// the page wrap is enforced, and the FLASH sector/chip erase writes FFh over
// the window. Above 64 KB their backed window reads FFh and drops programs,
// which is a documented truncation rather than silently aliasing onto low
// memory; addresses past the part's capacity still fold onto the mirror the
// probe measures.
//
// The 0.5K EEPROM uses the 8+1-bit protocol: the ninth address bit travels
// in bit 3 of the command (03h/02h low half, 0Bh/0Ah high half), followed by
// one address byte. Its status register has bits 4..7 tied to one, which is
// the F0h pattern the probe uses to tell it from the 16-bit parts.
//
// Status register (GBATEK): bit 7 SRWD, bits 6..4 000 (1111 on the 0.5K),
// bits 3..2 WP, bit 1 WEL, bit 0 WIP. FRAM never raises WIP; EEPROM and
// FLASH do, which is the one bit that tells FRAM from EEPROM over the bus.
// The program time is scaled (512 cycles, ~10 us) rather than the real few
// milliseconds.
//============================================================================
module save_spi (
	input             clk,
	input             reset,

	input      [3:0]  cfg,      // internal save code: which part is fitted
	input             cs_n,     // chip select, low for a whole transaction
	input      [7:0]  din,      // MOSI byte for this slot
	input             slot,     // one-cycle: shift a byte through the chip
	output reg [7:0]  dout,     // MISO byte, valid with `resp`
	output reg        resp,     // one cycle of answer latency
	output     [7:0]  status_o, // live status register (diagnostics)
	output            present,  // a chip is fitted for this type

	// Save-file ports (see save_file): a .sav load or SD image load writes
	// bytes here through the chip's write port.
	input             ld_we,
	input      [15:0] ld_addr,
	input      [7:0]  ld_byte,
	output            wrote,    // one cycle: the chip programmed a byte

	// Save-file read port: the file engine owns the chip's one read port
	// while it fills a save sector. The read address is registered at the RAM.
	input             up_en,
	input      [15:0] up_addr,
	output     [7:0]  up_data
);

	localparam [3:0] T_EEP64 = 4'd1, T_EEP8 = 4'd2,
	                 T_FL512 = 4'd3, T_FL1M = 4'd4, T_FRAM32 = 4'd5,
	                 T_NAND = 4'd6, T_EEP512B = 4'd7, T_EEP128 = 4'd8,
	                 T_FRAM8 = 4'd9, T_FL256 = 4'd10, T_FL8M = 4'd11;

	wire is_flash  = (cfg == T_FL256) || (cfg == T_FL512) ||
	                 (cfg == T_FL1M)  || (cfg == T_FL8M);
	wire is_fram   = (cfg == T_FRAM8) || (cfg == T_FRAM32);
	wire is_eep    = (cfg == T_EEP64) || (cfg == T_EEP8) ||
	                 (cfg == T_EEP512B) || (cfg == T_EEP128);
	wire is_eep512 = (cfg == T_EEP512B);
	wire is_eep128 = (cfg == T_EEP128);
	assign present = is_flash | is_eep | is_fram;

	// capacity in bytes, and the mask its addresses fold through
	wire [23:0] cap = (cfg == T_EEP512B) ? 24'h000200 :
	                  (cfg == T_EEP8)    ? 24'h002000 :
	                  (cfg == T_FRAM8)   ? 24'h002000 :
	                  (cfg == T_FRAM32)  ? 24'h008000 :
	                  (cfg == T_EEP64)   ? 24'h010000 :
	                  (cfg == T_EEP128)  ? 24'h020000 :
	                  (cfg == T_FL256)   ? 24'h040000 :
	                  (cfg == T_FL512)   ? 24'h080000 :
	                  (cfg == T_FL1M)    ? 24'h100000 :
	                  (cfg == T_FL8M)    ? 24'h800000 : 24'd0;
	wire [23:0] cap_mask = cap - 24'd1;

	// page size - 1: EEPROM and FLASH wrap a write inside one page, FRAM has
	// no pages at all
	wire [15:0] page_mask = (cfg == T_EEP512B) ? 16'd15 :
	                        (cfg == T_EEP8)    ? 16'd31 :
	                        (cfg == T_EEP64)   ? 16'd127 :
	                        (is_eep128 || is_flash) ? 16'd255 : 16'd0;
	wire [2:0]  naddr = is_eep512 ? 3'd1 :
	                    (is_flash || is_eep128) ? 3'd3 : 3'd2; // address bytes

	// FLASH window and erase engine. Only the first 64 KB of a part larger
	// than that is backed by the block RAM; above it the part answers FFh
	// and drops programs, so a truncated image stays predictable.
	reg         rd_win   = 1'b1;   // the staged byte came from inside the window
	reg         win_sel  = 1'b1;   // window flag for the byte being fetched
	reg         erasing  = 1'b0;
	reg  [15:0] e_addr   = 16'd0;
	reg  [15:0] e_last   = 16'd0;
	reg  [1:0]  erase_kind = 2'd0; // 0 4 KB, 1 32 KB, 2 64 KB, 3 whole window
	reg         erase_pend = 1'b0;

	//------------------------------------------------------------------
	// save data: simple dual-port block RAM, read and write every cycle
	//------------------------------------------------------------------
	// a blank part reads FFh, like an erased flash or a factory-fresh FRAM.
	// The contents come from a file rather than an `initial` loop over all
	// 65,536 bytes: Quartus refuses to elaborate a loop that long ("must
	// terminate within 5000 iterations"), and a file is the supported way to
	// initialise an inferred RAM anyway — the hex is what the part powers up
	// with, so it is identical in simulation and on the board.
	// tools/gen_save_blank.py writes it.
	reg  [7:0]  mem [0:65535];
	initial $readmemh("rtl/cart/save_blank.hex", mem);
	reg  [15:0] ridx = 0;
	reg  [7:0]  mout = 8'hFF;
	// One registered read port: the address mux feeds a register, and that
	// register feeds the RAM. Upload owns the address while up_en is high,
	// the chip owns it otherwise.
	wire [15:0] read_addr = up_en ? up_addr : ridx;
	reg  [15:0] raddr = 16'd0;
	assign up_data = mout;

	reg         wr_en = 0;
	reg  [15:0] wr_idx = 0;
	reg  [7:0]  wr_byte = 0;

	assign wrote = wr_en;

	// Writes and each read are in their own clocked block. That is the form
	// Quartus infers as a plain RAM: one block holding both a write and two
	// reads made it build pass-through logic for the read-during-write case,
	// which is what pushed the design past the device's combinational-node
	// limit (83,984 against 83,820 measured with it). The write port still
	// takes a save load first, then an erase walk, then a chip program.
	always @(posedge clk) begin
		if (ld_we)        mem[ld_addr]      <= ld_byte;
		else if (erasing) mem[e_addr[15:0]] <= 8'hFF;
		else if (wr_en)   mem[wr_idx]       <= wr_byte;
	end

	always @(posedge clk) raddr <= read_addr;
	always @(posedge clk) mout <= mem[raddr];

	//------------------------------------------------------------------
	// status register and program timing
	//------------------------------------------------------------------
	reg         wel = 0;
	reg         wip = 0;
	reg  [1:0]  wp = 0;
	reg  [9:0]  wcnt = 0;
	wire [3:0]  sr_hi = is_eep512 ? 4'hF : 4'h0;
	wire [7:0]  sr = {sr_hi, wp, wel, wip};
	assign status_o = sr;

	//------------------------------------------------------------------
	// transaction state
	//------------------------------------------------------------------
	reg  [7:0]  cmd = 8'hFF;
	reg  [1:0]  ph = 2'd0;      // 0 command, 1 address, 2 data, 3 discard
	reg  [2:0]  aleft = 3'd0;   // address bytes still to come
	reg  [23:0] addr = 24'd0;
	reg  [1:0]  idleft = 2'd0;
	reg         wrpend = 0;     // this transaction has written data
	reg  [7:0]  rd_byte = 8'hFF;

	reg         cs_d = 1'b1;
	reg  [2:0]  pf = 3'd0;      // read prefetch pipeline: one stage for raddr
	reg  [7:0]  ans_p = 8'hFF;
	reg         stage = 1'b0;

	// effective address inside the backed window: capped for mirrors, and
	// inside the 64 KB RAM only while the high byte is zero
	wire [23:0] eff_cur = addr & cap_mask;
	wire [15:0] idx_cur = eff_cur[15:0];
	wire        win_cur = (eff_cur[23:16] == 8'd0);

	// address after an address byte: the 0.5K part takes one byte and its
	// ninth bit from command bit 3, the others shift MSB first
	wire [23:0] addr_step = is_eep512 ? {15'd0, cmd[3], din}
	                                  : {addr[15:0], din};
	wire [23:0] eff_step  = addr_step & cap_mask;
	wire [15:0] idx_step  = eff_step[15:0];
	wire        win_step  = (eff_step[23:16] == 8'd0);

	wire [23:0] addr_inc  = addr + 24'd1;
	wire [23:0] eff_inc   = addr_inc & cap_mask;
	wire [15:0] idx_inc   = eff_inc[15:0];
	wire        win_inc   = (eff_inc[23:16] == 8'd0);

	// erase range: the sector size names its own mask, the chip erase is the
	// whole backed window
	wire [15:0] emask = (erase_kind == 2'd0) ? 16'h0FFF :
	                    (erase_kind == 2'd1) ? 16'h7FFF : 16'hFFFF;
	wire [15:0] ebase = (erase_kind == 2'd3) ? 16'd0
	                                         : ({8'd0, addr_step[15:0]} & ~emask);
	wire [15:0] elast = (erase_kind == 2'd3) ? 16'hFFFF
	                                         : ({8'd0, addr_step[15:0]} | emask);
	wire        erase_go = erase_pend &&
	                       (erase_kind == 2'd3 || (ph == 2'd1 && aleft == 3'd1));

	// the address after this one: inside one page for EEPROM and FLASH,
	// straight on for FRAM, which has no pages
	wire [15:0] wr_wrap  = (page_mask == 16'd0) ? (addr[15:0] + 16'd1) :
	                       ((addr[15:0] & ~page_mask) | ((addr[15:0] + 16'd1) & page_mask));

	// RDID: manufacturer, memory type, capacity, then FFh. EEPROM and FRAM
	// do not answer RDID at all, they leave the bus pulled high.
	wire [7:0] id_cap = (cfg == T_FL256) ? 8'h12 :
	                    (cfg == T_FL512) ? 8'h13 :
	                    (cfg == T_FL1M)  ? 8'h14 :
	                    (cfg == T_FL8M)  ? 8'h17 : 8'hFF;
	wire [7:0] id_byte = !is_flash ? 8'hFF :
	                     (idleft == 2'd3) ? 8'h20 :
	                     (idleft == 2'd2) ? 8'h20 :
	                     (idleft == 2'd1) ? id_cap : 8'hFF;

	// the byte this slot is answered with, from the state before the slot.
	// With no chip fitted the bus is pulled high, which is what an open bus
	// reads and what the probe's "nothing here" answer is made of.
	reg [7:0] ans;
	always @(*) begin
		if (!present) begin
			ans = 8'hFF;
		end else if (ph == 2'd2) begin
			case (cmd)
			8'h05:   ans = sr;                        // RDSR
			8'h9F:   ans = id_byte;                   // RDID
			8'h03,
			8'h0B:   ans = rd_win ? rd_byte : 8'hFF;  // RD (0Bh = 0.5K high half)
			default: ans = 8'hFF;
			endcase
		end else ans = 8'hFF;
	end

	// A different part in the cart is a fresh part: nothing of the previous
	// chip's transaction (enable latch, program time, address phase) carries
	// over to it.
	reg  [3:0]  cfg_l = 4'd0;
	wire        part_chg = (cfg != cfg_l);

	always @(posedge clk) begin
		cfg_l  <= reset ? 4'd0 : cfg;
		resp   <= 1'b0;
		wr_en  <= 1'b0;
		cs_d   <= cs_n;

		if (reset || part_chg) begin
			wel    <= 1'b0;
			wip    <= 1'b0;
			wcnt   <= 10'd0;
			cmd    <= 8'hFF;
			ph     <= 2'd0;
			aleft  <= 3'd0;
			addr   <= 24'd0;
			idleft <= 2'd0;
			wrpend <= 1'b0;
			pf     <= 3'd0;
			ridx   <= 16'd0;
			erasing <= 1'b0;
			erase_pend <= 1'b0;
			rd_win <= 1'b1;
			stage  <= 1'b0;
		end

		// program time: WIP stays up until the count runs out. An erase owns WIP
		// for itself and clears it when its byte walk finishes.
		if (wip && !erasing) begin
			if (wcnt != 10'd0) wcnt <= wcnt - 10'd1;
			else               wip  <= 1'b0;
		end

		// answer pipeline: the slot byte is decoded here, the answer is
		// presented with resp two cycles later
		ans_p <= ans;
		if (slot) begin
			stage <= 1'b1;
		end else if (stage) begin
			dout  <= ans_p;
			resp  <= 1'b1;
			stage <= 1'b0;
		end

		// read prefetch: ridx/mout run one byte ahead of the data phase
		if (pf[2]) begin rd_byte <= mout; rd_win <= win_sel; end
		pf <= {pf[1:0], 1'b0};

		// chip select framing
		if (cs_d && !cs_n) begin
			// transaction start
			cmd    <= 8'hFF;
			ph     <= 2'd0;
			aleft  <= 3'd0;
			addr   <= 24'd0;
			idleft <= 2'd0;
			wrpend <= 1'b0;
			pf     <= 3'd0;
		end
		if (!cs_d && cs_n) begin
			// transaction end: a write starts its program time now
			if (wrpend) begin
				wrpend <= 1'b0;
				wel    <= 1'b0;
				if (!is_fram) begin
					wip  <= 1'b1;
					wcnt <= 10'd511;
				end
			end
		end

		if (slot && !cs_n) begin
			case (ph)
			2'd0: begin      // command byte
				cmd <= din;
				case (din)
				8'h06: begin wel <= 1'b1; ph <= 2'd3; end   // WREN
				8'h04: begin wel <= 1'b0; ph <= 2'd3; end   // WRDI
				8'h05: begin ph <= 2'd2; idleft <= 2'd0; end
				8'h9F: begin ph <= 2'd2; idleft <= 2'd3; end
				8'h01: begin ph <= 2'd2; end                // WRSR
				8'h03,
				8'h02: begin ph <= 2'd1; aleft <= naddr; addr <= 24'd0; end
				8'h0B,
				8'h0A: begin
					// 0.5K high-half read/write; other parts discard
					if (is_eep512) begin
						ph <= 2'd1; aleft <= 3'd1; addr <= 24'd0;
					end else ph <= 2'd3;
				end
				8'h20,
				8'h52,
				8'hD8: begin
					if (is_flash) begin
						ph      <= 2'd1;
						aleft   <= 3'd3;
						addr    <= 24'd0;
						erase_kind <= (din == 8'h20) ? 2'd0 : (din == 8'h52) ? 2'd1 : 2'd2;
						erase_pend <= wel;      // an erase without WREN does nothing
					end else ph <= 2'd3;
				end
				8'h60,
				8'hC7: begin             // chip erase: no address, window only
					if (is_flash) begin
						erase_kind <= 2'd3;
						erase_pend <= wel;
						addr    <= 24'd0;
						ph      <= 2'd3;
					end else ph <= 2'd3;
				end
				default: ph <= 2'd3;
				endcase
			end
			2'd1: begin      // address byte, most significant first
				addr <= addr_step;
				if (aleft == 3'd1) begin
					ph      <= 2'd2;
					ridx    <= idx_step;
					pf      <= 3'd1;
					win_sel <= win_step;
				end else begin
					aleft <= aleft - 3'd1;
				end
			end
			2'd2: begin      // data byte
				case (cmd)
				8'h03,
				8'h0B: begin // RD: answer from rd_byte, walk on (inside window)
					addr    <= addr_inc;
					ridx    <= idx_inc;
					pf      <= 3'd1;
					win_sel <= win_inc;
				end
				8'h02,
				8'h0A: begin // WR: store this byte, then the next
					if (cmd == 8'h02 || is_eep512) begin
						if (wel && win_cur) begin
							wr_en   <= 1'b1;
							wr_idx  <= idx_cur;
							wr_byte <= din;
						end
						if (wel) wrpend <= 1'b1;
						addr <= {8'd0, wr_wrap};
					end
				end
				8'h9F: begin // RDID: four bytes, then FFh
					if (idleft != 2'd0) idleft <= idleft - 2'd1;
				end
				8'h01: begin // WRSR: only the two WP bits are writable
					wp <= din[3:2];
				end
				default: ;
				endcase
			end
			default: ;
			endcase
		end

		// erase start: once its three address bytes are in, or at once for a
		// chip erase. The byte walk above then clears the range to FFh.
		if (erase_go) begin
			erasing    <= 1'b1;
			erase_pend <= 1'b0;
			wel        <= 1'b0;
			wip        <= 1'b1;
			e_addr     <= ebase;
			e_last     <= elast;
			ph         <= 2'd3;
		end

		// erase progress, and the WIP release when it lands on the last byte
		if (erasing) begin
			if (e_addr >= e_last) begin
				erasing <= 1'b0;
				wip     <= 1'b0;
			end else begin
				e_addr  <= e_addr + 16'd1;
			end
		end

		if (reset) begin
			resp   <= 1'b0;
			stage  <= 1'b0;
			cmd    <= 8'hFF;
			ph     <= 2'd0;
			aleft  <= 3'd0;
			addr   <= 24'd0;
			idleft <= 2'd0;
			wrpend <= 1'b0;
			wel    <= 1'b0;
			wip    <= 1'b0;
			wcnt   <= 10'd0;
			cs_d   <= 1'b1;
			pf     <= 3'd0;
			wr_en  <= 1'b0;
		end
	end

endmodule
