//============================================================================
// NDS MiSTer Test — BIOS ROM images
//
// 16 KB ARM7 BIOS and 16 KB ARM9 BIOS, loaded from the OSD (F3 / F4) and
// read by main_bus in the CPU's own vector window:
//   ARM7  0x00000000..0x00003FFF
//   ARM9  0xFFFF0000..0xFFFF3FFF
// The ARM9 image may be 4 KB (the usual dump) or 16 KB; the ARM7 image must
// be the full 16 KB. `ok` rises when the last word of the accepted size
// arrives and falls on a new image's first word or on reset, so a short or
// restarted transfer cannot look loaded.
//
// Two halfword banks per CPU (low/high 16 bits of each word) so a WIDE=1
// ioctl write lands in one bank with a single write enable. Reads are
// registered so the data is waiting when main_bus S_CPATCH takes it.
//============================================================================
module bios_rom (
	input              clk,
	input              reset,
	// image loader: two bytes (low byte first) at a byte address
	input              dl7_wr,
	input              dl9_wr,
	input      [15:0]  dl_addr,
	input      [15:0]  dl_data,
	// read port: one 32-bit word, registered per image
	input              rd_cpu9,
	input      [13:0]  rd_addr,
	output     [31:0]  rd_data,
	output reg         bios7_ok = 1'b0,
	output reg         bios9_ok = 1'b0
);

reg [15:0] b7_lo [0:4095];
reg [15:0] b7_hi [0:4095];
reg [15:0] b9_lo [0:4095];
reg [15:0] b9_hi [0:4095];

wire [11:0] dl_idx = dl_addr[13:2];
wire [11:0] rd_idx = rd_addr[13:2];

//------------------------------------------------------------------
// Image writes (one halfword per ioctl word; addresses above 16 KB
// are ignored)
//------------------------------------------------------------------
always @(posedge clk) begin
	if (dl7_wr && dl_addr[15:14] == 2'b00) begin
		if (dl_addr[1]) b7_hi[dl_idx] <= dl_data;
		else            b7_lo[dl_idx] <= dl_data;
	end
	if (dl9_wr && dl_addr[15:14] == 2'b00) begin
		if (dl_addr[1]) b9_hi[dl_idx] <= dl_data;
		else            b9_lo[dl_idx] <= dl_data;
	end
end

//------------------------------------------------------------------
// Completion flags
//------------------------------------------------------------------
always @(posedge clk) begin
	if (reset) begin
		bios7_ok <= 1'b0;
		bios9_ok <= 1'b0;
	end else begin
		if (dl7_wr && dl_addr[15:14] == 2'b00) begin
			if (dl_addr == 16'h0000)      bios7_ok <= 1'b0;
			else if (dl_addr == 16'h3FFE) bios7_ok <= 1'b1;
		end
		if (dl9_wr && dl_addr[15:14] == 2'b00) begin
			if (dl_addr == 16'h0000)      bios9_ok <= 1'b0;
			else if (dl_addr == 16'h0FFE || dl_addr == 16'h3FFE)
				bios9_ok <= 1'b1;
		end
	end
end

//------------------------------------------------------------------
// Registered read ports: one simple dual-port RAM per array, like the
// WRAM banks, with the CPU select muxed after the registers. A shared
// conditional read made Quartus leave the arrays as flip-flops.
//------------------------------------------------------------------
reg [31:0] rd7, rd9;
always @(posedge clk) begin
	rd7 <= {b7_hi[rd_idx], b7_lo[rd_idx]};
	rd9 <= {b9_hi[rd_idx], b9_lo[rd_idx]};
end
assign rd_data = rd_cpu9 ? rd9 : rd7;

endmodule
