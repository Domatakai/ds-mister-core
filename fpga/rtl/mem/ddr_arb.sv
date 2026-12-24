//============================================================================
// NDS MiSTer -- DDR3 request arbiter (cart ROM, 32 MB pak, firmware flash)
//
// The framework DDR3 port carries one transaction at a time, and
// ddr_bus_bridge enforces that with a level handshake: a requester holds
// req until ack, and the bridge holds ack until req drops. Three requesters
// share it here -- the cart slot streaming ROM lines, a 32 MB slot-2
// expansion pak answering the CPU, and the firmware flash image -- so the
// grant is held for the whole handshake and the three sides take turns,
// which keeps none of them from starving another.
//============================================================================
module ddr_arb (
	input             clk,
	input             reset,

	// requester 0: the cart slot
	input             c_req,
	input             c_wr,
	input      [28:0] c_addr,
	input      [63:0] c_din,
	input       [7:0] c_be,
	output            c_ack,
	output     [63:0] c_dout,
	output            c_busy,

	// requester 1: the slot-2 expansion pak
	input             e_req,
	input             e_wr,
	input      [28:0] e_addr,
	input      [63:0] e_din,
	input       [7:0] e_be,
	output            e_ack,
	output     [63:0] e_dout,
	output            e_busy,

	// requester 2: the firmware flash image
	input             f_req,
	input             f_wr,
	input      [28:0] f_addr,
	input      [63:0] f_din,
	input       [7:0] f_be,
	output            f_ack,
	output     [63:0] f_dout,
	output            f_busy,

	// ---- to ddr_bus_bridge ----
	output reg        req,
	output reg        req_wr,
	output reg [28:0] req_addr,
	output reg [63:0] req_din,
	output reg  [7:0] req_be,
	input             ack,
	input             busy,
	input      [63:0] dout
);

localparam [1:0] G_NONE = 2'd0, G_CART = 2'd1, G_EXP = 2'd2,
                 G_FW = 2'd3;

reg [1:0] granted = G_NONE;
// next requester to prefer: 0 cart, 1 pak, 2 firmware (rotates after a grant)
reg [1:0] rr = 2'd1;

wire gnt_c = (granted == G_CART);
wire gnt_e = (granted == G_EXP);
wire gnt_f = (granted == G_FW);

always @(posedge clk) begin
	if (reset) begin
		granted <= G_NONE;
		rr      <= 2'd1;
	end else if (granted == G_NONE) begin
		case (rr)
		2'd0: begin
			if (c_req)      begin granted <= G_CART; rr <= 2'd1; end
			else if (e_req) begin granted <= G_EXP;  rr <= 2'd2; end
			else if (f_req) begin granted <= G_FW;   rr <= 2'd0; end
		end
		2'd1: begin
			if (e_req)      begin granted <= G_EXP;  rr <= 2'd2; end
			else if (f_req) begin granted <= G_FW;   rr <= 2'd0; end
			else if (c_req) begin granted <= G_CART; rr <= 2'd1; end
		end
		default: begin
			if (f_req)      begin granted <= G_FW;   rr <= 2'd0; end
			else if (c_req) begin granted <= G_CART; rr <= 2'd1; end
			else if (e_req) begin granted <= G_EXP;  rr <= 2'd2; end
		end
		endcase
	end else if (gnt_c && !c_req) begin
		granted <= G_NONE;
	end else if (gnt_e && !e_req) begin
		granted <= G_NONE;
	end else if (gnt_f && !f_req) begin
		granted <= G_NONE;
	end
end

always @(*) begin
	req      = gnt_c ? c_req  : gnt_e ? e_req  : gnt_f ? f_req  : 1'b0;
	req_wr   = gnt_c ? c_wr   : gnt_e ? e_wr   : f_wr;
	req_addr = gnt_c ? c_addr : gnt_e ? e_addr : f_addr;
	req_din  = gnt_c ? c_din  : gnt_e ? e_din  : f_din;
	req_be   = gnt_c ? c_be   : gnt_e ? e_be   : f_be;
end

assign c_ack  = gnt_c && ack;
assign e_ack  = gnt_e && ack;
assign f_ack  = gnt_f && ack;
// dout is the bridge's line whichever side asked for it. Every requester
// only takes data when its own ack fires, and ack is gated by the grant,
// so a foreign line is never read by the wrong one.
assign c_dout = dout;
assign e_dout = dout;
assign f_dout = dout;
// busy is not just the bridge's: a requester holds its request until busy
// falls, so one that is waiting for the grant has to look busy. Reporting
// "not busy" there would let a requester cancel one it never got served
// and then wait for an ack that is never coming.
assign c_busy = gnt_c ? busy : c_req;
assign e_busy = gnt_e ? busy : e_req;
assign f_busy = gnt_f ? busy : f_req;

endmodule
