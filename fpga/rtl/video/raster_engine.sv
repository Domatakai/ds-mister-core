//============================================================================
// NDS MiSTer Test — 3D rasterizer
//
// Milestone M3 (first slice). Takes the screen-space vertex stream from
// `geometry_engine`, assembles triangles for the active primitive mode,
// runs triangle setup and fills the covered pixels.
//
// What is real here:
//   * Triangle assembly for TRIANGLES and TRIANGLE_STRIP, with the strip
//     sliding its window (v0,v1,v2 -> v1,v2,v3). `vtx_first` marks the
//     first vertex of each BEGIN_VTXS list and restarts assembly there, so
//     a stale window never forms a triangle or joins the next list.
//   * QUADS and QUAD_STRIP: a quad (v0,v1,v2,v3) is two triangles,
//     (v0,v1,v2) then (v0,v2,v3), drawn one after the other. The quad strip
//     carries its last two vertices into the next quad, as GBATEK's
//     vertex counts say (4 + (N-1)*2 per N quads), but never across a
//     BEGIN_VTXS list boundary.
//   * Setup: integer bounding box clipped to the 256x192 screen, signed
//     area for winding, and degenerate (zero-area) primitives dropped.
//   * Fill: every pixel centre inside the bounding box is tested against
//     the three half-plane edge functions, with one covered pixel emitted
//     per cycle as an RGB555 value and a linear 256-wide address.
//   * View-volume clipping, as far as it goes: a vertex the geometry engine
//     marked outside the view volume (behind the camera or past the far
//     plane) drops its whole triangle, and the quad after it still draws.
//     Splitting a triangle that straddles an edge is later work.
//   * W-buffer depth test: a 256x192 buffer of 16-bit depths, cleared to
//     the far value at reset. The depth word is W in 12.3, as GBATEK gives
//     the 15-bit W-buffer entry (0 = closest, 7FFFh = most distant), and
//     the depth is a plane over the triangle, so
//     setup divides once: 1/S from the doubled signed area, then the
//     depth at the first fill pixel and its two steps. The fill keeps that
//     in a 16.16 accumulator and adds one step per pixel, so no divider
//     sits in the fill loop. A covered pixel is drawn only when it is
//     nearer than, or as near as, the one already there, and then writes
//     its depth back.
//
// Pixel convention: a pixel is covered when its centre falls inside the
// triangle, with edges treated as inclusive. The DS tie-break rule and
// sub-pixel (4.12) coverage land with the span fill.
//
// Pixel delivery: each accepted pixel is presented to the VRAM bus and
// held until `px_ready`, so the arbiter's SDRAM round-trip paces the fill.
//
// Vertex intake: vertices are queued 4 deep so the geometry engine can
// keep submitting while a triangle is being filled. That queue is a stop
// gap, not a solution — this slice walks the bounding box one pixel per
// cycle, which is correct but far slower than the hardware's 15-cycle
// budget, so a dense mesh overruns it and further vertices are dropped.
// Pacing the geometry engine (and span fill) is the throughput slice.
//
// What is not here yet (later M3 slices):
//   * Toon shading, edge marking, fog and blending — every covered pixel is
//     written opaque; the alpha test is in (below), using the polygon alpha
//     from POLYGON_ATTR and the ALPHA_TEST_REF / DISP3DCNT bit 2 controls.
//   * View-volume clipping of a triangle that straddles a clip edge.
//
// Alpha test: each vertex carries the polygon's 5-bit alpha from the
// geometry engine (POLYGON_ATTR bits 16-20, latched at BEGIN_VTXS). A
// covered pixel is drawn only when alpha is greater than the threshold:
// ALPHA_TEST_REF when DISP3DCNT bit 2 is set, or zero otherwise. Alpha 0
// is wireframe, using the melonDS/GBATEK span-edge rule: every covered
// pixel of the triangle's actual top row (YTop) and bottom row
// (YBottom-1) draws, and on other rows each span end draws a horizontal
// run of edge pixels. A Y-major edge runs one pixel; an X-major edge runs
// ceil(|dx|/|dy|) pixels, the horizontal shift per row. A row clipped at
// the screen edge does not become a top/bottom row unless it is the
// triangle's own YTop/YBottom-1. The fixed edge alpha is 31, so a
// reference of 31 hides wireframes and any lower reference passes them.
// The test happens before the depth write, so a rejected pixel leaves the
// depth buffer alone.
//
// Frame clear: `frame` is the core's frame-start pulse. One pulse starts a
// sweep that writes the far value into all 49,152 depth entries, one entry a
// cycle, so the loop is a counter and not a synthesis-time unroll. The sweep
// runs out of reset too, so the buffer is never left uninitialised. Vertices
// that arrive during the sweep wait in the queue and are drawn when it ends.
//
// Output colour convention: px_rgb555 = {1'b1, r5, g5, b5}. Bit 15 is the
// coverage/alpha bit of the 3D colour word; `renderer_2d` treats a frame
// halfword with bit 15 clear as transparent while it composites the 3D
// layer, so nothing needs to pre-clear the frame for black to draw.
//============================================================================
module raster_engine (
	input            clk,
	input            reset,
	input            frame,        // one-cycle pulse at frame start: clear depths

	input            vtx_valid,
	input signed [31:0] vtx_x,     // 4.12 fixed, ±2048 px
	input signed [31:0] vtx_y,
	input signed [31:0] vtx_z,     // W in 12.3, smaller is nearer
	input            vtx_clip,     // outside the view volume
	input     [14:0] vtx_color,
	input      [4:0] vtx_alpha,     // polygon alpha from POLYGON_ATTR
	input            alpha_en,      // DISP3DCNT bit 2
	input      [4:0] alpha_ref,     // ALPHA_TEST_REF
	input      [1:0] vtx_poly,
	input            vtx_first,    // first vertex since BEGIN_VTXS

	// pixel request toward VRAM — held until the arbiter accepts it
	output reg       px_valid,
	output reg [15:0] px_addr,      // linear pixel index (y*256+x)
	output reg [15:0] px_rgb555,
	input            px_ready,
	output           vtx_overflow   // a vertex arrived with the queue full
);

localparam [2:0] S_IDLE  = 3'd0,
                 S_SETUP = 3'd1,
                 S_FILL  = 3'd2,
                 S_EMIT  = 3'd3,
                 S_CLEAR = 3'd4,
                 S_DIV   = 3'd5,
                 S_PLANE = 3'd6,
                 S_WSUM  = 3'd7;

localparam [1:0] P_TRIANGLES = 2'd0,
                 P_QUADS     = 2'd1,
                 P_STRIP     = 2'd2,
                 P_QSTRIP    = 2'd3;

//------------------------------------------------------------------
// Vertex queue — {alpha(5), clip(1), first(1), poly(2), colour(15),
//                 z(32), y(32), x(32)}
//------------------------------------------------------------------
localparam VF_ALPHA = 115, VF_CLIP = 114, VF_FIRST = 113, VF_POLY = 112,
           VF_COL = 96, VF_Z = 64, VF_Y = 32, VF_X = 0;

reg [119:0] vfifo [0:3];
reg  [1:0] vf_wr = 2'd0;
reg  [1:0] vf_rd = 2'd0;
reg  [2:0] vf_cnt = 3'd0;

reg  [2:0]  state = S_CLEAR;

wire       vf_empty = (vf_cnt == 3'd0);
wire       vf_full  = (vf_cnt == 3'd4);
assign vtx_overflow = vtx_valid && vf_full;
wire       vf_push  = vtx_valid && !vf_full;
wire       vf_pop   = (state == S_IDLE) && !vf_empty;
wire [119:0] vf_head = vfifo[vf_rd];

// triangle vertices, integer screen coordinates
reg signed [15:0] ax = 0, ay = 0;
reg signed [15:0] bx = 0, by = 0;
reg signed [15:0] cx = 0, cy = 0;

// a corner outside the view volume drops the whole triangle: GBATEK says a
// polygon fully outside is not stored, and a chopped one is later work
reg         aclip = 1'b0, bclip = 1'b0, cclip = 1'b0;

// and their depths in W 12.3, straight from the geometry engine
reg signed [31:0] az = 0, bz = 0, cz = 0;

reg [15:0] vertex_count = 0;
reg  [15:0] cur_rgb = 16'h7FFF;
reg   [4:0] cur_alpha = 5'd31;

// the four corners of the quad being assembled, and what the fill does
// when the current triangle is done: 0 to idle, 1 to draw the second
// triangle of the quad, 2 to finish it. q_strip says the quad came from
// a quad strip, whose last two corners open the next quad.
reg signed [15:0] qa_x = 0, qa_y = 0, qb_x = 0, qb_y = 0;
reg signed [15:0] qc_x = 0, qc_y = 0, qd_x = 0, qd_y = 0;
reg signed [31:0] qa_z = 0, qb_z = 0, qc_z = 0, qd_z = 0;
reg         qa_c = 1'b0, qb_c = 1'b0, qc_c = 1'b0, qd_c = 1'b0;
reg  [1:0]  q_after = 2'd0;
reg         q_strip = 1'b0;

// a mode change restarts assembly, so a stale window never forms a triangle
wire [1:0]  q_poly  = vf_head[VF_POLY:VF_POLY-1];
wire [14:0] q_col   = vf_head[VF_COL+14:VF_COL];
wire  [4:0] q_alpha = vf_head[VF_ALPHA+4:VF_ALPHA];
wire        q_first = vf_head[VF_FIRST];
wire        q_clip  = vf_head[VF_CLIP];
// the first vertex of a list restarts assembly, so a partial strip can
// never join the list that comes after it
wire [15:0] vcount  = q_first ? 16'd0 : vertex_count;
wire signed [31:0] qz = $signed(vf_head[VF_Z+31:VF_Z]);

// fill state
// the fill window: the y start needs no register of its own, because py is
// loaded with it in S_SETUP and only ever counts up from there
reg signed [15:0] bbox_x0 = 0, bbox_x1 = 0, bbox_y1 = 0;
reg signed [15:0] px = 0, py = 0;
reg signed [31:0] area = 0;

//------------------------------------------------------------------
// W-buffer — 256x192 depths, 4.12 truncated to 16 bits (sign, 3 integer
// bits, 12 fraction), cleared to the far value. A cleared entry is the
// largest value, so any drawn pixel is nearer than it.
//------------------------------------------------------------------
localparam [15:0] W_FAR = 16'sh7FFF;

reg signed [15:0] wbuf [0:49151];

// the clear sweep: one entry a cycle, and a request latched by the frame
// pulse so a clear never lands inside a triangle
reg  [15:0] clr_i   = 16'd0;
reg         clr_req = 1'b0;

// depth DDA, 16.16: this pixel, the current row's first column, and the
// steps in x and y. Setup loads all four; the fill only adds.
// 40 bits of 16.16 is ±2^23 depth units, far past the 12.3 word's range
reg signed [39:0] wdda  = 0;
reg signed [39:0] wrow  = 0;
reg signed [39:0] wstep_x = 0;
reg signed [39:0] wstep_y = 0;

wire [15:0] paddr = ({8'd0, py[7:0]} << 8) | {8'd0, px[7:0]};

// the queued vertex, in integer pixels. The screen is 256 wide, so the low
// 16 bits of the fixed-point shift are the whole coordinate
wire signed [31:0] qx32 = $signed(vf_head[VF_X+31:VF_X]) >>> 12;
wire signed [31:0] qy32 = $signed(vf_head[VF_Y+31:VF_Y]) >>> 12;
wire signed [15:0] qvx  = qx32[15:0];
wire signed [15:0] qvy  = qy32[15:0];

// queued colour is hardware BGR555 (bits 0-4 red, 5-9 green, 10-14 blue)

//------------------------------------------------------------------
// Setup helpers — bounding box + signed area from the live vertices
//------------------------------------------------------------------
wire signed [15:0] min_x = (ax < bx) ? ((ax < cx) ? ax : cx) : ((bx < cx) ? bx : cx);
wire signed [15:0] max_x = (ax > bx) ? ((ax > cx) ? ax : cx) : ((bx > cx) ? bx : cx);
wire signed [15:0] min_y = (ay < by) ? ((ay < cy) ? ay : cy) : ((by < cy) ? by : cy);
wire signed [15:0] max_y = (ay > by) ? ((ay > cy) ? ay : cy) : ((by > cy) ? by : cy);

wire signed [15:0] clamp_x0 = (min_x < 0) ? 16'sd0 : (min_x > 16'sd255) ? 16'sd255 : min_x;
wire signed [15:0] clamp_x1 = (max_x < 0) ? 16'sd0 : (max_x > 16'sd255) ? 16'sd255 : max_x;
wire signed [15:0] clamp_y0 = (min_y < 0) ? 16'sd0 : (min_y > 16'sd191) ? 16'sd191 : min_y;
wire signed [15:0] clamp_y1 = (max_y < 0) ? 16'sd0 : (max_y > 16'sd191) ? 16'sd191 : max_y;

wire signed [14:0] edge_ab_x = ($signed(bx) - $signed(ax)) * 2;
wire signed [14:0] edge_ab_y = ($signed(by) - $signed(ay)) * 2;
wire signed [14:0] edge_bc_x = ($signed(cx) - $signed(bx)) * 2;
wire signed [14:0] edge_bc_y = ($signed(cy) - $signed(by)) * 2;
wire signed [14:0] edge_ca_x = ($signed(ax) - $signed(cx)) * 2;
wire signed [14:0] edge_ca_y = ($signed(ay) - $signed(cy)) * 2;

wire signed [31:0] area_w = ($signed(bx) - $signed(ax)) * ($signed(cy) - $signed(ay)) -
                           ($signed(by) - $signed(ay)) * ($signed(cx) - $signed(ax));

// the edge spans, in 64 bits, so a step product cannot wrap
wire signed [63:0] wab_x = $signed(bx) - $signed(ax);
wire signed [63:0] wab_y = $signed(by) - $signed(ay);
wire signed [63:0] wbc_x = $signed(cx) - $signed(bx);
wire signed [63:0] wbc_y = $signed(cy) - $signed(by);
wire signed [63:0] wca_x = $signed(ax) - $signed(cx);
wire signed [63:0] wca_y = $signed(ay) - $signed(cy);

wire bbox_ok = (clamp_x0 <= clamp_x1) && (clamp_y0 <= clamp_y1) &&
               (area_w != 32'sd0) && !(aclip || bclip || cclip);

//------------------------------------------------------------------
// Edge test at the centre of the current pixel: doubled coordinates keep
// the half-pixel offset in integer arithmetic (max 512 x 512 products).
//------------------------------------------------------------------
// doubled coordinates fit 16 bits (±2048 px) and the edge products 28
reg signed [15:0] px2, py2, ax2, ay2;
reg signed [27:0] e0, e1, e2;
reg               covered;

// the same three functions at the first fill pixel, for setup
reg signed [15:0] sx2, sy2;
reg signed [27:0] se0, se1, se2;

always @(*) begin
	ax2 = $signed(ax) * 2;
	ay2 = $signed(ay) * 2;
	px2 = ($signed({16'd0, px}) * 2) + 32'sd1;
	py2 = ($signed({16'd0, py}) * 2) + 32'sd1;

	e0 = edge_ab_x * (py2 - ay2) - edge_ab_y * (px2 - ax2);
	e1 = edge_bc_x * (py2 - ($signed(by) * 2)) - edge_bc_y * (px2 - ($signed(bx) * 2));
	e2 = edge_ca_x * (py2 - ($signed(cy) * 2)) - edge_ca_y * (px2 - ($signed(cx) * 2));

	covered = (area > 0) ? ((e0 >= 0) && (e1 >= 0) && (e2 >= 0))
	                     : ((e0 <= 0) && (e1 <= 0) && (e2 <= 0));

	sx2 = ($signed(clamp_x0) * 2) + 32'sd1;
	sy2 = ($signed(clamp_y0) * 2) + 32'sd1;
	se0 = edge_ab_x * (sy2 - ay2) - edge_ab_y * (sx2 - ax2);
	se1 = edge_bc_x * (sy2 - ($signed(by) * 2)) - edge_bc_y * (sx2 - ($signed(bx) * 2));
	se2 = edge_ca_x * (sy2 - ($signed(cy) * 2)) - edge_ca_y * (sx2 - ($signed(cx) * 2));
end

//------------------------------------------------------------------
// Depth plane. The edge functions are the sub-triangle areas, so e1
// weighs A, e2 weighs B and e0 weighs C; they scale with the doubled
// coordinates, so their sum S is 4*area_w whatever pixel it is. The
// numerator N = e1*az + e2*bz + e0*cz is linear in the pixel centre, so
// setup divides once (1/S with 32 fraction bits) and keeps the depth at
// the first fill pixel and its two steps in 16.16. The divide is serial:
// 33 restoring steps over S_DIV, which costs 33 clocks a triangle and one
// adder here instead of the 64-bit divider the fitter had to place.
//------------------------------------------------------------------
wire signed [63:0] wS     = $signed(area_w) <<< 2;
wire signed [63:0] wSabs  = (wS < 0) ? -wS : wS;

reg  [39:0] wdiv_rem = 40'd0;   // S is under 2^29, so 40 bits hold it
reg  [33:0] wdiv_quo = 34'd0;   // 2^32/S needs 33 bits when S is 1
reg  [5:0]  wdiv_cnt = 6'd0;
reg  [39:0] wdiv_den = 40'd0;
reg         wdiv_neg = 1'b0;
reg signed [39:0] winv_r = 40'd0;

wire [39:0] wdiv_dbl = {wdiv_rem[38:0], 1'b0} |
                       ((wdiv_cnt == 6'd0) ? 40'd1 : 40'd0);
wire        wdiv_bit = (wdiv_dbl >= wdiv_den);
wire [39:0] wdiv_nxt = wdiv_bit ? (wdiv_dbl - wdiv_den) : wdiv_dbl;
wire [33:0] wquo_nxt = {wdiv_quo[32:0], wdiv_bit};

wire signed [39:0] winv = winv_r;

// N = e1*az + e2*bz + e0*cz, dN/dx = az*de1 + bz*de2 + cz*de0 with de/px
// = -4 * the edge's y span, and dN/dy the same with +4 and the x span.
// That is nine products of an edge function and a vertex depth, and N/S is
// in 4.12: 28 of the 32 fraction bits of the product come back out and 4
// stay, so the result is world depth in 16.16.
//
// One 64x40 multiplier covers all twelve products. S_WSUM walks the nine, one
// a clock, and keeps the three sums; S_PLANE then walks it three more times
// to scale each sum by the same 1/S. Every operand keeps its value in its
// width -- the edge spans are within 18 bits, the depths in 32 and 1/S in 40
// -- so each product is the one the parallel expression formed.
reg  [3:0]  wsum_n = 4'd0;          // 0..8: edge term x vertex depth
reg signed [63:0] wacc   = 64'sd0;  // the terms so far in this group
reg signed [63:0] wN_r   = 64'sd0;
reg signed [63:0] wdNx_r = 64'sd0;
reg signed [63:0] wdNy_r = 64'sd0;


reg  [1:0]  wmul_n = 2'd0;          // 0..2: the depth, then its two steps
reg signed [63:0] wmul_a = 64'sd0;
reg signed [39:0] wmul_b = 40'sd0;
wire signed [63:0] wmul   = wmul_a * wmul_b;
wire signed [63:0] wsum   = wacc + wmul;            // this group's sum so far
wire signed [63:0] wscale = (wmul + 64'sd134217728) >>> 28;

always @(*) begin
	wmul_a = 64'sd0;
	wmul_b = 40'sd0;
	if (state == S_WSUM) begin
		case (wsum_n)
		4'd0: begin wmul_a = se1; wmul_b = az; end     // N
		4'd1: begin wmul_a = se2; wmul_b = bz; end
		4'd2: begin wmul_a = se0; wmul_b = cz; end
		4'd3: begin wmul_a = wbc_y; wmul_b = az; end   // dN/dx
		4'd4: begin wmul_a = wca_y; wmul_b = bz; end
		4'd5: begin wmul_a = wab_y; wmul_b = cz; end
		4'd6: begin wmul_a = wbc_x; wmul_b = az; end   // dN/dy
		4'd7: begin wmul_a = wca_x; wmul_b = bz; end
		default: begin wmul_a = wab_x; wmul_b = cz; end
		endcase
	end else begin
		// S_PLANE: the depth, then its two steps, each times 1/S
		case (wmul_n)
		2'd1:    wmul_a = wdNx_r;
		2'd2:    wmul_a = wdNy_r;
		default: wmul_a = wN_r;
		endcase
		wmul_b = winv;
	end
end

// the depth of this pixel is the accumulator shifted to 4.12: one 4.12
// LSB is 16 accumulator LSBs, so the word is bits 19 down to 4
wire signed [15:0] wdepth = wdda[19:4];
wire               wpass  = (wdepth <= wbuf[paddr]);

// wireframe edges: melonDS span-edge rule. Row YTop and row YBottom-1
// draw the whole span. Other rows draw the left/right span ends: a
// Y-major edge is one pixel; an X-major edge is ceil(|dx|/|dy|) pixels,
// the horizontal shift per row. The distance from a pixel centre to an
// edge line is |e| / (4|dy|) pixels, so |e| < 4|dy|*edgeLen is the exact
// run test. An edge only bounds rows between its own two vertex Y values;
// a row clipped by the screen is not a top/bottom row unless it really is
// YTop or YBottom-1.
wire  [4:0]        alpha_thr = alpha_en ? alpha_ref : 5'd0;
wire               wire_poly = (cur_alpha == 5'd0);
wire  [4:0]        eff_alpha = wire_poly ? 5'd31 : cur_alpha;
wire               apass     = (eff_alpha > alpha_thr);

function [15:0] abs16;
	input signed [15:0] v;
	begin
		abs16 = v[15] ? -v : v;
	end
endfunction
function [15:0] wf_len;
	input [15:0] adx, ady;
	begin
		if (ady == 16'd0) wf_len = 16'd0;
		else if (adx <= ady) wf_len = 16'd1;
		else wf_len = (adx + ady - 16'd1) / ady;
	end
endfunction
wire signed [15:0] ab_dx = bx - ax;
wire signed [15:0] ab_dy = by - ay;
wire signed [15:0] bc_dx = cx - bx;
wire signed [15:0] bc_dy = cy - by;
wire signed [15:0] ca_dx = ax - cx;
wire signed [15:0] ca_dy = ay - cy;
wire [15:0] ab_ax = abs16(ab_dx), ab_ay = abs16(ab_dy);
wire [15:0] bc_ax = abs16(bc_dx), bc_ay = abs16(bc_dy);
wire [15:0] ca_ax = abs16(ca_dx), ca_ay = abs16(ca_dy);
wire [15:0] ab_len = wf_len(ab_ax, ab_ay);
wire [15:0] bc_len = wf_len(bc_ax, bc_ay);
wire [15:0] ca_len = wf_len(ca_ax, ca_ay);
wire [27:0] ab_thr = ({12'd0, ab_ay} * {12'd0, ab_len}) <<< 2;
wire [27:0] bc_thr = ({12'd0, bc_ay} * {12'd0, bc_len}) <<< 2;
wire [27:0] ca_thr = ({12'd0, ca_ay} * {12'd0, ca_len}) <<< 2;
wire signed [27:0] e0_abs = (e0 < 0) ? -e0 : e0;
wire signed [27:0] e1_abs = (e1 < 0) ? -e1 : e1;
wire signed [27:0] e2_abs = (e2 < 0) ? -e2 : e2;
wire [15:0] ab_y0 = (ay < by) ? ay : by;
wire [15:0] ab_y1 = (ay > by) ? ay : by;
wire [15:0] bc_y0 = (by < cy) ? by : cy;
wire [15:0] bc_y1 = (by > cy) ? by : cy;
wire [15:0] ca_y0 = (cy < ay) ? cy : ay;
wire [15:0] ca_y1 = (cy > ay) ? cy : ay;
wire ab_active = (py >= $signed(ab_y0)) && (py < $signed(ab_y1));
wire bc_active = (py >= $signed(bc_y0)) && (py < $signed(bc_y1));
wire ca_active = (py >= $signed(ca_y0)) && (py < $signed(ca_y1));
wire on_ab = ab_active && (ab_dy != 16'sd0) &&
             (e0_abs < $signed(ab_thr));
wire on_bc = bc_active && (bc_dy != 16'sd0) &&
             (e1_abs < $signed(bc_thr));
wire on_ca = ca_active && (ca_dy != 16'sd0) &&
             (e2_abs < $signed(ca_thr));
wire wf_tb = (py == min_y) || (py == (max_y - 16'sd1));
wire edge_px = covered && (wf_tb || on_ab || on_bc || on_ca);
wire draw_px = wire_poly ? edge_px : covered;

// one step per pixel; a row wrap returns to the row start plus one step
// down, and the fill takes this branch in both S_FILL and S_EMIT
wire               wwrap  = (px >= bbox_x1);
wire signed [39:0] wrow_nx = wwrap ? (wrow + wstep_y) : wrow;
wire signed [39:0] wdda_nx = wwrap ? (wrow + wstep_y) : (wdda + wstep_x);

//------------------------------------------------------------------
// After a triangle: the quad's second one, or back to idle. The quad
// strip keeps its last two corners as the next quad's first two, so the
// vertex count resumes at two and the next vertex is that quad's v2.
//------------------------------------------------------------------
task quad_next;
	begin
		case (q_after)
		2'd1: begin
			ax <= qa_x; ay <= qa_y; az <= qa_z;
			aclip <= qa_c;
			bx <= qc_x; by <= qc_y; bz <= qc_z;
			bclip <= qc_c;
			cx <= qd_x; cy <= qd_y; cz <= qd_z;
			cclip <= qd_c;
			q_after <= 2'd2;
			state   <= S_SETUP;
		end
		2'd2: begin
			q_after <= 2'd0;
			if (q_strip) begin
				qa_x <= qc_x; qa_y <= qc_y; qa_z <= qc_z;
				qa_c <= qc_c;
				qb_x <= qd_x; qb_y <= qd_y; qb_z <= qd_z;
				qb_c <= qd_c;
				vertex_count <= 16'd2;
			end
			state <= S_IDLE;
		end
		default: state <= S_IDLE;
		endcase
	end
endtask

//------------------------------------------------------------------
// Vertex queue, triangle assembly, setup and fill
//------------------------------------------------------------------
always @(posedge clk) begin
	if (reset) begin
		state        <= S_CLEAR;   // the sweep that follows fills the buffer
		clr_i        <= 16'd0;
		clr_req      <= 1'b0;
		vertex_count <= 16'd0;
		cur_rgb      <= 16'h7FFF;
		cur_alpha    <= 5'd31;
		px_valid     <= 1'b0;
		px_addr      <= 16'd0;
		px_rgb555    <= 16'd0;
		vf_wr        <= 2'd0;
		vf_rd        <= 2'd0;
		vf_cnt       <= 3'd0;
		ax <= 0; ay <= 0; bx <= 0; by <= 0; cx <= 0; cy <= 0;
		az <= 0; bz <= 0; cz <= 0;
		aclip <= 1'b0; bclip <= 1'b0; cclip <= 1'b0;
		qa_x <= 0; qa_y <= 0; qb_x <= 0; qb_y <= 0;
		qc_x <= 0; qc_y <= 0; qd_x <= 0; qd_y <= 0;
		qa_z <= 0; qb_z <= 0; qc_z <= 0; qd_z <= 0;
		qa_c <= 1'b0; qb_c <= 1'b0; qc_c <= 1'b0; qd_c <= 1'b0;
		q_after <= 2'd0;
		q_strip <= 1'b0;
		px <= 0; py <= 0; area <= 0;
		bbox_x0 <= 0; bbox_x1 <= 0; bbox_y1 <= 0;
		wdda <= 0; wrow <= 0; wstep_x <= 0; wstep_y <= 0;
		wdiv_rem <= 40'd0; wdiv_quo <= 34'd0; wdiv_cnt <= 6'd0;
		wdiv_den <= 40'd0; wdiv_neg <= 1'b0; winv_r <= 40'd0;
		wmul_n   <= 2'd0;
		wsum_n   <= 4'd0; wacc <= 64'sd0;
		wN_r <= 64'sd0; wdNx_r <= 64'sd0; wdNy_r <= 64'sd0;
	end else begin
		// px_valid is only cleared by the handshake in S_EMIT (and reset),
		// so a request stays asserted until the arbiter accepts it.
		if (frame) clr_req <= 1'b1;

		if (vf_push) begin
			vfifo[vf_wr] <= {vtx_alpha, vtx_clip, vtx_first, vtx_poly,
			                vtx_color, vtx_z, vtx_y, vtx_x};
			vf_wr        <= vf_wr + 2'd1;
		end

		case (state)
		S_CLEAR: begin
			// one entry a cycle: 49,152 clocks is a counter here, so the
			// depth buffer no longer needs a synthesis-time loop
			wbuf[clr_i] <= W_FAR;
			clr_i       <= clr_i + 16'd1;
			if (clr_i == 16'd49151) state <= S_IDLE;
		end

		S_IDLE: begin
			if (clr_req) begin
				clr_i   <= 16'd0;
				clr_req <= 1'b0;
				state   <= S_CLEAR;
			end else if (!vf_empty) begin
				vf_rd  <= vf_rd + 2'd1;
				cur_rgb <= {1'b0, q_col};
				cur_alpha <= q_alpha;

				case (q_poly)
				P_TRIANGLES: begin
					case (vcount)
					16'd0: begin ax <= qvx; ay <= qvy; az <= qz;
					            aclip <= q_clip;
					            vertex_count <= 16'd1; end
					16'd1: begin bx <= qvx; by <= qvy; bz <= qz;
					            bclip <= q_clip;
					            vertex_count <= 16'd2; end
					default: begin
						cx <= qvx; cy <= qvy; cz <= qz;
						cclip <= q_clip;
						vertex_count <= 16'd0;
						state <= S_SETUP;
					end
					endcase
				end

				P_STRIP: begin
					case (vcount)
					16'd0: begin ax <= qvx; ay <= qvy; az <= qz;
					            aclip <= q_clip;
					            vertex_count <= 16'd1; end
					16'd1: begin bx <= qvx; by <= qvy; bz <= qz;
					            bclip <= q_clip;
					            vertex_count <= 16'd2; end
					16'd2: begin
						// first triangle of the strip: (A,B,C)
						cx <= qvx; cy <= qvy; cz <= qz;
						cclip <= q_clip;
						vertex_count <= 16'd3;
						state <= S_SETUP;
					end
					default: begin
						// window slides: (A,B,C) -> (B,C,new)
						cx <= qvx;        cy <= qvy;        cz <= qz;
						cclip <= q_clip;
						ax <= bx;         ay <= by;         az <= bz;
						aclip <= bclip;
						bx <= cx;         by <= cy;         bz <= cz;
						bclip <= cclip;
						vertex_count <= 16'd3;
						state <= S_SETUP;
					end
					endcase
				end

				P_QUADS, P_QSTRIP: begin
					case (vcount)
					16'd0: begin qa_x <= qvx; qa_y <= qvy; qa_z <= qz;
					            qa_c <= q_clip;
					            vertex_count <= 16'd1; end
					16'd1: begin qb_x <= qvx; qb_y <= qvy; qb_z <= qz;
					            qb_c <= q_clip;
					            vertex_count <= 16'd2; end
					16'd2: begin qc_x <= qvx; qc_y <= qvy; qc_z <= qz;
					            qc_c <= q_clip;
					            vertex_count <= 16'd3; end
					default: begin
						// the fourth corner. A separate quad is
						// (TL,BL,BR,TR), so its first triangle is
						// (v0,v1,v2); a quad strip's quads are laid out
						// TL,BL,TR,BR and take the diagonal v0-v3
						qd_x <= qvx;        qd_y <= qvy;        qd_z <= qz;
						qd_c <= q_clip;
						ax   <= qa_x;       ay   <= qa_y;       az   <= qa_z;
						aclip <= qa_c;
						bx   <= qb_x;       by   <= qb_y;       bz   <= qb_z;
						bclip <= qb_c;
						cx   <= (q_poly == P_QSTRIP) ? qvx : qc_x;
						cy   <= (q_poly == P_QSTRIP) ? qvy : qc_y;
						cz   <= (q_poly == P_QSTRIP) ? qz  : qc_z;
						cclip <= (q_poly == P_QSTRIP) ? q_clip : qc_c;
						vertex_count <= 16'd0;
						q_strip <= (q_poly == P_QSTRIP);
						q_after <= 2'd1;
						state   <= S_SETUP;
					end
					endcase
				end

				default: vertex_count <= 16'd0;
				endcase
			end
		end

		S_SETUP: begin
			area    <= area_w;
			bbox_x0 <= clamp_x0;
			bbox_x1 <= clamp_x1;
			bbox_y1 <= clamp_y1;
			if (wS == 0) begin
				// a zero area has no depth plane: the fill rejects every pixel
				winv_r  <= 40'd0;
				wrow    <= 0;
				wdda    <= 0;
				wstep_x <= 0;
				wstep_y <= 0;
				if (bbox_ok) begin
					px    <= clamp_x0;
					py    <= clamp_y0;
					state <= S_FILL;
				end else begin
					quad_next;
				end
			end else begin
				wdiv_den <= wSabs[39:0];
				wdiv_neg <= (wS < 0);
				wdiv_rem <= 40'd0;
				wdiv_quo <= 34'd0;
				wdiv_cnt <= 6'd0;
				state    <= S_WSUM;
			end
		end

		S_WSUM: begin
			// one product a clock; the third of each group completes a sum
			wacc <= wsum;
			// the groups are three long, so they end at 2, 5 and 8
			if (wsum_n == 4'd2 || wsum_n == 4'd5 || wsum_n == 4'd8) begin
				case (wsum_n)
				4'd2:    wN_r   <= wsum;
				4'd5:    wdNx_r <= -(wsum <<< 2);
				default: wdNy_r <=  (wsum <<< 2);
				endcase
				wacc <= 64'sd0;
			end
			if (wsum_n == 4'd8) begin
				wsum_n <= 4'd0;
				state  <= S_DIV;
			end else begin
				wsum_n <= wsum_n + 4'd1;
			end
		end

		S_DIV: begin
			// one restoring step: shift the remainder in, subtract when it
			// fits, and shift the quotient bit in
			wdiv_rem <= wdiv_nxt;
			wdiv_quo <= wquo_nxt;
			if (wdiv_cnt == 6'd32) begin
				winv_r <= wdiv_neg ? -$signed({6'd0, wquo_nxt})
				                   :  $signed({6'd0, wquo_nxt});
				state  <= S_PLANE;
			end else begin
				wdiv_cnt <= wdiv_cnt + 6'd1;
			end
		end

		S_PLANE: begin
			case (wmul_n)
			2'd0: begin
				// the depth at the first fill pixel, for the row and the walker
				wrow   <= wscale;
				wdda   <= wscale;
				wmul_n <= 2'd1;
			end
			2'd1: begin
				wstep_x <= wscale;
				wmul_n  <= 2'd2;
			end
			default: begin
				wstep_y <= wscale;
				wmul_n  <= 2'd0;
				if (bbox_ok) begin
					px    <= clamp_x0;
					py    <= clamp_y0;
					state <= S_FILL;
				end else begin
					quad_next;
				end
			end
			endcase
		end

		S_FILL: begin
			if (draw_px && wpass && apass) begin
				// hand the pixel to the VRAM master and wait for its ack;
				// the depth goes into the buffer now, so the next triangle
				// through this pixel is tested against it
				wbuf[paddr] <= wdepth;
				px_valid  <= 1'b1;
				px_addr   <= paddr;
				// coverage bit 15 set: the compositor treats a clear bit as
				// transparent, so a black polygon still draws
				px_rgb555 <= {1'b1, cur_rgb[14:0]};
				state     <= S_EMIT;
			end else if (px >= bbox_x1) begin
				px   <= bbox_x0;
				wrow <= wrow_nx;
				wdda <= wdda_nx;
				if (py >= bbox_y1) quad_next;
				else               py <= py + 16'sd1;
			end else begin
				px   <= px + 16'sd1;
				wdda <= wdda_nx;
			end
		end

		S_EMIT: begin
			if (px_ready) begin
				px_valid <= 1'b0;
				state    <= S_FILL;
				if (px >= bbox_x1) begin
					px   <= bbox_x0;
					wrow <= wrow_nx;
					wdda <= wdda_nx;
					if (py >= bbox_y1) quad_next;
					else               py <= py + 16'sd1;
				end else begin
					px   <= px + 16'd1;
					wdda <= wdda_nx;
				end
			end
		end

		default: state <= S_IDLE;
		endcase

		vf_cnt <= vf_cnt + (vf_push ? 3'd1 : 3'd0) - (vf_pop ? 3'd1 : 3'd0);
	end
end

wire _unused = &{1'b0};
	// Read the sink so the analyser does not call it "assigned but never read"
	// (warning 10036). The branch cannot be taken and synthesises to nothing:
	// measured on a throwaway module, the warning goes from 1 to 0 with this
	// line and the netlist is unchanged.
	always @(*) if (_unused) begin end


endmodule
