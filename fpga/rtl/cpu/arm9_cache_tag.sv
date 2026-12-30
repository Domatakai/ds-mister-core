//============================================================================
// NDS MiSTer Test — the ARM9's cache tags and line state
//
// This module is what decides whether an access is a hit, at the access's
// own address and in its own cycle, and it is where the c7 maintenance
// commands act: which line of which set and way is valid, which lines are
// dirty, and how a command turns into work on the arrays. Both caches it
// serves are wired to their data arrays now -- the data cache's line answers
// a load, the instruction cache's answers a fetch -- so a tag here is the
// difference between a bus read and an array read, and an invalidate is what
// makes the next access pay again. The arrays themselves are in
// rtl/cpu/arm9_cache_data.sv.
//
// Geometry is the ARM946E-S's, which is what CP15_CACHETYPE (0x0F0D2112)
// declares: 32-byte lines, four ways, 4 KB of data cache (32 sets) and 8 KB
// of instruction cache (64 sets). One way is one tag array, so an access
// reads four tags at once.
//
// A tag is only as wide as the memory the cache serves. Both caches serve
// main RAM: 4 MB at 0x02000000, and the whole 0x02 page reads back onto it
// (`ram_word_lo` in rtl/bus/main_bus.sv is a[21:1]). So the tag is the
// address above the line index inside those 4 MB -- 12 bits for the data
// cache, 11 for the instruction cache -- and the four mirrors of a word are
// one line rather than four. A wider tag holds a line per mirror, and a
// store through one of them leaves the others serving the old word.
//
// A write from another master reaches this module through the maintenance
// port, as `M_INVLINE`, and never through a port of its own: the by-address
// invalidate already compares the line's tag against the four ways, so the
// drop is exact and the snoop adds no read. The read matters more than it
// looks. One array read serves both users -- `rd_set` picks the command's
// set or the access's, and they can never need different ones in the same
// cycle, because a command and an access do not coincide. A second read,
// which is what a snoop port or a command-only path would need, is what
// kept the exact drop out of the device for four seeds (AREA.md). The core
// muxes the snoop onto the port and gives a c7 command priority, so a snoop
// that arrives in a command's cycle waits one.
//
// Valid and dirty are one bit per set and way, in flops, and the tags are
// the only thing in an array. That split is what makes a whole-cache
// invalidate one cycle instead of a walk over the sets, and it is exact: a
// generation bit would flip back and revalidate lines a second invalidate
// had thrown away, and a walk would let an allocation land in a set that had
// already been cleared or was about to be.
//
// The compare is combinational and the state moves on the access's own
// cycle, deliberately: software writes a line and then cleans it (a DMA
// writeback does exactly that), so a maintenance command has to see the
// store that preceded it. A registered read would put the dirty bit one
// cycle behind the store and that clean would find nothing to do. The price
// is that the tag arrays cannot go to block RAM: Quartus puts them in
// registers, and the pair costs 4,258 ALMs between them -- 2,672 for the
// instruction cache's 64 sets, 1,586 for the data cache's 32 (AREA.md's
// per-entity table, on a tree at 96% of the device's ALMs). This module no
// longer reads an array twice, which is what bought the slack back.
//
// Maintenance commands (one per pulse on `mnt`, in `mnt_cmd`):
//
//   1  invalidate the whole cache          (c7,c6,0 / c7,c5,0)
//   2  invalidate a line by address        (c7,c6,1 / c7,c5,1)
//   3  clean a line by address             (c7,c10,1)
//   4  clean and invalidate by address     (c7,c14,1)
//   5  clean a line by index               (c7,c10,2)
//   6  clean and invalidate by index       (c7,c14,2)
//   7  test and clean                      (mrc c7,c10,3)
//   8  test, clean and invalidate          (mrc c7,c14,3)
//
// The by-index forms take the way in bits 1:0 of the argument and the set
// above it -- the ARM946E-S's own encoding for them, which GBATEK does not
// spell out for the DS part. A command and an access in the same cycle is
// not a thing the core can produce; if it did, the command would win.
//============================================================================
`timescale 1ns / 1ps

module arm9_cache_tag #(
	parameter SETS  = 32,       // 32 for the data cache, 64 for the I cache
	parameter SETB  = 5,        // log2(SETS)
	parameter TAGW  = 22,       // address bits above the line
	parameter DIRTY = 1         // the instruction cache has no dirty state
) (
	input              clk,
	input              ce,
	input              reset,
	input              enable,     // c1: the cache's enable bit
	input              alloc,      // this access may take a line, not just look
	input              acc,        // one access, one-cycle pulse
	input      [31:0]  acc_addr,
	input              acc_wr,     // a store: the line it lands on is dirty
	input              mnt,        // one maintenance command
	input      [3:0]   mnt_cmd,
	input      [31:0]  mnt_arg,
	input              sn_mnt,     // this maintenance command is a snoop line
	input      [31:0]  sn_arg,
	input      [1:0]   lock_way,   // c9 lockdown: ways up to here stay
	input              lock_en,
	output             dirty_any,
	// the probe, valid in the cycle the address is presented: what the
	// core needs to decide whether to go to the bus at all
	output             hit_now,
	output      [1:0]  way_now,    // the way that hits, else the victim
	output      [1:0]  victim_now,
	// whether a line could be taken at all: with every way in the set
	// locked and none free, a fill must not write into a way that this
	// module is still calling valid
	output             alloc_ok,
	output reg         last_hit,   // the access just compared
	output reg  [1:0]  last_way,
	output reg  [3:0]  last_valid,
	output reg [15:0]  hits,
	output reg [15:0]  misses
);

	localparam M_NONE = 4'd0, M_INVALL = 4'd1, M_INVLINE = 4'd2,
	           M_CLEAN = 4'd3, M_CLEANINV = 4'd4, M_CLEANIDX = 4'd5,
	           M_CLEANINVIDX = 4'd6, M_TESTCLEAN = 4'd7,
	           M_TESTINV = 4'd8;

	//------------------------------------------------------------------
	// the four ways: tags in arrays, valid and dirty as bitmaps
	//------------------------------------------------------------------
	// No ramstyle hint: MLAB was tried on the same arrays and the fit came
	// back byte for byte identical, with the report counting no MLAB bits
	// at all (AREA.md). An asynchronous read of 32 entries is registers to
	// Quartus and stays registers until the read can be registered.
	reg [TAGW-1:0] t0 [0:SETS-1];
	reg [TAGW-1:0] t1 [0:SETS-1];
	reg [TAGW-1:0] t2 [0:SETS-1];
	reg [TAGW-1:0] t3 [0:SETS-1];

	reg [SETS-1:0] v0, v1, v2, v3;
	reg [SETS-1:0] dw0, dw1, dw2, dw3;

	// Allocation is captured in the access cycle and written to the arrays on
	// the next clock. This keeps the hit compare and the array write enable
	// out of the same path; the line is installed before any fill word is
	// written by the core.
	reg            alloc_q;
	reg [SETB-1:0] alloc_set_q;
	reg [TAGW-1:0] alloc_tag_q;
	reg [1:0]      alloc_way_q;
	reg            alloc_dirty_q;

	assign dirty_any = DIRTY ? (|dw0 | |dw1 | |dw2 | |dw3) : 1'b0;

	//------------------------------------------------------------------
	// addresses
	//------------------------------------------------------------------
	wire [SETB-1:0] set_of  = acc_addr[5 +: SETB];
	wire [TAGW-1:0] tag_of  = acc_addr[5 + SETB +: TAGW];

	wire [SETB-1:0] m_set   = mnt_arg[2 +: SETB];       // by index
	wire [1:0]      m_way   = mnt_arg[1:0];
	wire [SETB-1:0] m_a_set = mnt_arg[5 +: SETB];       // by address
	wire [TAGW-1:0] m_a_tag = mnt_arg[5 + SETB +: TAGW];

	//------------------------------------------------------------------
	// the compare, in the access's own cycle
	//------------------------------------------------------------------
	// One read per way, not two. A maintenance command and an access never
	// come in the same cycle -- the core guarantees it, and the command wins
	// if they ever do -- so the array is indexed by whichever address is
	// live this cycle: the command's while it is asserted, the access's
	// otherwise. That is one SETB-wide mux in front of each array instead of
	// a second TAGW-wide read of it, which is the ALM the by-address compare
	// used to cost.
	// every source asserts mnt with a non-NONE command; the command still
	// gates the invalidate terms below
	wire            mnt_on = mnt;
	// The snoop line bypasses the c7 argument select: its set goes straight
	// into the read mux and its tag straight into the maintenance compare.
	wire [SETB-1:0] sn_set = sn_arg[5 +: SETB];
	wire [TAGW-1:0] sn_tag = sn_arg[5 + SETB +: TAGW];
	wire [SETB-1:0] rd_set = sn_mnt ? sn_set :
	                         (mnt_on ? m_a_set : set_of);
	wire [TAGW-1:0] m_cmp_tag = sn_mnt ? sn_tag : m_a_tag;

	// A maintenance invalidate on the install cycle wins over the pending
	// line, so a snoop that lands while the line is being taken cannot be
	// left valid.
	wire inv_all  = mnt_on && (mnt_cmd == M_INVALL || mnt_cmd == M_CLEANINV ||
	                           mnt_cmd == M_TESTINV);
	wire inv_line = mnt_on && (mnt_cmd == M_INVLINE || mnt_cmd == M_CLEANINV) &&
	                (rd_set == alloc_set_q) && (m_cmp_tag == alloc_tag_q);
	wire inv_idx  = mnt_on && (mnt_cmd == M_CLEANINVIDX) &&
	                (m_set == alloc_set_q) && (m_way == alloc_way_q);

	wire [TAGW-1:0] a0 = t0[rd_set], a1 = t1[rd_set];
	wire [TAGW-1:0] a2 = t2[rd_set], a3 = t3[rd_set];
	wire [TAGW-1:0] b0 = a0, b1 = a1, b2 = a2, b3 = a3;
	wire            vv0 = v0[rd_set], vv1 = v1[rd_set];
	wire            vv2 = v2[rd_set], vv3 = v3[rd_set];

	wire h0 = vv0 && (a0 == tag_of);
	wire h1 = vv1 && (a1 == tag_of);
	wire h2 = vv2 && (a2 == tag_of);
	wire h3 = vv3 && (a3 == tag_of);
	wire [3:0] hit_vec = {h3, h2, h1, h0};

	// a way is not available to allocate into if it is locked
	wire [3:0] allow = lock_en ? (4'b1111 << (lock_way + 2'd1)) : 4'b1111;

	wire [3:0] free_vec = {(~vv3), (~vv2), (~vv1), (~vv0)} & allow;

	reg [1:0] rr_way;      // round robin among the ways that are not locked
	reg [1:0] rr0, rr1, rr2, rr3;
	always @(*) begin
		rr0 = rr_way;
		rr1 = rr_way + 2'd1;
		rr2 = rr_way + 2'd2;
		rr3 = rr_way + 2'd3;
	end

	reg [1:0] victim;
	always @(*) begin
		if      (free_vec[0]) victim = 2'd0;
		else if (free_vec[1]) victim = 2'd1;
		else if (free_vec[2]) victim = 2'd2;
		else if (free_vec[3]) victim = 2'd3;
		else if (allow[rr0])  victim = rr0;
		else if (allow[rr1])  victim = rr1;
		else if (allow[rr2])  victim = rr2;
		else                  victim = rr3;
	end

	// the line a by-address command acts on
	wire m0 = vv0 && (b0 == m_cmp_tag);
	wire m1 = vv1 && (b1 == m_cmp_tag);
	wire m2 = vv2 && (b2 == m_cmp_tag);
	wire m3 = vv3 && (b3 == m_cmp_tag);

	integer k;
	always @(posedge clk) begin
		if (reset) begin
			rr_way     <= 2'd0;
			alloc_q       <= 1'b0;
			alloc_set_q   <= {SETB{1'b0}};
			alloc_tag_q   <= {TAGW{1'b0}};
			alloc_way_q   <= 2'd0;
			alloc_dirty_q <= 1'b0;
			last_hit   <= 1'b0;
			last_way   <= 2'd0;
			last_valid <= 4'd0;
			hits       <= 16'd0;
			misses     <= 16'd0;
			v0  <= {SETS{1'b0}};
			v1  <= {SETS{1'b0}};
			v2  <= {SETS{1'b0}};
			v3  <= {SETS{1'b0}};
			dw0 <= {SETS{1'b0}};
			dw1 <= {SETS{1'b0}};
			dw2 <= {SETS{1'b0}};
			dw3 <= {SETS{1'b0}};
			for (k = 0; k < SETS; k = k + 1) begin
				t0[k] <= {TAGW{1'b0}};
				t1[k] <= {TAGW{1'b0}};
				t2[k] <= {TAGW{1'b0}};
				t3[k] <= {TAGW{1'b0}};
			end
		end else if (ce) begin
			//------------------------------------------------------
			// a maintenance command
			//------------------------------------------------------
			if (mnt && mnt_cmd != M_NONE) begin
				if (mnt_cmd == M_INVALL || mnt_cmd == M_CLEANINV ||
				    mnt_cmd == M_TESTINV) begin
					// the whole cache, in one cycle
					v0 <= {SETS{1'b0}};
					v1 <= {SETS{1'b0}};
					v2 <= {SETS{1'b0}};
					v3 <= {SETS{1'b0}};
					if (DIRTY && mnt_cmd != M_INVALL) begin
						dw0 <= {SETS{1'b0}};
						dw1 <= {SETS{1'b0}};
						dw2 <= {SETS{1'b0}};
						dw3 <= {SETS{1'b0}};
					end
				end else if (mnt_cmd == M_TESTCLEAN) begin
					if (DIRTY) begin
						dw0 <= {SETS{1'b0}};
						dw1 <= {SETS{1'b0}};
						dw2 <= {SETS{1'b0}};
						dw3 <= {SETS{1'b0}};
					end
				end else if (mnt_cmd == M_INVLINE || mnt_cmd == M_CLEAN ||
				             mnt_cmd == M_CLEANINV) begin
					if (m0 && mnt_cmd != M_CLEAN) v0[rd_set] <= 1'b0;
					if (m1 && mnt_cmd != M_CLEAN) v1[rd_set] <= 1'b0;
					if (m2 && mnt_cmd != M_CLEAN) v2[rd_set] <= 1'b0;
					if (m3 && mnt_cmd != M_CLEAN) v3[rd_set] <= 1'b0;
					if (DIRTY && mnt_cmd != M_INVLINE) begin
						if (m0) dw0[rd_set] <= 1'b0;
						if (m1) dw1[rd_set] <= 1'b0;
						if (m2) dw2[rd_set] <= 1'b0;
						if (m3) dw3[rd_set] <= 1'b0;
					end
				end else begin
					// the by-index forms
					if (mnt_cmd == M_CLEANINVIDX) begin
						case (m_way)
						2'd0: v0[m_set] <= 1'b0;
						2'd1: v1[m_set] <= 1'b0;
						2'd2: v2[m_set] <= 1'b0;
						default: v3[m_set] <= 1'b0;
						endcase
					end
					if (DIRTY) begin
						case (m_way)
						2'd0: dw0[m_set] <= 1'b0;
						2'd1: dw1[m_set] <= 1'b0;
						2'd2: dw2[m_set] <= 1'b0;
						default: dw3[m_set] <= 1'b0;
						endcase
					end
				end
			end

			//------------------------------------------------------
			// an observed access
			//------------------------------------------------------
			if (acc && !(mnt && mnt_cmd != M_NONE)) begin
				last_valid <= {v3[set_of], v2[set_of], v1[set_of], v0[set_of]};
				last_hit   <= |hit_vec;
				last_way   <= (|hit_vec) ? (hit_vec[0] ? 2'd0 : hit_vec[1] ? 2'd1 :
				                            hit_vec[2] ? 2'd2 : 2'd3)
				                        : victim;
				if (|hit_vec) hits <= hits + 16'd1;
				else          misses <= misses + 16'd1;

				if (|hit_vec) begin
					// a store to a line that is already here
					if (acc_wr && DIRTY) begin
						if (hit_vec[0]) dw0[set_of] <= 1'b1;
						if (hit_vec[1]) dw1[set_of] <= 1'b1;
						if (hit_vec[2]) dw2[set_of] <= 1'b1;
						if (hit_vec[3]) dw3[set_of] <= 1'b1;
					end
				end else if (alloc && enable && (|allow)) begin
					// Take the line on the next clock from the captured set, tag
					// and way, so the compare does not drive the array writes.
					alloc_q       <= 1'b1;
					alloc_set_q   <= set_of;
					alloc_tag_q   <= tag_of;
					alloc_way_q   <= victim;
					alloc_dirty_q <= acc_wr && DIRTY;
				end
			end

			//------------------------------------------------------
			// install the line captured on the previous access
			//------------------------------------------------------
			if (alloc_q) begin
				// an invalidate on the same cycle wins over the pending install
				if (!(inv_all || inv_line || inv_idx)) begin
					case (alloc_way_q)
					2'd0: begin t0[alloc_set_q] <= alloc_tag_q; v0[alloc_set_q] <= 1'b1; end
					2'd1: begin t1[alloc_set_q] <= alloc_tag_q; v1[alloc_set_q] <= 1'b1; end
					2'd2: begin t2[alloc_set_q] <= alloc_tag_q; v2[alloc_set_q] <= 1'b1; end
					default: begin t3[alloc_set_q] <= alloc_tag_q; v3[alloc_set_q] <= 1'b1; end
					endcase
					if (alloc_dirty_q && DIRTY) begin
						case (alloc_way_q)
						2'd0: dw0[alloc_set_q] <= 1'b1;
						2'd1: dw1[alloc_set_q] <= 1'b1;
						2'd2: dw2[alloc_set_q] <= 1'b1;
						default: dw3[alloc_set_q] <= 1'b1;
						endcase
					end
					rr_way <= alloc_way_q + 2'd1;
				end
				alloc_q <= 1'b0;
			end

		end
	end

	// the probe outputs: a comparison, not a stored result
	assign alloc_ok = |allow;
	assign hit_now = |hit_vec;
	assign way_now = hit_vec[0] ? 2'd0 :
	                 hit_vec[1] ? 2'd1 :
	                 hit_vec[2] ? 2'd2 :
	                 hit_vec[3] ? 2'd3 : victim;
	assign victim_now = victim;

endmodule
