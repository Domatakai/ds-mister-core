//============================================================================
// NDS MiSTer Test — VRAM bank arbiter (milestone M2)
//
// Nine VRAM banks A..I, controlled by GBATEK's VRAMCNT registers:
//   0x04000240..0x246 A..G, 0x248 H, 0x249 I.
//   [2:0] MST: 0 plain CPU (LCDC), 1 Engine A BG / B BG (H,I),
//              2 Engine A OBJ / B OBJ (I) / ARM7 work RAM (C,D),
//              3 texture/rear-plane image, 4 Engine B BG (C) / OBJ (D),
//              5 extended palette, 6/7 reserved.
//   [4:3] OFS offset field
//   [7]   enable
//
// Bank sizes (GBATEK): A-D 128 KB, E 64 KB, F 16 KB, G 16 KB, H 32 KB,
// I 16 KB = 656 KB. Storage lives in SDRAM behind mem_arbiter at compact
// fixed physical slots, one halfword slot per two bytes.
//
// Window offsets are 24-bit byte addresses (the full 16 MB VRAM area,
// 0x06000000..0x06FFFFFF):
//   plain CPU:  A..I at 0x000000, 0x020000, ... 0x0A0000
//   Engine A BG:  A-D 0x000000 + 0x20000*OFS; E 0; F/G + 0x4000*OFS.0
//                 + 0x10000*OFS.1
//   Engine A OBJ: A/B 0x400000 + 0x20000*OFS.0; E 0x400000; F/G + same
//   Engine B BG:  C(MST4) 0x200000; H(MST1) 0x200000; I(MST1) 0x208000
//   Engine B OBJ: D(MST4) 0x600000; I(MST2) 0x600000
//   3D frame:     first enabled A-D bank with MST=3, 128 KB.
//
// Grant priority: CPU9 > 3D rasterizer > 3D layer read > engine A >
// engine B. One outstanding request at a time. The CPU and rasterizer
// ports are single accesses (`*_ready` pulses with the data); engine A/B
// and the 3D read are bursts.
//============================================================================
module vram_arbiter (
	input            clk,
	input            reset,

	// VRAMCNT writes from main_bus (0..6 A..G, 7 H, 8 I)
	input            reg_we,
	input      [3:0] reg_addr,
	input      [7:0] reg_data,

	// CPU port (main_bus VRAM window, 0x06000000..0x06FFFFFF)
	input            cpu_req,
	input            cpu_wr,
	input     [23:0] cpu_addr,
	input     [15:0] cpu_wdata,
	output reg       cpu_ready,
	output reg [15:0] cpu_rdata,

	// engine A port (reads only): burst streamed back on a_bs_valid
	input            a_req,
	input     [23:0] a_addr,
	input      [7:0] a_len,
	output reg       a_ready,
	output           a_bs_valid,
	output    [15:0] a_bs_data,
	// engine B port (reads only)
	input            b_req,
	input     [23:0] b_addr,
	input      [7:0] b_len,
	output reg       b_ready,
	output           b_bs_valid,
	output    [15:0] b_bs_data,

	// 3D rasterizer port (writes): offset inside the frame buffer
	input            g3_req,
	input     [16:0] g3_addr,
	input     [15:0] g3_wdata,
	output reg        g3_ready,

	// 3D layer read port (engine A compositing): same address space.
	input            g3r_req,
	input     [16:0] g3r_addr,
	input      [7:0] g3r_len,
	output reg        g3r_ready,
	output            g3r_bs_valid,
	output    [15:0] g3r_bs_data,

	// SDRAM master (toward mem_arbiter)
	output reg       v_req,
	output reg       v_wr,
	output reg [24:0] v_addr,
	output reg [15:0] v_wdata,
	output reg [1:0] v_be,
	output reg       v_bst,
	output reg [7:0] v_len,
	output reg [1:0] v_step,
	input            v_ready,
	input     [15:0] v_rdata,
	input            v_bs_valid,
	input     [15:0] v_bs_data
);

localparam [23:0] VRAM_SDRAM_BASE = 24'h60_0000; // after 4MB main RAM @0x20_0000
// Compact bank slots total 0x52000 halfwords; this ceiling leaves a guard
// before the expansion pak SDRAM at 0x700000 (tools/check_memmap.py).
localparam [23:0] VRAM_SDRAM_TOP  = 24'h66_0000;

//------------------------------------------------------------------
// Bank control registers
//------------------------------------------------------------------
reg [7:0] vramcnt [0:8];

// fixed physical SDRAM base per bank (halfword slots)
function [23:0] pbase;
	input [3:0] idx;
	begin
		case (idx)
		4'd0: pbase = VRAM_SDRAM_BASE + 24'h00000; // A 128K
		4'd1: pbase = VRAM_SDRAM_BASE + 24'h10000; // B 128K
		4'd2: pbase = VRAM_SDRAM_BASE + 24'h20000; // C 128K
		4'd3: pbase = VRAM_SDRAM_BASE + 24'h30000; // D 128K
		4'd4: pbase = VRAM_SDRAM_BASE + 24'h40000; // E 64K
		4'd5: pbase = VRAM_SDRAM_BASE + 24'h48000; // F 16K
		4'd6: pbase = VRAM_SDRAM_BASE + 24'h4A000; // G 16K
		4'd7: pbase = VRAM_SDRAM_BASE + 24'h4C000; // H 32K
		default: pbase = VRAM_SDRAM_BASE + 24'h50000; // I 16K
		endcase
	end
endfunction

// bank size in bytes (GBATEK)
function [23:0] bsize;
	input [3:0] idx;
	begin
		case (idx)
		4'd0, 4'd1, 4'd2, 4'd3: bsize = 24'h020000; // A-D 128K
		4'd4:                   bsize = 24'h010000; // E 64K
		4'd5, 4'd6, 4'd8:       bsize = 24'h004000; // F,G,I 16K
		default:                bsize = 24'h008000; // H 32K
		endcase
	end
endfunction

// plain ARM9 CPU (MST=0) window base, GBATEK table
function [23:0] plain_base;
	input [3:0] idx;
	begin
		case (idx)
		4'd0: plain_base = 24'h000000; // A
		4'd1: plain_base = 24'h020000; // B
		4'd2: plain_base = 24'h040000; // C
		4'd3: plain_base = 24'h060000; // D
		4'd4: plain_base = 24'h080000; // E
		4'd5: plain_base = 24'h090000; // F
		4'd6: plain_base = 24'h094000; // G
		4'd7: plain_base = 24'h098000; // H
		default: plain_base = 24'h0A0000; // I
		endcase
	end
endfunction

// Map one bank into a master's window: port 0 = CPU, 1 = Engine A,
// 2 = Engine B. valid is set when the MST/bank combination is visible
// to that master; base is the byte offset inside the 16 MB VRAM window.
task automatic map_bank;
	input  [3:0] idx;
	input  [7:0] cnt;
	input  [1:0] port;
	output       valid;
	output [23:0] base;
	reg [2:0] mst;
	reg [1:0] ofs;
	reg [23:0] fgoff;
	begin
		mst = (idx == 4'd0 || idx == 4'd1 || idx == 4'd7 || idx == 4'd8)
		      ? {1'b0, cnt[1:0]} : cnt[2:0];
		ofs = cnt[4:3];
		fgoff = (ofs[0] ? 24'h004000 : 24'h000000)
		      + (ofs[1] ? 24'h010000 : 24'h000000);
		valid = 1'b1;
		base  = 24'h000000;
		if (port == 2'd0) begin
			// CPU sees plain, Engine A and Engine B BG/OBJ windows
			case (mst)
			3'd0: base = plain_base(idx);
			3'd1: begin
				if (idx <= 4'd3)      base = {5'd0, ofs, 17'd0};
				else if (idx == 4'd4) base = 24'h000000;
				else if (idx == 4'd5 || idx == 4'd6) base = fgoff;
				else if (idx == 4'd7) base = 24'h200000;
				else if (idx == 4'd8) base = 24'h208000;
				else valid = 1'b0;
			end
			3'd2: begin
				if (idx == 4'd0 || idx == 4'd1)
					base = 24'h400000 + (ofs[0] ? 24'h020000 : 24'h000000);
				else if (idx == 4'd4) base = 24'h400000;
				else if (idx == 4'd5 || idx == 4'd6) base = 24'h400000 + fgoff;
				else if (idx == 4'd8) base = 24'h600000;
				else valid = 1'b0;
			end
			3'd4: begin
				if (idx == 4'd2)      base = 24'h200000;
				else if (idx == 4'd3) base = 24'h600000;
				else valid = 1'b0;
			end
			default: valid = 1'b0;
			endcase
		end else if (port == 2'd1) begin
			// Engine A: BG (MST1) at base 0, OBJ (MST2) at +0x400000
			if (mst == 3'd1) begin
				if (idx <= 4'd3)      base = {5'd0, ofs, 17'd0};
				else if (idx == 4'd4) base = 24'h000000;
				else if (idx == 4'd5 || idx == 4'd6) base = fgoff;
				else valid = 1'b0;
			end else if (mst == 3'd2) begin
				if (idx == 4'd0 || idx == 4'd1)
					base = 24'h400000 + (ofs[0] ? 24'h020000 : 24'h000000);
				else if (idx == 4'd4) base = 24'h400000;
				else if (idx == 4'd5 || idx == 4'd6) base = 24'h400000 + fgoff;
				else valid = 1'b0;
			end else valid = 1'b0;
		end else begin
			// Engine B: BG at 0x200000/0x208000, OBJ at 0x600000
			base = 24'h000000;
			if (mst == 3'd4 && idx == 4'd2)      base = 24'h200000;
			else if (mst == 3'd4 && idx == 4'd3) base = 24'h600000;
			else if (mst == 3'd1 && idx == 4'd7) base = 24'h200000;
			else if (mst == 3'd1 && idx == 4'd8) base = 24'h208000;
			else if (mst == 3'd2 && idx == 4'd8) base = 24'h600000;
			else valid = 1'b0;
		end
	end
endtask

integer i;
always @(posedge clk) begin
	if (reset) begin
		for (i = 0; i < 9; i = i + 1)
			vramcnt[i] <= 8'h80; // enabled, plain CPU (MST0)
	end else if (reg_we && reg_addr < 4'd9) begin
		vramcnt[reg_addr] <= reg_data;
	end
end

//------------------------------------------------------------------
// Window decode per master: first matching bank (lowest index) wins
//------------------------------------------------------------------
reg        hit_cpu, hit_a, hit_b;
reg [24:0] phys_cpu, phys_a, phys_b;

task automatic decode;
	input  [23:0] off;
	input  [1:0]  port;
	output        hit;
	output [24:0] phys;
	integer b;
	reg [7:0] c;
	reg [23:0] base, sz, rel;
	reg v;
	begin
		hit  = 1'b0;
		phys = 25'd0;
		for (b = 0; b <= 8; b = b + 1) begin
			c = vramcnt[b];
			sz = bsize(b[3:0]);
			map_bank(b[3:0], c, port, v, base);
			if (!hit && v && c[7] && off >= base && off < base + sz) begin
				hit = 1'b1;
				rel = off - base;
				phys = {1'b0, pbase(b[3:0])} + {2'd0, rel[23:1]};
			end
		end
	end
endtask

// 3D frame decode: first enabled 128 KB bank (A-D) carrying MST=3.
reg        hit_g3, hit_g3r;
reg [24:0] phys_g3, phys_g3r;

task automatic decode3d;
	input  [16:0] off;
	output        hit;
	output [24:0] phys;
	integer b;
	reg [7:0] c;
	begin
		hit  = 1'b0;
		phys = 25'd0;
		for (b = 0; b <= 3; b = b + 1) begin
			c = vramcnt[b];
			if (!hit && c[7] && c[2:0] == 3'd3 &&
			    {7'd0, off} < bsize(b[3:0])) begin
				hit = 1'b1;
				phys = {1'b0, pbase(b[3:0])} + {9'd0, off[16:1]};
			end
		end
	end
endtask

always @(cpu_addr or a_addr or b_addr or g3_addr or g3r_addr or
         vramcnt[0] or vramcnt[1] or vramcnt[2] or vramcnt[3] or vramcnt[4] or
         vramcnt[5] or vramcnt[6] or vramcnt[7] or vramcnt[8]) begin
	decode(cpu_addr, 2'd0, hit_cpu, phys_cpu);
	decode(a_addr,   2'd1, hit_a,   phys_a);
	decode(b_addr,   2'd2, hit_b,   phys_b);
	decode3d(g3_addr,  hit_g3,  phys_g3);
	decode3d(g3r_addr, hit_g3r, phys_g3r);
end

//------------------------------------------------------------------
// Scheduler: CPU > 3D write > 3D read > engine A > engine B
//------------------------------------------------------------------
localparam S_IDLE = 2'd0, S_WAIT = 2'd1, S_COOL = 2'd2;

reg [1:0] state = S_IDLE;
reg [2:0] owner = 3'd0;  // 0 cpu, 1 a, 2 b, 3 3D write, 4 3D read

assign g3r_bs_valid = v_bs_valid && (owner == 3'd4);
assign a_bs_valid   = v_bs_valid && (owner == 3'd1);
assign b_bs_valid   = v_bs_valid && (owner == 3'd2);
assign g3r_bs_data  = v_bs_data;
assign a_bs_data    = v_bs_data;
assign b_bs_data    = v_bs_data;
localparam [1:0] D3_PIXEL_STEP = 2'd1;

always @(posedge clk) begin
	cpu_ready <= 0;
	a_ready   <= 0;
	b_ready   <= 0;
	g3_ready  <= 0;
	g3r_ready <= 0;
	v_bst     <= 0;
	v_step    <= 0;

	case (state)
	S_IDLE: begin
		if (cpu_req) begin
			owner <= 3'd0;
			if (hit_cpu) begin
				v_req   <= 1;
				v_wr    <= cpu_wr;
				v_addr  <= phys_cpu;
				v_wdata <= cpu_wdata;
				v_be    <= 2'b11;
				state   <= S_WAIT;
			end else begin
				cpu_ready <= 1;
				cpu_rdata <= 16'h0000;
			end
		end else if (g3_req) begin
			owner <= 3'd3;
			if (hit_g3) begin
				v_req   <= 1;
				v_wr    <= 1'b1;
				v_addr  <= phys_g3;
				v_wdata <= g3_wdata;
				v_be    <= 2'b11;
				state   <= S_WAIT;
			end else begin
				g3_ready <= 1;
			end
		end else if (g3r_req) begin
			owner <= 3'd4;
			if (hit_g3r) begin
				v_req    <= 1;
				v_wr     <= 1'b0;
				v_bst    <= 1'b1;
				v_len    <= g3r_len;
				v_step   <= D3_PIXEL_STEP;
				v_addr   <= phys_g3r;
				v_be     <= 2'b11;
				state    <= S_WAIT;
			end else begin
				g3r_ready <= 1;
				state     <= S_COOL;
			end
		end else if (a_req) begin
			owner <= 3'd1;
			if (hit_a) begin
				v_req <= 1;
				v_wr  <= 1'b0;
				v_bst <= 1'b1;
				v_len <= (a_len == 8'd0) ? 8'd1 : a_len;
				v_step<= 2'd1;
				v_addr<= phys_a;
				v_be  <= 2'b11;
				state <= S_WAIT;
			end else begin
				a_ready <= 1;
				state   <= S_COOL;
			end
		end else if (b_req) begin
			owner <= 3'd2;
			if (hit_b) begin
				v_req <= 1;
				v_wr  <= 1'b0;
				v_bst <= 1'b1;
				v_len <= (b_len == 8'd0) ? 8'd1 : b_len;
				v_step<= 2'd1;
				v_addr<= phys_b;
				v_be  <= 2'b11;
				state <= S_WAIT;
			end else begin
				b_ready <= 1;
				state   <= S_COOL;
			end
		end
	end

	S_WAIT: begin
		if (v_ready) begin
			v_req <= 0;
			v_bst <= 0;
			case (owner)
			3'd0: begin cpu_ready <= 1; cpu_rdata <= v_rdata; end
			3'd1: begin a_ready   <= 1; end
			3'd3: begin g3_ready  <= 1; end
			3'd4: begin g3r_ready <= 1; end
			default: begin b_ready <= 1; end
			endcase
			state <= S_COOL;
		end
	end

	S_COOL: state <= S_IDLE;

	default: state <= S_IDLE;
	endcase

	if (reset) begin
		state <= S_IDLE;
		v_req <= 0; v_wr <= 0;
		cpu_ready <= 0; a_ready <= 0; b_ready <= 0;
		g3_ready <= 0; g3r_ready <= 0; v_bst <= 0; v_step <= 0;
	end
end

wire _unused = &{1'b0, hit_b, phys_b};
	always @(*) if (_unused) begin end

endmodule
