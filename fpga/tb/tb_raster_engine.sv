//============================================================================
// tb_raster_engine — triangle setup, bbox fill, strips, colour, clipping
//
// Hand-computed expectations (pixel centres at +0.5, inclusive edges):
//   * 4x4 corner triangle (0,0)(4,0)(0,4) fills 10 pixels: every (x,y)
//     with x+y <= 3 — the hypotenuse x+y=4 passes through pixel corners,
//     so the inclusive rule cannot shift the count.
//   * The 4-vertex triangle strip adds (4,0)(0,4)(4,4), which covers 10
//     more pixels (x+y >= 3 within 0..3 on both axes): 20 emissions over
//     16 distinct addresses, the 4 pixels of the shared x+y=3 edge drawn
//     twice.
//   * Hardware BGR555 passes through unchanged; 0x037F plus the bit-15
//     coverage marker is 0x837F; white is 0xFFFF.
//   * A triangle far off-screen must still clip to 0..255 x 0..191.
//   * A quad is two triangles, (v0,v1,v2) then (v0,v2,v3). A 4x4 square
//     covers 16 pixels and draws the 4 of its diagonal twice: 20
//     emissions. A quad strip carries the last two corners on, so two
//     squares side by side give 32 distinct pixels in 40 emissions.
//   * W-buffer: a quad at z = -1 draws 20, the same quad at z = +1 draws
//     nothing because it is behind, and one at z = -2 draws 20 again.
//   * Interpolated depth: a triangle whose z runs from -8.0 at x = 30 to
//     0.0 at x = 38 stores a different depth per column, so a flat band at
//     z = -4 is hidden for x <= 33 and drawn for x >= 34.
//   * The depth DDA: one step per column and one down a row, loaded at the
//     clipped bounding-box corner. Cases 11 to 17 read the buffer back:
//     a slope down the rows only, a plane with both slopes, a slope that
//     is not a whole 4.12 step, an origin off the left edge, the second
//     triangle of a quad, depths either side of zero, and a slope that
//     runs across all 256 columns.
//   * The view-volume flag: a quad whose last corner the geometry engine
//     flagged keeps its first triangle, and a flagged triangle is dropped
//     without leaving anything behind for the one after it.
//   * The depth word is W in 12.3 now, so a W-style plane of small whole
//     numbers is stepped and read back the same way.
//   * The frame clear: one pulse redraws the far value into all 49,152
//     entries, one a cycle, so a quad that lost the depth test draws again
//     in the next frame; a triangle submitted while the sweep runs waits in
//     the queue and is drawn when it ends.
//   * A screen of small polygons: 6,144 4x4-pixel triangles (3,072 quads)
//     tile all 49,152 pixels. The bench counts clocks from the first vertex
//     of the list to the pipeline going idle, and how many of those clocks
//     the 33-clock 1/S divide uses, then prints clocks per triangle.
//   * The same screen in large polygons: twelve 64x64 squares, two
//     triangles each. A triangle then covers 2,080 pixels instead of ten,
//     so the run prices the divide against a long fill.
//   * A middle size between them: 16x16 quads, 128 pixels a triangle. The
//     three runs price the divide at 10, 128 and 2,080 pixels a triangle
//     and the bench prints the three shares in a row.
//============================================================================
`timescale 1ns/1ps

module tb_raster_engine;

reg         clk = 0;
reg         reset = 1;
reg         vtx_valid = 0;
reg signed [31:0] vtx_x = 0;
reg signed [31:0] vtx_y = 0;
reg signed [31:0] vtx_z = 0;
reg  [14:0] vtx_color = 15'h7FFF;
reg   [4:0] vtx_alpha = 5'd31;
reg         alpha_en = 0;
reg   [4:0] alpha_ref = 0;
reg signed [15:0] prior_depth = 16'sh7FFF;
reg   [1:0] vtx_poly = 2'd0;
reg         vtx_first = 0;
reg         vtx_clip = 0;
reg         frame = 0;

wire        px_valid;
wire [15:0] px_addr;
wire [15:0] px_rgb555;
reg         px_ready = 0;

integer errors = 0;
integer guard;
integer clear_cycles = 0;

raster_engine dut (
	.clk(clk),
	.reset(reset),
	.vtx_valid(vtx_valid),
	.vtx_x(vtx_x),
	.vtx_y(vtx_y),
	.vtx_z(vtx_z),
	.vtx_clip(vtx_clip),
	.vtx_color(vtx_color),
	.vtx_alpha(vtx_alpha),
	.alpha_en(alpha_en),
	.alpha_ref(alpha_ref),
	.vtx_poly(vtx_poly),
	.vtx_first(vtx_first),
	.frame(frame),
	.px_valid(px_valid),
	.px_addr(px_addr),
	.px_rgb555(px_rgb555),
	.px_ready(px_ready)
);

always #5 clk = ~clk;

// back-pressure: the VRAM bus is only ready every other cycle, so every
// pixel must be held until it is accepted — exactly once
always @(posedge clk) px_ready <= ~px_ready;

//------------------------------------------------------------------ capture
localparam MAXPIX = 2048;
reg [15:0] cap_addr [0:MAXPIX-1];
reg [15:0] cap_rgb  [0:MAXPIX-1];
integer    cap_n = 0;
integer    oob = 0;          // pixels emitted outside the 256x192 screen

always @(posedge clk) begin
	if (px_valid && px_ready) begin
		if (cap_n < MAXPIX) begin
			cap_addr[cap_n] = px_addr;
			cap_rgb[cap_n]  = px_rgb555;
		end
		if (px_addr > 16'd49151) oob = oob + 1;   // y > 191
		cap_n = cap_n + 1;
	end
end

//------------------------------------------------------------------ clocks
// Clocks from the first vertex of a list to the pipeline going idle, and
// how many of them the serial 1/S divide (S_DIV) used. A game sees the
// first number, so it includes the vertex feed and the drain at both ends.
reg     measuring   = 0;
integer fill_clocks = 0;
integer div_clocks  = 0;

// clocks in each rasteriser state during a run, indexed as the RTL's 3-bit
// state: 0 idle, 1 setup, 2 fill, 3 emit, 4 clear, 5 divide, 6 plane,
// 7 the edge sums
integer st_clocks [0:7];

always @(posedge clk)
	if (measuring) begin
		fill_clocks = fill_clocks + 1;
		st_clocks[dut.state] = st_clocks[dut.state] + 1;
		if (dut.state == 3'd5) div_clocks = div_clocks + 1;
	end

//------------------------------------------------------------------ helpers
task fail(input [8*72:1] what);
	begin
		errors = errors + 1;
		$display("FAIL %0s (time %0t)", what, $time);
	end
endtask

task check(input ok, input [8*72:1] what);
	begin
		if (!ok) fail(what);
	end
endtask

task clear_capture;
	begin
		cap_n = 0;
		oob   = 0;
	end
endtask

// the next vertex opens a list, as BEGIN_VTXS would on the hardware
task begin_list;
	begin
		vtx_first = 1;
	end
endtask

// one vertex in 4.12 fixed point, coordinates given in whole pixels; the
// list flag is good for one vertex, so a list needs begin_list first
task vert(input integer x, input integer y, input [14:0] col, input [1:0] mode);
	begin
		vertz(x, y, 0, col, mode);
	end
endtask

// the same with a depth in 4.12: smaller is nearer, as the W-buffer reads it
	reg [4:0] next_alpha = 5'd31;   // polygon alpha the next vertex carries

	task vertz(input integer x, input integer y, input integer z,
           input [14:0] col, input [1:0] mode);
	begin
		@(negedge clk);
		vtx_valid = 1;
		vtx_x     = x * 4096;
		vtx_y     = y * 4096;
		vtx_z     = z * 4096;
		vtx_color = col;
		vtx_alpha = next_alpha;
		vtx_poly  = mode;
		@(negedge clk);
		vtx_valid = 0;
		vtx_first = 0;
	end
endtask

// the same, but with the depth and the view-volume flag the geometry engine
// sends: the word is W in 12.3, not 4.12, so the caller gives it whole
task vertd(input integer x, input integer y, input integer wd,
           input [7:0] col, input [1:0] mode, input clip);
	begin
		@(negedge clk);
		vtx_valid = 1;
		vtx_x     = x * 4096;
		vtx_y     = y * 4096;
		vtx_z     = wd;
		vtx_color = col;
		vtx_alpha = next_alpha;
		vtx_poly  = mode;
		vtx_clip  = clip;
		@(negedge clk);
		vtx_valid = 0;
		vtx_first = 0;
		vtx_clip  = 0;
	end
endtask

// one frame-start pulse, then wait for the clear sweep to finish. The
// sweep is 49,152 clocks, one depth entry a cycle; clear_cycles counts them
task frame_clear;
	begin
		@(negedge clk);
		frame = 1'b1;
		@(negedge clk);
		frame = 1'b0;
		guard = 0;
		while (dut.state != 3'd4 && guard < 8) begin
			@(negedge clk);
			guard = guard + 1;
		end
		check(guard < 8, "the frame pulse starts the clear");
		clear_cycles = 0;
		guard = 0;
		while (dut.state == 3'd4 && guard < 200000) begin
			@(negedge clk);
			clear_cycles = clear_cycles + 1;
			guard = guard + 1;
		end
		check(guard < 200000, "the clear finishes");
	end
endtask

// wait until the engine has been idle for three consecutive cycles. The
// queue must be empty as well: a triangle waits there while the frame clear
// or a fill runs, and the assembly state is still S_IDLE while it pops
task settle;
	integer quiet;
	begin
		quiet = 0;
		guard = 0;
		while (quiet < 3 && guard < 200000) begin
			@(negedge clk);
			if (dut.state == 2'd0 && !px_valid && dut.vf_cnt == 3'd0 &&
			    !dut.clr_req) quiet = quiet + 1;
			else quiet = 0;
			guard = guard + 1;
		end
		if (guard >= 200000) fail("settle timeout");
		@(negedge clk);
	end
endtask

// one vertex of a screen-filling list, paced by the queue: a vertex that
// arrives while the 4-deep queue is full is dropped, so wait for a slot.
// This is the geometry engine's own back-pressure, not an idle gap.
task pushv(input integer x, input integer y);
	begin
		while (dut.vf_cnt == 3'd4) @(negedge clk);
		vert(x, y, 15'h7FFF, 2'd1);
	end
endtask

// a square at (x,y) of side s in two triangles, the way a game sends a quad
task quad(input integer x, input integer y, input integer s);
	begin
		pushv(x,     y);
		pushv(x + s, y);
		pushv(x + s, y + s);
		pushv(x,     y + s);
	end
endtask

// one setup divide a triangle, 33 clocks in the rasteriser's S_DIV state
localparam DIV_CLOCKS = 33;
integer fill_tri;
integer state_sum;

// one screen-filling run at side s: clear the depth buffer and wait for the
// sweep, count the clocks a square tiling of the whole screen costs from its
// first vertex to idle, and check what it drew. A square emits s*s + s
// pixels -- its own, plus the s its two triangles share on the diagonal,
// which passes through pixel centres at these sizes.
task measure_fill(input integer s);
	integer x, y, z, quads, emit;
	begin
		frame_clear();
		clear_capture();
		fill_clocks = 0;
		div_clocks  = 0;
		for (z = 0; z < 8; z = z + 1) st_clocks[z] = 0;
		measuring   = 1'b1;
		begin_list;
		for (y = 0; y < 192; y = y + s)
			for (x = 0; x < 256; x = x + s)
				quad(x, y, s);
		settle();
		measuring = 1'b0;
		quads     = (256 / s) * (192 / s);
		fill_tri  = quads * 2;
		emit      = quads * (s * s + s);
		check(cap_n == emit, "the tiling emits its quads' pixels");
		check(oob == 0, "the tiling stays on the screen");
		check(div_clocks == fill_tri * DIV_CLOCKS,
		      "one 33-clock divide a triangle");
		check(zero_depths() == 49152, "the fill covers every pixel");
		state_sum = 0;
		for (z = 0; z < 8; z = z + 1) state_sum = state_sum + st_clocks[z];
		check(state_sum == fill_clocks, "the state clocks add up to the run");
	end
endtask

// how many times an address was emitted
function integer hits(input integer addr);
	integer i;
	begin
		hits = 0;
		for (i = 0; i < cap_n && i < MAXPIX; i = i + 1)
			if (cap_addr[i] == addr) hits = hits + 1;
	end
endfunction

function integer row_pixels(input integer y);
	integer i, n;
	begin
		n = 0;
		for (i = 0; i < cap_n && i < MAXPIX; i = i + 1)
			if ((cap_addr[i] / 256) == y) n = n + 1;
		row_pixels = n;
	end
endfunction

function integer distinct;
	integer i, j, n, dup;
	begin
		n = 0;
		for (i = 0; i < cap_n && i < MAXPIX; i = i + 1) begin
			dup = 0;
			for (j = 0; j < i; j = j + 1)
				if (cap_addr[j] == cap_addr[i]) dup = 1;
			if (!dup) n = n + 1;
		end
		distinct = n;
	end
endfunction

// how many depth entries still hold the depth these fills write, so a screen
// the case covered leaves all 49,152 of them set
function integer zero_depths;
	integer n;
	begin
		zero_depths = 0;
		for (n = 0; n < 49152; n = n + 1)
			if (dut.wbuf[n] == 16'sd0) zero_depths = zero_depths + 1;
	end
endfunction

//------------------------------------------------------------------ checks
integer expected [0:31];
integer n_expected = 0;

task expect_pixels;
	begin
		check(distinct() == n_expected, "distinct pixel count");
		check(cap_n == n_expected, "emitted pixel count");
	end
endtask

integer i, addr;
integer small_tri;              // the same for the 4x4 run, which case 25 reads
integer st_small [0:7];         // the 4x4 run's state counts, for case 25
integer small_clk, large_clk;   // clocks a triangle at 4x4 and at 64x64
integer small_dec, mid_dec, large_dec;   // the divide's share, tenths of %

initial begin
	repeat (3) @(negedge clk);
	reset = 0;
	@(negedge clk);

	// ---- 1: corner triangle, white -------------------------------------
	clear_capture();
	begin_list;
	vert(0, 0, 15'h7FFF, 2'd0);
	vert(4, 0, 15'h7FFF, 2'd0);
	vert(0, 4, 15'h7FFF, 2'd0);
	settle();

	$display("  triangle: %0d pixels, %0d distinct", cap_n, distinct());
	n_expected = 10;
	expect_pixels();
	// every (x,y) with x+y <= 3, exactly once
	expected[0] = 0;          // (0,0)
	expected[1] = 1;          // (1,0)
	expected[2] = 2;          // (2,0)
	expected[3] = 3;          // (3,0)
	expected[4] = 256;        // (0,1)
	expected[5] = 257;        // (1,1)
	expected[6] = 258;        // (2,1)
	expected[7] = 512;        // (0,2)
	expected[8] = 513;        // (1,2)
	expected[9] = 768;        // (0,3)
	for (i = 0; i < 10; i = i + 1) begin
		addr = expected[i];
		check(hits(addr) == 1, "inside pixel present once");
	end
	// a pixel beyond the hypotenuse is not drawn
	check(hits(4) == 0, "outside pixel skipped (4,0)");
	check(hits(514) == 0, "outside pixel skipped (2,2)");
	for (i = 0; i < cap_n && i < MAXPIX; i = i + 1)
		check(cap_rgb[i] == 16'hFFFF, "white expands to 0xFFFF (bit 15 = coverage)");

	// ---- 2: 4-vertex triangle strip ------------------------------------
	clear_capture();
	begin_list;
	vert(0, 0, 15'h7FFF, 2'd2);
	vert(4, 0, 15'h7FFF, 2'd2);
	vert(0, 4, 15'h7FFF, 2'd2);
	vert(4, 4, 15'h7FFF, 2'd2);
	settle();

	$display("  strip: %0d pixels, %0d distinct", cap_n, distinct());
	check(cap_n == 20, "strip emits two triangles (20 pixels)");
	check(distinct() == 16, "strip covers 16 distinct pixels");
	check(hits(3)   == 2, "shared edge pixel (3,0) drawn twice");
	check(hits(258) == 2, "shared edge pixel (2,1) drawn twice");
	check(hits(513) == 2, "shared edge pixel (1,2) drawn twice");
	check(hits(768) == 2, "shared edge pixel (0,3) drawn twice");
	check(hits(771) == 1, "second-triangle pixel (3,3) drawn once");

	// ---- 3: colour expansion -------------------------------------------
	clear_capture();
	begin_list;
	vert(0, 0, 15'h037F, 2'd0);
	vert(2, 0, 15'h037F, 2'd0);
	vert(0, 2, 15'h037F, 2'd0);
	settle();

	$display("  colour: %0d pixels", cap_n);
	check(cap_n == 3, "small triangle emits three pixels");
	for (i = 0; i < cap_n && i < MAXPIX; i = i + 1)
		check(cap_rgb[i] == 16'h837F, "BGR555 037F -> 837F (bit 15 = coverage)");

	// ---- 4: clipping far off screen ------------------------------------
	clear_capture();
	begin_list;
	vert(-10, -10, 15'h7FFF, 2'd0);
	vert(300, -10, 15'h7FFF, 2'd0);
	vert(-10, 300, 15'h7FFF, 2'd0);
	settle();

	check(cap_n > 0, "off-screen triangle still fills the visible part");
	check(cap_n <= 49152, "fill stays inside the screen area");
	check(oob == 0, "no pixel address outside 256x192");

	// ---- 5: separate quad is two triangles -----------------------------
	clear_capture();
	begin_list;
	vert(0, 0, 15'h7FFF, 2'd1);
	vert(4, 0, 15'h7FFF, 2'd1);
	vert(4, 4, 15'h7FFF, 2'd1);
	vert(0, 4, 15'h7FFF, 2'd1);
	settle();

	$display("  quad: %0d pixels, %0d distinct", cap_n, distinct());
	check(cap_n == 20, "a quad emits two triangles (20 pixels)");
	check(distinct() == 16, "a 4x4 quad covers 16 pixels");
	check((hits(3) == 1) && (hits(768) == 1), "off-diagonal corners drawn once");
	check(hits(257) == 2, "a diagonal pixel is drawn by both halves");

	// ---- 6: quad strip keeps the last two corners ----------------------
	clear_capture();
	begin_list;
	vert(0, 0, 15'h7FFF, 2'd3);
	vert(0, 4, 15'h7FFF, 2'd3);
	vert(4, 0, 15'h7FFF, 2'd3);
	vert(4, 4, 15'h7FFF, 2'd3);
	vert(8, 0, 15'h7FFF, 2'd3);
	vert(8, 4, 15'h7FFF, 2'd3);
	settle();

	$display("  quad strip: %0d pixels, %0d distinct", cap_n, distinct());
	check(cap_n == 40, "a two-quad strip emits four triangles (40 pixels)");
	check(distinct() == 32, "two 4x4 squares cover 32 pixels");
	check(hits(4) == 2, "a seam pixel is drawn by both halves of a quad");
	check(hits(3) == 1, "the first quad ends at x = 3");
	check(hits(7) == 1, "the second quad is drawn");

	// ---- 7: degenerate triangle draws nothing --------------------------
	clear_capture();
	begin_list;
	vert(2, 2, 15'h7FFF, 2'd0);
	vert(2, 2, 15'h7FFF, 2'd0);
	vert(2, 2, 15'h7FFF, 2'd0);
	settle();
	check(cap_n == 0, "zero-area triangle emits nothing");

	// ---- 8: three-quad strip carries the corners twice -----------------
	// eight vertices, so the third quad can only be drawn if the carry
	// from the second one works as well as the carry from the first
	clear_capture();
	begin_list;
	vert(0,  0, 15'h7FFF, 2'd3);
	vert(0,  4, 15'h7FFF, 2'd3);
	vert(4,  0, 15'h7FFF, 2'd3);
	vert(4,  4, 15'h7FFF, 2'd3);
	vert(8,  0, 15'h7FFF, 2'd3);
	vert(8,  4, 15'h7FFF, 2'd3);
	vert(12, 0, 15'h7FFF, 2'd3);
	vert(12, 4, 15'h7FFF, 2'd3);
	settle();

	$display("  three-quad strip: %0d pixels, %0d distinct", cap_n, distinct());
	check(cap_n == 60, "three quads emit six triangles (60 pixels)");
	check(distinct() == 48, "three 4x4 quads cover 48 pixels");
	check(hits(3)  == 1, "the first quad covers x = 3");
	check(hits(7)  == 1, "the second quad covers x = 7");
	check(hits(10) == 1, "the third quad covers x = 10");
	check(hits(4)  == 2, "the second quad opens on the carried corner");
	check(hits(8)  == 2, "the third quad opens on the carried corner");

	// ---- 9: the W-buffer rejects a quad that is behind -----------------
	// the depths here are negative so the fill beats the depth 0 that case
	// 4 left over most of the screen; a vertex z of -1 is 4.12 -1.0
	clear_capture();
	begin_list;
	vertz(20, 20, -1, 15'h7FFF, 2'd1);
	vertz(20, 24, -1, 15'h7FFF, 2'd1);
	vertz(24, 24, -1, 15'h7FFF, 2'd1);
	vertz(24, 20, -1, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 20, "the near quad draws its 20 pixels");

	clear_capture();
	begin_list;
	vertz(20, 20, 1, 15'h7FFF, 2'd1);
	vertz(20, 24, 1, 15'h7FFF, 2'd1);
	vertz(24, 24, 1, 15'h7FFF, 2'd1);
	vertz(24, 20, 1, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 0, "the same quad behind it draws nothing");

	clear_capture();
	begin_list;
	vertz(20, 20, -2, 15'h7FFF, 2'd1);
	vertz(20, 24, -2, 15'h7FFF, 2'd1);
	vertz(24, 24, -2, 15'h7FFF, 2'd1);
	vertz(24, 20, -2, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 20, "a nearer quad replaces it, so the buffer is live");

	// ---- 10: the stored depth is interpolated across the triangle ------
	// z runs from -8.0 at x = 30 to 0.0 at x = 38, so at pixel centre
	// (x+0.5, y+0.5) the depth is x - 37.5: negative everywhere inside,
	// which keeps every drawn pixel in front of the depth 0 that case 4
	// left on the screen. The pixel centres inside satisfy
	// (x-30) + (y-40) <= 7, which is 36 of them.
	clear_capture();
	begin_list;
	vertz(30, 40, -8, 15'h7FFF, 2'd0);
	vertz(38, 40,  0, 15'h7FFF, 2'd0);
	vertz(30, 48, -8, 15'h7FFF, 2'd0);
	settle();
	check(cap_n == 36, "the slanted triangle covers 36 pixels");

	// a band at z = -4 over columns 31..36: hidden where the triangle is
	// in front of it (depth < -4, so x <= 33), drawn where it is behind
	// (x >= 34). Its diagonal runs through the centre of (35,42), so that
	// pixel is the one drawn by both halves: 7 emissions, 6 pixels.
	clear_capture();
	begin_list;
	vertz(31, 41, -4, 15'h7FFF, 2'd1);
	vertz(31, 43, -4, 15'h7FFF, 2'd1);
	vertz(37, 43, -4, 15'h7FFF, 2'd1);
	vertz(37, 41, -4, 15'h7FFF, 2'd1);
	settle();
	$display("  depth band: %0d pixels", cap_n);
	check(distinct() == 6, "six band pixels are in front, four hidden");
	check(cap_n == 7, "the diagonal pixel is drawn by both halves");
	check(hits(41*256+34) == 1, "band pixel (34,41) is in front of the triangle");
	check(hits(41*256+35) == 1, "band pixel (35,41) is in front of the triangle");
	check(hits(42*256+34) == 1, "band pixel (34,42) is in front of the triangle");
	check(hits(41*256+33) == 0, "band pixel (33,41) is hidden");
	check(hits(41*256+32) == 0, "band pixel (32,41) is hidden");
	check(hits(41*256+31) == 0, "band pixel (31,41) is hidden");
	check(hits(42*256+33) == 0, "band pixel (33,42) is hidden");

	// ---- 11: the depth steps down the rows, not across them -----------
	// z runs from -8.0 at y = 30 to 0.0 at y = 38, so the depth at a
	// pixel centre is y - 37.5: the same along a row, one depth unit
	// every two rows. A missing or misplaced row step shows up here.
	clear_capture();
	begin_list;
	vertz(120, 30, -8, 15'h7FFF, 2'd0);
	vertz(120, 38,  0, 15'h7FFF, 2'd0);
	vertz(128, 30, -8, 15'h7FFF, 2'd0);
	settle();
	$display("  row slope: %0d pixels", cap_n);
	check(cap_n == 36, "the row-slope triangle covers 36 pixels");
	check(dut.wbuf[31*256+121] == -26624, "depth at (121,31) is -6.5");
	check(dut.wbuf[34*256+121] == -14336, "depth at (121,34) is -3.5");
	check(dut.wbuf[34*256+122] == -14336, "the row has no x drift");
	check(dut.wbuf[36*256+120] == -6144,  "depth at (120,36) is -1.5");
	check(dut.wbuf[30*256+128] == 0, "a pixel outside the triangle keeps 0");

	// ---- 12: the depth slopes in both axes ----------------------------
	// z is -2.0 at (60,60), 0.0 at (68,60) and -4.0 at (60,68), so the
	// plane is -2 + 0.25*(x-60) - 0.25*(y-60) at the pixel centres. All
	// four values are whole quarter units, so a correct DDA stores them
	// exactly.
	clear_capture();
	begin_list;
	vertz(60, 60, -2, 15'h7FFF, 2'd0);
	vertz(68, 60,  0, 15'h7FFF, 2'd0);
	vertz(60, 68, -4, 15'h7FFF, 2'd0);
	settle();
	check(cap_n == 36, "the two-axis triangle covers 36 pixels");
	check(dut.wbuf[60*256+60] == -8192,  "corner depth (60,60) is -2.0");
	check(dut.wbuf[60*256+67] == -1024,  "the x step reaches (67,60) = -0.25");
	check(dut.wbuf[67*256+60] == -15360, "the y step reaches (60,67) = -3.75");
	check(dut.wbuf[63*256+63] == -8192,  "the diagonal pixel is -2.0");

	// ---- 13: a slope that is not a whole 4.12 step ---------------------
	// z runs from -2.0 to -1.0 over nine columns, so one column is 1/9 of
	// a depth unit. The stored word is the floor of the plane, which pins
	// where the low bit falls.
	clear_capture();
	begin_list;
	vertz(80, 60, -2, 15'h7FFF, 2'd0);
	vertz(89, 60, -1, 15'h7FFF, 2'd0);
	vertz(80, 69, -2, 15'h7FFF, 2'd0);
	settle();
	check(cap_n == 45, "the ninth-slope triangle covers 45 pixels");
	check(dut.wbuf[60*256+80] == -7965, "column 80 floors to -7965");
	check(dut.wbuf[60*256+81] == -7510, "column 81 floors to -7510");
	check(dut.wbuf[60*256+84] == -6144, "column 84 lands on -1.5 exactly");
	check(dut.wbuf[60*256+88] == -4324, "column 88 floors to -4324");
	check(dut.wbuf[68*256+80] == -7965, "the ninth slope has no y drift");

	// ---- 14: the steps start on the clipped bbox corner ----------------
	// the triangle begins 20 pixels off the left edge, so the fill's first
	// pixel is column 0 and its depth must already be the value for column
	// 0, not the one for x = -20.
	clear_capture();
	begin_list;
	vertz(-20, 100, -8, 15'h7FFF, 2'd0);
	vertz( 10, 100, -2, 15'h7FFF, 2'd0);
	vertz(-20, 140, -8, 15'h7FFF, 2'd0);
	settle();
	$display("  clipped start: %0d pixels", cap_n);
	check(cap_n == 67, "the clipped triangle covers 67 pixels");
	check(oob == 0, "the clipped start stays on the screen");
	check(dut.wbuf[100*256+0] == -15975, "depth at (0,100) is -3.9");
	check(dut.wbuf[100*256+9] == -8602,  "depth at (9,100) is -2.1");
	check(dut.wbuf[100*256+10] == 0, "column 10 is outside and keeps 0");

	// ---- 15: the second triangle of a quad sets up its own plane -------
	// the first half is flat at -4.0; the second runs to -2.0 at its
	// top-right corner, so a pixel only its plane reaches proves that
	// setup reran instead of carrying the first triangle's DDA.
	clear_capture();
	begin_list;
	vertz(140, 60, -4, 15'h7FFF, 2'd1);
	vertz(140, 64, -4, 15'h7FFF, 2'd1);
	vertz(144, 64, -4, 15'h7FFF, 2'd1);
	vertz(144, 60, -2, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 20, "the split-depth quad emits 20 pixels");
	check(distinct() == 16, "the split-depth quad covers 16 pixels");
	check(dut.wbuf[63*256+140] == -16384, "the first half stays flat at -4.0");
	check(dut.wbuf[60*256+143] == -10240, "the second half reaches -2.5");

	// ---- 16: depths either side of zero --------------------------------
	// a flat quad at +4.0 raises the untouched corner of the screen first,
	// then a triangle runs from -4.0 to +3.0 across it: every pixel passes,
	// and the stored words span both signs without wrapping.
	clear_capture();
	begin_list;
	vertz(240, 170, 4, 15'h7FFF, 2'd1);
	vertz(240, 180, 4, 15'h7FFF, 2'd1);
	vertz(250, 180, 4, 15'h7FFF, 2'd1);
	vertz(250, 170, 4, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 110, "the far quad emits 110 pixels");
	check(distinct() == 100, "the far quad covers 100 pixels");
	clear_capture();
	begin_list;
	vertz(242, 172, -4, 15'h7FFF, 2'd0);
	vertz(249, 172,  3, 15'h7FFF, 2'd0);
	vertz(242, 179, -4, 15'h7FFF, 2'd0);
	settle();
	check(cap_n == 28, "the rising triangle passes all 28 pixels");
	check(dut.wbuf[172*256+242] == -14336, "depth at (242,172) is -3.5");
	check(dut.wbuf[172*256+245] == -2048,  "depth at (245,172) is -0.5");
	check(dut.wbuf[172*256+248] == 10240,  "depth at (248,172) is +2.5");
	check(dut.wbuf[179*256+249] == 16384,  "the far quad's value stays outside");

	// ---- 17: a depth slope across all 256 columns ----------------------
	// the base runs from 128 pixels off the left edge to 128 past the
	// right, so row 20 fills every column before the accumulator wraps,
	// stepping 1/64 of a depth unit per column. The wedge is four rows
	// tall, so the whole fill is 512 pixels.
	clear_capture();
	begin_list;
	vertz(-128, 20, -8, 15'h7FFF, 2'd0);
	vertz( 384, 20,  0, 15'h7FFF, 2'd0);
	vertz(-128, 24, -8, 15'h7FFF, 2'd0);
	settle();
	$display("  full width: %0d pixels", cap_n);
	check(cap_n == 512, "the full-width triangle covers 512 pixels");
	check(distinct() == 512, "no pixel of the wedge is drawn twice");
	check(hits(20*256+255) == 1, "row 20 reaches the last column");
	check(dut.wbuf[20*256+0] == -24544, "row 20 starts at -5.992");
	check(dut.wbuf[20*256+128] == -16352, "column 128 is -3.992");
	check(dut.wbuf[20*256+255] == -8224, "column 255 is -2.008");
	check(dut.wbuf[21*256+0] == -24544, "the wrap returns to the row start");
	check(dut.wbuf[22*256+0] == -24544, "the slope has no y part");
	check(dut.wbuf[21*256+192] == 0, "column 192 is outside row 21");

	// ---- 18: a W plane in 12.3 ----------------------------------------
	// the depth word the geometry engine sends is W in 12.3, so the plane
	// is small whole numbers: -8 at (100,60), -1 a column, no y slope
	clear_capture();
	begin_list;
	vertd(100, 60, -8, 15'h7FFF, 2'd0, 1'b0);
	vertd(116, 60, -40, 15'h7FFF, 2'd0, 1'b0);
	vertd(100, 76, -8, 15'h7FFF, 2'd0, 1'b0);
	settle();
	$display("  W plane: %0d pixels", cap_n);
	check(cap_n == 136, "the W-plane triangle covers 136 centres");
	check(dut.wbuf[60*256+100] == -9, "the W plane starts at -9");
	check(dut.wbuf[60*256+108] == -25, "column 108 is -25");
	check(dut.wbuf[60*256+115] == -39, "the last covered column is -39");
	check(dut.wbuf[61*256+100] == -9, "the W plane has no y slope");
	check(dut.wbuf[60*256+116] == 0, "column 116 is outside row 60");

	// ---- 19: a flagged corner drops one triangle of a quad ------------
	// the fourth corner of the quad is outside the view volume, so setup
	// drops the second triangle (v0,v2,v3) and keeps the first one
	clear_capture();
	begin_list;
	vertd(100, 44, 0, 15'h7FFF, 2'd1, 1'b0);
	vertd(100, 48, 0, 15'h7FFF, 2'd1, 1'b0);
	vertd(104, 48, 0, 15'h7FFF, 2'd1, 1'b0);
	vertd(104, 44, 0, 15'h7FFF, 2'd1, 1'b1);
	settle();
	$display("  clipped quad: %0d pixels", cap_n);
	check(cap_n == 10, "only the unclipped triangle of the quad draws");
	check(distinct() == 10, "and it draws each pixel once");

	// ---- 20: a flagged triangle leaves nothing behind -----------------
	clear_capture();
	begin_list;
	vertd(110, 44, 0, 15'h7FFF, 2'd0, 1'b1);
	vertd(114, 44, 0, 15'h7FFF, 2'd0, 1'b0);
	vertd(110, 48, 0, 15'h7FFF, 2'd0, 1'b0);
	settle();
	check(cap_n == 0, "a triangle with a clipped corner draws nothing");

	begin_list;
	vertd(110, 44, 0, 15'h7FFF, 2'd0, 1'b0);
	vertd(114, 44, 0, 15'h7FFF, 2'd0, 1'b0);
	vertd(110, 48, 0, 15'h7FFF, 2'd0, 1'b0);
	settle();
	$display("  after a clipped triangle: %0d pixels", cap_n);
	check(cap_n == 10, "the next triangle draws normally");
	check(distinct() == 10, "and it draws each pixel once");

	// ---- 21: a frame pulse clears the depth buffer ---------------------
	// a near quad leaves its depths behind, and the same quad at +1 is
	// hidden; one frame pulse must put the far value back everywhere, so
	// the hidden quad draws again in the next frame
	clear_capture();
	begin_list;
	vertz(200, 100, -1, 15'h7FFF, 2'd1);
	vertz(200, 104, -1, 15'h7FFF, 2'd1);
	vertz(204, 104, -1, 15'h7FFF, 2'd1);
	vertz(204, 100, -1, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 20, "the near quad draws its 20 pixels");

	frame_clear();
	$display("  frame clear: %0d clocks", clear_cycles);
	check(clear_cycles == 49152, "the clear writes one entry a cycle");
	check(dut.wbuf[0] == 16'sh7FFF, "the clear resets the first entry");
	check(dut.wbuf[49151] == 16'sh7FFF, "the clear resets the last entry");
	check(dut.wbuf[102*256+202] == 16'sh7FFF,
	      "the clear resets a depth the quad wrote");

	clear_capture();
	begin_list;
	vertz(200, 100, 1, 15'h7FFF, 2'd1);
	vertz(200, 104, 1, 15'h7FFF, 2'd1);
	vertz(204, 104, 1, 15'h7FFF, 2'd1);
	vertz(204, 100, 1, 15'h7FFF, 2'd1);
	settle();
	$display("  after the clear: %0d pixels", cap_n);
	check(cap_n == 20, "the same quad behind draws after the clear");

	// a vertex that arrives while the sweep runs is queued, not lost
	clear_capture();
	@(negedge clk);
	frame = 1'b1;
	@(negedge clk);
	frame = 1'b0;
	begin_list;
	vert(40, 40, 15'h7FFF, 2'd0);
	vert(44, 40, 15'h7FFF, 2'd0);
	vert(40, 44, 15'h7FFF, 2'd0);
	settle();
	$display("  queued across the clear: %0d pixels", cap_n);
	check(cap_n == 10, "a triangle queued during the clear draws after it");

	// ---- 21b: the alpha test and wireframe -----------------------------
	// polygon alpha rides with the polygon; a pixel draws only when alpha is
	// above the threshold (zero when disabled, ALPHA_TEST_REF when enabled).
	// Alpha 0 is wireframe: interior dropped, edge pixels drawn at alpha 31.
	clear_capture();
	next_alpha = 5'd0;
	alpha_en = 1'b0;
	begin_list;
	vertz(150, 150, 0, 15'h7FFF, 2'd1);
	vertz(150, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 150, 0, 15'h7FFF, 2'd1);
	settle();
	check(cap_n > 0, "wireframe draws its edges");
	check(cap_n < 72, "wireframe drops the interior pixels");
	check(dut.wbuf[152*256+151] == 16'sh7FFF,
	      "an interior wireframe pixel leaves the depth alone");
	check(dut.wbuf[150*256+150] != 16'sh7FFF,
	      "a wireframe edge pixel writes the depth");

	clear_capture();
	prior_depth = dut.wbuf[150*256+150];
	alpha_en = 1'b1;
	alpha_ref = 5'd31;
	begin_list;
	vertz(150, 150, 0, 15'h7FFF, 2'd1);
	vertz(150, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 150, 0, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 0, "reference 31 hides wireframe edges");
	check(dut.wbuf[150*256+150] == prior_depth,
	      "a rejected pixel leaves the depth alone");

	clear_capture();
	alpha_ref = 5'd30;
	begin_list;
	vertz(150, 150, 0, 15'h7FFF, 2'd1);
	vertz(150, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 158, 0, 15'h7FFF, 2'd1);
	vertz(158, 150, 0, 15'h7FFF, 2'd1);
	settle();
	check(cap_n > 0, "wireframe edges pass a reference below 31");

	// shallow X-major edge: width 160 over 10 rows, so each edge row
	// carries ceil(160/10)=16 pixels instead of one, and row 70 is not
	// the top or bottom row.
	clear_capture();
	begin_list;
	vertz(20, 60, 0, 15'h7FFF, 2'd0);
	vertz(180, 70, 0, 15'h7FFF, 2'd0);
	vertz(20, 80, 0, 15'h7FFF, 2'd0);
	settle();
	$display("  shallow wireframe row 70: %0d pixels", row_pixels(70));
	check(row_pixels(70) >= 12 && row_pixels(70) <= 20,
	      "an X-major edge draws ceil(|dx|/|dy|) pixels per row");
	check(hits(70*256 + 100) == 0,
	      "the shallow wireframe interior is dropped");

	// a row clipped at the screen top is not the triangle's top row: only
	// its two edges draw, while the real bottom row draws the full span.
	clear_capture();
	begin_list;
	vertz(80, -10, 0, 15'h7FFF, 2'd0);
	vertz(80, 60, 0, 15'h7FFF, 2'd0);
	vertz(200, 60, 0, 15'h7FFF, 2'd0);
	settle();
	$display("  clipped wireframe row 0: %0d pixels, bottom row: %0d",
	         row_pixels(0), row_pixels(59));
	check(row_pixels(0) >= 2 && row_pixels(0) <= 5,
	      "a screen-clipped row is not a wireframe top row");
	check(hits(88) == 0, "the clipped row drops its interior");
	check(row_pixels(59) > 100,
	      "the triangle's own bottom row draws its full span");

	clear_capture();
	next_alpha = 5'd16;
	alpha_en = 1'b1;
	alpha_ref = 5'd16;
	begin_list;
	vertz(150, 150, 0, 15'h7FFF, 2'd1);
	vertz(150, 154, 0, 15'h7FFF, 2'd1);
	vertz(154, 154, 0, 15'h7FFF, 2'd1);
	vertz(154, 150, 0, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 0, "alpha equal to the reference is rejected");

	clear_capture();
	alpha_ref = 5'd15;
	begin_list;
	vertz(150, 150, 0, 15'h7FFF, 2'd1);
	vertz(150, 154, 0, 15'h7FFF, 2'd1);
	vertz(154, 154, 0, 15'h7FFF, 2'd1);
	vertz(154, 150, 0, 15'h7FFF, 2'd1);
	settle();
	check(cap_n == 20, "alpha above the reference draws the quad");
	check(distinct() == 16, "the accepted quad covers 16 pixels");
	alpha_en = 1'b0;
	next_alpha = 5'd31;

	// ---- 22: a screen of small triangles, and what each one costs -----
	// This is the case a 1/S divide per triangle has to earn: small
	// polygons, so setup is a large share of the work.
	measure_fill(4);
	small_clk = fill_clocks / fill_tri;
	small_dec = div_clocks * 1000 / fill_clocks;
	$display("  small-triangle screen: %0d triangles, %0d pixels, %0d clocks",
	         fill_tri, cap_n, fill_clocks);
	$display("  per triangle: %0d clocks, %0d of them in the 1/S divide (%0d%%)",
	         small_clk, div_clocks / fill_tri, small_dec / 10);

	// keep this run's state counts, so case 25 reads them instead of
	// tiling the screen a second time
	small_tri = fill_tri;
	for (i = 0; i < 8; i = i + 1) st_small[i] = st_clocks[i];

	// ---- 23: the same screen in large triangles ------------------------
	// Twelve 64x64 squares, so a triangle fills 2,080 pixels and its setup
	// is a small part of its work: the other end of the scale from case 22.
	measure_fill(64);
	large_clk = fill_clocks / fill_tri;
	large_dec = div_clocks * 1000 / fill_clocks;
	$display("  large-triangle screen: %0d triangles, %0d pixels, %0d clocks",
	         fill_tri, cap_n, fill_clocks);
	$display("  per triangle: %0d clocks, %0d of them in the 1/S divide (%0d.%0d%%)",
	         large_clk, div_clocks / fill_tri, large_dec / 10, large_dec % 10);

	// ---- 24: the middle size, 16x16 quads -----------------------------
	// A triangle fills 128 pixels, so setup is neither the bulk of the work
	// nor lost in it. With the two above this prices the divide across the
	// scale, smallest first.
	measure_fill(16);
	mid_dec = div_clocks * 1000 / fill_clocks;
	$display("  mid-triangle screen: %0d triangles, %0d pixels, %0d clocks",
	         fill_tri, cap_n, fill_clocks);
	$display("  per triangle: %0d clocks at 4x4, %0d at 16x16, %0d at 64x64",
	         small_clk, fill_clocks / fill_tri, large_clk);
	$display("  the 1/S divide: %0d.%0d%%, %0d.%0d%%, %0d.%0d%%",
	         small_dec / 10, small_dec % 10, mid_dec / 10, mid_dec % 10,
	         large_dec / 10, large_dec % 10);

	// ---- 25: the whole setup a triangle pays ---------------------------
	// Case 22 prices the divide alone; that same run counted the clocks in
	// every rasteriser state, so the fixed cost before a triangle's first
	// pixel is one figure: setup, then the divide, then the depth plane.
	// The fill and the idle gaps make up the rest.
	$display("  setup per triangle: %0d of %0d clocks",
	         (st_small[1] + st_small[5] + st_small[6] + st_small[7]) / small_tri,
	         small_clk);
	$display("    setup %0d, sums %0d, 1/S divide %0d, plane %0d",
	         st_small[1] / small_tri, st_small[7] / small_tri,
	         st_small[5] / small_tri, st_small[6] / small_tri);
	$display("    fill %0d, idle %0d, clear %0d",
	         (st_small[2] + st_small[3]) / small_tri,
	         st_small[0] / small_tri, st_small[4] / small_tri);

	if (errors == 0) $display("tb_raster_engine: PASS");
	else             $display("tb_raster_engine: %0d FAILURES", errors);
	$finish;
end

initial begin
	#50_000_000;
	$display("tb_raster_engine: TIMEOUT");
	$finish;
end

endmodule
