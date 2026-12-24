//============================================================================
// NDS MiSTer Test — firmware flash image storage (OSD F5 -> DDR3)
//
// The DS carries a 256 KB serial flash (M45PE20). The real BIOS reads it
// over SPI from 0x00000..0x3FFFF: header, wifi data, firmware code and the
// two user-settings blocks at 0x3FE00/0x3FF00.
//
// The image loaded through the OSD (F5 -> firmware.bin) lives in spare DDR3,
// past the four 64 MB cart slots and the 32 MB expansion pak:
//   lines 0x240_0000..0x240_7FFF  (256 KB = 32,768 8-byte lines)
// The loader streams WIDE=1 words and writes each 16-bit word with DDR3
// byte enables; the HPS pauses (dl_wait) while DDR3 takes each word. This
// keeps the loader to one 16-bit holding register instead of four words.
//
// The read port serves one byte per request from a direct DDR3 read: the
// byte's full address is latched for the handshake, and the returned line
// is reduced to the selected byte, held until the address changes. There is
// no multi-line cache, so the port needs one 18-bit address register rather
// than a 64-bit line and its tag. `fw_ok` clears on reset and on a new
// image's first word, and rises only after the last word (0x3FFFE) has been
// written to DDR3.
//============================================================================
module fw_flash (
	input              clk,
	input              reset,

	// OSD F5 loader (WIDE=1: two bytes per word, address in bytes, step 2)
	input              dl,
	input              dl_wr,
	input      [26:0]  dl_addr,
	input      [15:0]  dl_data,
	output             dl_wait,

	// image read port (one byte per request, from nds_spi)
	input      [17:0]  rd_addr,
	input              rd_req,
	output reg  [7:0]  rd_data,
	output             rd_valid,
	output reg         fw_ok = 1'b0,

	// DDR3 requester (ddr_arb; request held until ack)
	output reg         d_req = 1'b0,
	output reg         d_wr = 1'b0,
	output     [28:0]  d_addr,
	output     [63:0]  d_din,
	output     [7:0]   d_be,
	input              d_ack,
	input      [63:0]  d_dout
);

// 256 MB of cart slots (lines 0x000_0000..0x1FF_FFFF) and the 32 MB pak
// (0x200_0000..0x23F_FFFF) sit below this region. The base's low 15 bits
// are zero, so the line number is the low half of the DDR3 address.
localparam [28:0] FW_LINE_BASE = 29'h240_0000;

// One address register serves both directions: only one transaction is in
// flight at a time, and a loader word waits while a read is being served.
reg  [17:0] addr_q   = 18'd0;
reg  [15:0] wr_word  = 16'd0;
reg         wr_pend  = 1'b0;
reg         rd_valid_r = 1'b0;

wire        rd_busy   = d_req && !d_wr;
wire        dl_ok     = dl && dl_wr && (dl_addr[26:18] == 9'd0);
wire        load_go   = dl_ok && !wr_pend && !rd_busy;
wire        new_image = load_go && (dl_addr == 27'd0);
wire        rd_same   = (rd_addr == addr_q[17:0]);

// Byte inside the latched line.
reg  [7:0]  dout_byte;
always @(*) begin
	case (addr_q[2:0])
	3'd0:    dout_byte = d_dout[7:0];
	3'd1:    dout_byte = d_dout[15:8];
	3'd2:    dout_byte = d_dout[23:16];
	3'd3:    dout_byte = d_dout[31:24];
	3'd4:    dout_byte = d_dout[39:32];
	3'd5:    dout_byte = d_dout[47:40];
	3'd6:    dout_byte = d_dout[55:48];
	default: dout_byte = d_dout[63:56];
	endcase
end

assign dl_wait  = wr_pend || rd_busy;
assign rd_valid = fw_ok && rd_valid_r && rd_same;

assign d_addr = {FW_LINE_BASE[28:15], addr_q[17:3]};
assign d_din  = {4{wr_word}};
assign d_be   = d_wr ? (8'h03 << {addr_q[2:1], 1'b0}) : 8'hFF;

always @(posedge clk) begin
	if (reset) begin
		fw_ok      <= 1'b0;
		wr_pend    <= 1'b0;
		rd_valid_r <= 1'b0;
		d_req      <= 1'b0;
		d_wr       <= 1'b0;
		addr_q     <= 18'd0;
	end else begin
		// loader: accept a word whenever no line is waiting for DDR3 and
		// no read handshake owns the shared address register
		if (load_go) begin
			if (dl_addr == 27'd0) begin
				// a new image starts: the old one is no longer complete
				fw_ok      <= 1'b0;
				rd_valid_r <= 1'b0;
			end
			addr_q  <= dl_addr[17:0];
			wr_word <= dl_data;
			wr_pend <= 1'b1;
		end

		// DDR3 handshake: hold the request until the arbiter's ack
		if (d_req) begin
			if (d_ack) begin
				d_req <= 1'b0;
				if (d_wr) begin
					wr_pend <= 1'b0;
					// the last word of the 256 KB map (0x3FFFE)
					if (addr_q[17:3] == 15'h7FFF &&
					    addr_q[2:1] == 2'd3)
						fw_ok <= 1'b1;
				end else begin
					// drop an answer that raced a new image's first
					// word, or one for an address that has moved on
					if (fw_ok && !new_image && rd_same) begin
						rd_data    <= dout_byte;
						rd_valid_r <= 1'b1;
					end
				end
			end
		end else if (wr_pend) begin
			d_wr  <= 1'b1;
			d_req <= 1'b1;
		end else if (fw_ok && rd_req && !load_go &&
		             (!rd_valid_r || !rd_same)) begin
			addr_q     <= rd_addr;
			rd_valid_r <= 1'b0;
			d_wr       <= 1'b0;
			d_req      <= 1'b1;
		end
	end
end

endmodule
