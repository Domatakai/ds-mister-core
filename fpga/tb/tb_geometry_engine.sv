//============================================================================
// tb_geometry_engine — GXFIFO decode, matrix stack, viewport, vertices
//
// Checks the M3 geometry-engine slice against hand-computed values:
//   * GXSTAT after reset (idle, FIFO empty, stack level 0)
//   * MTX_MODE / MTX_IDENTITY / MTX_LOAD_4x4
//   * VIEWPORT mapping of 4.12 vertices (centre and corners)
//   * VTX_16, VTX_10, VTX_XY, VTX_XZ, VTX_YZ and VTX_DIFF submission,
//     COLOR and BEGIN_VTXS polygon mode
//   * MTX_LOAD_4x3 and MTX_MULT_4x4 / _4x3 / _3x3 through the shared
//     multiplier, including the 4x3 load zeroing column 3
//   * MTX_PUSH / MTX_POP stack level, and MTX_SCALE and MTX_TRANS on the
//     modelview matrix (both now run through the engine's shared multiplier)
//   * the perspective divide: a w column in the vertex transform, a
//     33-step divider for 1/w, the viewport map that uses it (w = 2.0 and
//     w = -z cases) and the W depth word in 12.3
//   * the view volume: a vertex behind the camera or past the far edge is
//     saturated and flagged, and the clock count of a divided vertex
//   * command-length resynchronisation for opcodes that are skipped
//============================================================================
`timescale 1ns/1ps

module tb_geometry_engine;

reg         clk = 0;
reg         reset = 1;
reg         reg_we = 0;
reg  [9:0]  reg_addr = 10'h0;
reg  [31:0] reg_data = 0;
wire [31:0] reg_rdata;
wire        vtx_valid;
wire signed [31:0] vtx_x, vtx_y, vtx_z;
wire        vtx_clip;
wire [14:0] vtx_color;
wire  [4:0] vtx_alpha;
wire  [1:0] vtx_poly;
wire        vtx_first;

integer errors = 0;
integer i;
integer guard;
integer lat;
reg     exp_first = 0;   // the list flag the next vertex must carry
reg     exp_clip = 0;    // the view-volume flag the next vertex must carry
reg     z_on = 0;       // when set, vtx() also checks the emitted depth
reg  [4:0] exp_alpha = 5'd31;  // the alpha the next vertex must carry
reg signed [31:0] exp_z = 0;

geometry_engine dut (
	.clk(clk),
	.reset(reset),
	.reg_we(reg_we),
	.reg_addr(reg_addr),
	.reg_data(reg_data),
	.reg_rdata(reg_rdata),
	.vtx_valid(vtx_valid),
	.vtx_x(vtx_x),
	.vtx_y(vtx_y),
	.vtx_z(vtx_z),
	.vtx_clip(vtx_clip),
	.vtx_color(vtx_color),
	.vtx_alpha(vtx_alpha),
	.vtx_poly(vtx_poly),
	.vtx_first(vtx_first)
);

always #5 clk = ~clk;

//------------------------------------------------------------------ helpers
localparam [9:0] A_FIFO = 10'h000, A_GXSTAT = 10'h200;

task fail(input [255:0] what);
	begin
		errors = errors + 1;
		$display("FAIL %0s (time %0t)", what, $time);
	end
endtask

task check(input ok, input [255:0] what);
	begin
		if (!ok) fail(what);
	end
endtask

// push one command/parameter word into the GXFIFO
task wr(input [31:0] word);
	begin
		// the CPU waits while GXFIFO is full (GXSTAT bit 25)
		guard = 0;
		reg_addr = A_GXSTAT;
		#1;
		while (reg_rdata[25] && guard < 8000) begin
			@(negedge clk);
			#1;
			guard = guard + 1;
		end
		reg_addr = A_FIFO;
		#1;
		@(negedge clk);
		reg_we   = 1;
		reg_addr = A_FIFO;
		reg_data = word;
		@(negedge clk);
		reg_we   = 0;
	end
endtask

task op(input [7:0] code);
	begin
		wr({24'd0, code});
	end
endtask

// wait for the command engine to drain, then read GXSTAT
task stat(output [31:0] value);
	begin
		guard = 0;
		reg_addr = A_GXSTAT;
		#1;
		while (reg_rdata[0] && guard < 500) begin
			@(negedge clk);
			#1;
			guard = guard + 1;
		end
		value = reg_rdata;
		reg_addr = A_FIFO;
		#1;
	end
endtask

// consume the next emitted vertex and compare it
task vtx(input signed [31:0] ex, input signed [31:0] ey, input [1:0] ep, input [14:0] ec);
	begin
		guard = 0;
		while (!vtx_valid && guard < 400) begin
			@(negedge clk);
			guard = guard + 1;
		end
		if (!vtx_valid) begin
			fail("no vertex emitted");
		end else begin
			check(vtx_x == ex, "vtx_x mismatch");
			check(vtx_y == ey, "vtx_y mismatch");
			if (vtx_poly  != ep) fail("vtx_poly mismatch");
			if (vtx_color != ec) fail("vtx_color mismatch");
			if (vtx_alpha !== exp_alpha) fail("vtx_alpha mismatch");
			if (vtx_first !== exp_first) fail("vtx_first mismatch");
			if (vtx_clip  !== exp_clip)  fail("vtx_clip mismatch");
			if (z_on && vtx_z !== exp_z) begin
				$display("   got z=%0d, expected %0d", $signed(vtx_z), $signed(exp_z));
				fail("vtx_z mismatch");
			end
			if (vtx_x != ex || vtx_y != ey)
				$display("   got x=%0d y=%0d, expected x=%0d y=%0d",
				         $signed(vtx_x), $signed(vtx_y), $signed(ex), $signed(ey));
		end
	end
endtask

//------------------------------------------------------------------ stimulus
reg [31:0] s;

initial begin
	repeat (3) @(negedge clk);
	reset = 0;
	@(negedge clk);

	// 1 — reset state
	stat(s);
	check(s[0] == 1'b0, "idle after reset");
	check(s[24] == 1'b1, "FIFO empty after reset");
	check(s[12:8] == 5'd0, "stack level 0 after reset");

	// 2 — projection: identity through the matrix commands
	op(8'h10); wr(32'h0000_0000); // MTX_MODE = projection
	op(8'h15);                   // MTX_IDENTITY
	// 3 — viewport covering 256x192
	op(8'h60); wr(32'hBF_FF_00_00);

	// 4 — modelview: identity
	op(8'h10); wr(32'h0000_0003);
	op(8'h15);

	// 5 — first primitive: triangles, colour from COLOR
	op(8'h20); wr(32'h0000_7FFF);            // COLOR (white)
	op(8'h40); wr(32'h0000_0000);            // BEGIN_VTXS triangles

	// 6 — VTX_16 at the origin maps to the centre of the viewport
	op(8'h23);
	wr(32'h0000_0000);                       // x = 0, y = 0
	wr(32'h0000_1000);                       // z = 0, w = 1.0
	exp_first = 1;                           // first vertex of the list
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h7FFF);  // 127.5, 95.5

	// 7 — VTX_XY at (1.0, -1.0) maps to the right edge / top edge
	op(8'h25);
	wr(32'hF000_1000);                       // x = 1.0, y = -1.0
	exp_first = 0;
	vtx(32'h000F_F000, 32'd0, 2'd0, 15'h7FFF);  // 255.0, 0.0

	// 8 — a new colour shows up in the next vertex
	op(8'h20); wr(32'h0000_001F);            // COLOR (hardware BGR555 red)
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);

	// 9 — BEGIN_VTXS carries the polygon mode through to the vertex
	op(8'h40); wr(32'h0000_0002);            // BEGIN_VTXS triangle strip
	op(8'h25); wr(32'h0000_0000);
	exp_first = 1;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd2, 15'h001F);

	// 9b — two BEGIN_VTXS with no vertex between them: the next vertex is
	//      still the first of a list, so an empty list cannot cancel the
	//      flag the way a toggle would
	op(8'h40); wr(32'h0000_0002);            // BEGIN_VTXS triangle strip
	op(8'h40); wr(32'h0000_0002);            // and again: an empty list
	op(8'h25); wr(32'h0000_0000);
	exp_first = 1;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd2, 15'h001F);

	// 10 — matrix stack: push twice, pop both
	op(8'h11);                               // MTX_PUSH
	op(8'h11);                               // MTX_PUSH
	stat(s);
	check(s[12:8] == 5'd2, "stack level 2 after two pushes");
	op(8'h12); wr(32'h0000_0002);            // MTX_POP 2
	stat(s);
	check(s[12:8] == 5'd0, "stack level 0 after pop 2");

	// 11 — MTX_SCALE on the modelview halves x
	op(8'h1B); wr(32'h0000_0800); wr(32'h0000_1000); wr(32'h0000_1000);
	op(8'h25); wr(32'h0000_1000);            // x = 1.0 -> 0.5
	exp_first = 0;
	vtx(32'h000B_F400, 32'h0005_F800, 2'd2, 15'h001F);  // 191.25, 95.5

	// 11b — MTX_TRANS moves row 3 through the upper 3x3: translate by
	//       (1.0, 0, 0) and the vertex at the origin moves a whole unit
	op(8'h15);                               // MTX_IDENTITY (modelview)
	op(8'h1C); wr(32'h0000_1000); wr(32'h0000_0000); wr(32'h0000_0000);
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	vtx(32'h000F_F000, 32'h0005_F800, 2'd2, 15'h001F);  // 255.0, 95.5

	// 12 — back to identity, then prove a skipped opcode keeps the stream
	//      in sync: TEXCOORD (1 param) and BOX_TEST (3 params) are decoded
	//      but not executed, so the vertex behind them still lands on the
	//      centre pixel.
	op(8'h15);                               // MTX_IDENTITY (modelview)
	op(8'h22); wr(32'hDEAD_BEEF);            // TEXCOORD — skipped
	op(8'h70); wr(32'h1111_0000);            // BOX_TEST — skipped
	wr(32'h1111_0001); wr(32'h1111_0002);
	op(8'h40); wr(32'h0000_0000);
	op(8'h25); wr(32'h0000_0000);
	exp_first = 1;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);

	// 13 — VTX_10 carries x, y and z as 10-bit values with a 6-bit
	//      fraction, so 1.0 is 64 and the engine shifts it into 4.12
	op(8'h24); wr(32'h020F_0040);            // x=1.0, y=-1.0, z=0.5
	exp_first = 0;
	vtx(32'h000F_F000, 32'd0, 2'd0, 15'h001F);  // 255.0, 0.0

	// 13b — VTX_XZ writes x and z and leaves y where it was
	op(8'h26); wr(32'h0000_0800);            // x=0.5, y stays -1.0
	exp_first = 0;
	vtx(32'h000B_F400, 32'd0, 2'd0, 15'h001F);  // 191.25, 0.0

	// 13c — VTX_YZ writes y and z and leaves x where it was
	op(8'h27); wr(32'h0000_1000);            // y=1.0, x stays 0.5
	exp_first = 0;
	vtx(32'h000B_F400, 32'h000B_F000, 2'd0, 15'h001F);  // 191.25, 191.0

	// 13d — VTX_DIFF adds a 10-bit delta whose low bits are already a
	//       4.12 value, so one field reaches 0.125; 0x100 is 0.0625
	op(8'h28); wr(32'h0004_0100);            // dx = dy = +0.0625
	exp_first = 0;
	vtx(32'h000C_7380, 32'h000C_4F80, 2'd0, 15'h001F);  // 199.22, 196.97

	// 14 — MTX_LOAD_4x3: twelve words fill rows 0..2 and the translation
	//      row, so a vertex at the origin moves by the translation
	op(8'h17);                               // MTX_LOAD_4x3
	wr(32'h0000_1000); wr(0); wr(0);         // row 0
	wr(0); wr(32'h0000_1000); wr(0);         // row 1
	wr(0); wr(0); wr(32'h0000_1000);         // row 2
	wr(32'h0000_1000); wr(0); wr(0);         // row 3: translate x by 1.0
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	vtx(32'h000F_F000, 32'h0005_F800, 2'd0, 15'h001F);  // 255.0, 95.5

	// 15 — MTX_MULT_4x4 sets C = M*C: the identity times a translation is
	//      that translation, so the vertex at the origin moves a unit
	op(8'h15);                               // MTX_IDENTITY
	op(8'h18);                               // MTX_MULT_4x4
	wr(32'h0000_1000); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_1000); wr(0);
	wr(32'h0000_1000); wr(0); wr(0); wr(32'h0000_1000);
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	vtx(32'h000F_F000, 32'h0005_F800, 2'd0, 15'h001F);  // 255.0, 95.5

	// 16 — MTX_MULT_4x3 takes the same twelve words and translates y
	op(8'h15);                               // MTX_IDENTITY
	op(8'h19);                               // MTX_MULT_4x3
	wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0);
	wr(0); wr(0); wr(32'h0000_1000);
	wr(0); wr(32'h0000_1000); wr(0);         // row 3: translate y by 1.0
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	vtx(32'h0007_F800, 32'h000B_F000, 2'd0, 15'h001F);  // 127.5, 191.0

	// 17 — MTX_MULT_3x3 scales the upper 3x3 and leaves the rest alone:
	//      the current matrix is the identity, so y is halved
	op(8'h15);                               // MTX_IDENTITY
	op(8'h1A);                               // MTX_MULT_3x3
	wr(32'h0000_1000); wr(0); wr(0);         // row 0
	wr(0); wr(32'h0000_0800); wr(0);         // row 1: y *= 0.5
	wr(0); wr(0); wr(32'h0000_1000);         // row 2
	op(8'h25); wr(32'h1000_0000);            // x=0, y=1.0
	exp_first = 0;
	vtx(32'h0007_F800, 32'h0008_F400, 2'd0, 15'h001F);  // 127.5, 143.25

	// 18 — MTX_MULT multiplies the current matrix on its right (C = M*C),
	//      which only shows when neither matrix is the identity: translate
	//      x by 1.0, then scale x by 0.5. M*C leaves the translation
	//      unscaled, so the origin lands on x = 1.0; the other order would
	//      scale it too and put it on 0.5, which fails here.
	op(8'h15);                               // MTX_IDENTITY
	op(8'h1C); wr(32'h0000_1000); wr(0); wr(0);  // translate x by 1.0
	op(8'h18);                               // MTX_MULT_4x4: scale x by 0.5
	wr(32'h0000_0800); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_1000); wr(0);
	wr(0); wr(0); wr(0); wr(32'h0000_1000);
	op(8'h25); wr(32'h0000_0000);            // x=0, y=0
	exp_first = 0;
	vtx(32'h000F_F000, 32'h0005_F800, 2'd0, 15'h001F);  // 255.0, 95.5

	// 19 — the transformed z leaves the engine: the same MTX_MULT path that
	//      carries x and y also carries z, so a vertex at z = 1.0 through a
	//      matrix that doubles z comes out at z = 2.0 (8192 in 4.12)
	op(8'h15);                               // MTX_IDENTITY
	op(8'h18);                               // MTX_MULT_4x4
	wr(32'h0000_1000); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_2000); wr(0);  // row 2: z *= 2.0
	wr(0); wr(0); wr(0); wr(32'h0000_1000);
	op(8'h23);                               // VTX_16 at (0, 0) with z = 1.0
	wr(32'h0000_0000);
	wr(32'h0000_1000);
	exp_first = 0;
	z_on  = 1;
	exp_z = 8;          // W = 1.0 in 12.3, the 15-bit W-buffer word
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);
	z_on  = 0;

	// ---- the perspective divide, and the view volume -------------------
	// GBATEK: screen_x = (xx+ww)*viewport_width/(2*ww) + viewport_x1, and
	// the W-buffer word is W in 12.3. Both matrices go back to identity
	// first, because case 19's MTX_MULT left a doubled z in the modelview.
	op(8'h10); wr(32'h0000_0003);   // MTX_MODE = modelview
	op(8'h15);                      // MTX_IDENTITY
	op(8'h10); wr(32'h0000_0000);   // MTX_MODE = projection

	// 21 — constant w = 2.0 from the bottom-right word, so every vertex
	//      divides by 2: (1.0, 0) maps to (4096+8192)*255/(2*8192) = 191.25
	//      and (0+8192)*191/16384 = 95.5, with a depth word of 16
	op(8'h16);                      // MTX_LOAD_4x4
	wr(32'h0000_1000); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_1000); wr(0);
	wr(0); wr(0); wr(0); wr(32'h0000_2000);
	op(8'h40); wr(32'h0000_0000);   // BEGIN_VTXS = triangles
	op(8'h25); wr(32'h0000_1000);   // x = 1.0, y = 0
	exp_first = 1;
	exp_clip  = 0;
	z_on  = 1;
	exp_z = 16;
	vtx(32'h000B_F400, 32'h0005_F800, 2'd0, 15'h001F);
	z_on  = 0;

	// 22 — w from z: row 2, column 3 is -1.0, so w = -z. At z = -2.0 the
	//      same (1.0, 0) vertex divides by 2.0 and lands in the same place
	op(8'h16);                      // MTX_LOAD_4x4
	wr(32'h0000_1000); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_1000); wr(32'hFFFF_F000);
	wr(0); wr(0); wr(0); wr(0);
	op(8'h23);                      // VTX_16: (x,y) then z
	wr(32'h0000_1000);
	wr(32'h0000_E000);              // z = -2.0 -> w = 2.0
	exp_first = 0;
	exp_clip  = 0;
	z_on  = 1;
	exp_z = 16;
	vtx(32'h000B_F400, 32'h0005_F800, 2'd0, 15'h001F);
	z_on  = 0;

	// 23 — behind the camera: z = +2.0 gives w = -2.0, so the vertex is
	//      saturated and flagged, never wrapped into a screen position
	op(8'h23);
	wr(32'h0000_1000);
	wr(32'h0000_2000);              // z = +2.0 -> w = -2.0
	exp_first = 0;
	exp_clip  = 1;
	z_on  = 1;
	exp_z = 32767;                  // the far word, so a caller sees a depth
	vtx(32'd0, 32'd0, 2'd0, 15'h001F);
	z_on  = 0;

	// 24 — w = 0 exactly: the divider does not run and the vertex is
	//      still emitted, so the next one is not swallowed
	op(8'h23);
	wr(32'h0000_1000);
	wr(32'h0000_0000);              // z = 0 -> w = 0
	exp_first = 0;
	exp_clip  = 1;
	z_on  = 1;
	exp_z = 32767;
	vtx(32'd0, 32'd0, 2'd0, 15'h001F);
	z_on  = 0;

	// 25 — past the far edge: a projection that puts w at 16384.0 is beyond
	//      the 7FFFh W word in 12.3, so the vertex is flagged too
	op(8'h16);                      // MTX_LOAD_4x4
	wr(32'h0000_1000); wr(0); wr(0); wr(0);
	wr(0); wr(32'h0000_1000); wr(0); wr(0);
	wr(0); wr(0); wr(32'h0000_1000); wr(0);
	wr(0); wr(0); wr(0); wr(32'h0400_0000);
	op(8'h23);
	wr(32'h0000_1000);
	wr(32'h0000_0000);
	exp_first = 0;
	exp_clip  = 1;
	z_on  = 1;
	exp_z = 32767;
	vtx(32'd0, 32'd0, 2'd0, 15'h001F);
	z_on  = 0;

	// 26 — the divide is not free: count the clocks from the VTX command to
	//      the emitted vertex, so a change in the divider's length shows up
	//      here rather than as a mystery in the frame rate. The projection
	//      is identity again, so w = 1.0 and the vertex lands on the centre
	op(8'h15);                      // MTX_IDENTITY (projection)
	op(8'h23);                      // VTX_16 at (0,0)
	wr(32'h0000_0000);
	wr(32'h0000_F000);              // z = -1.0
	exp_first = 0;
	exp_clip  = 0;
	lat = 0;
	while (!vtx_valid && lat < 400) begin
		@(negedge clk);
		lat = lat + 1;
	end
	$display("  vertex latency: %0d clocks", lat);
	check(lat <= 200, "a divided vertex takes under 200 clocks");
	check(vtx_x == 32'h0007_F800 && vtx_y == 32'h0005_F800,
	      "the divided vertex lands on the centre");
	check(vtx_z == 32'sd8, "its depth word is 8, one whole unit of W");
	check(vtx_clip == 1'b0, "and it is inside the view volume");
	@(negedge clk);

	// 27 — POLYGON_ATTR alpha is latched at BEGIN_VTXS and rides per vertex
	op(8'h29); wr(32'h000A_0000);            // POLYGON_ATTR alpha 10
	op(8'h40); wr(32'h0000_0000);            // BEGIN_VTXS triangles
	op(8'h25); wr(32'h0000_0000);
	exp_first = 1;
	exp_clip  = 0;
	exp_alpha = 5'd10;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);
	// a write to POLYGON_ATTR waits for the next BEGIN_VTXS
	op(8'h29); wr(32'h0014_0000);            // alpha 20, pending
	op(8'h25); wr(32'h0000_0000);
	exp_first = 0;
	exp_alpha = 5'd10;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);
	op(8'h40); wr(32'h0000_0000);            // BEGIN_VTXS applies alpha 20
	op(8'h25); wr(32'h0000_0000);
	exp_first = 1;
	exp_alpha = 5'd20;
	vtx(32'h0007_F800, 32'h0005_F800, 2'd0, 15'h001F);

	// 20 — FIFO drains: everything queued has been consumed	stat(s);
	check(s[24] == 1'b1, "FIFO empty at end");
	check(s[0] == 1'b0, "engine idle at end");

	if (errors == 0) $display("tb_geometry_engine: PASS");
	else             $display("tb_geometry_engine: %0d FAILURES", errors);
	$finish;
end

initial begin
	#200000;
	$display("tb_geometry_engine: TIMEOUT");
	$finish;
end


endmodule
