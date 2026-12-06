//============================================================================
// NDS MiSTer Test — OSD left-edge alignment bench
//
//   iverilog -g2012 -o /tmp/tb_osd_align tb/tb_osd_align.sv sys/osd.v
//   vvp /tmp/tb_osd_align +LINE=512
//
// The cut in docs/osd-cut.patch registers the compare that starts the OSD's
// line, against `h_osd_start - 1` so that the one added flop delays the
// register without delaying the pixel. Until this bench nothing simulated
// that claim: it was arithmetic on a counter.
//
// The bench loads a menu of all-ones bytes, so every pixel the OSD draws is
// lit and `dout` is nonzero exactly where the OSD covers the picture -- the
// video in is driven at zero every clock. It then prints one line per output
// line: how many pixels the OSD covered and the first and last column it
// landed on. The column it should land on is the module's own arithmetic,
// named here rather than copied from a trace:
//
//   h_osd_start = ((dsp_width - osd_w) >> 1) - 2      (osd_w = 256)
//
// The drawn edge is that column plus a constant from the output pipeline, so
// this bench does not assert the absolute column: it asserts the two things
// it can justify. The OSD covers exactly OSD_W pixels on every line it draws,
// and the edge follows the arithmetic -- widening the line by 128 pixels must
// move it by 64, which is what the checker compares across two widths. What
// the cut has to leave alone is the trace itself, and that is compared.
//
// The video runs drive a picture instead of zero: a bar of MARK on BG between
// MARK_AT and MARK_AT + MARK_W of every line, left of the overlay. The overlay
// does not replace the picture, it rewrites it -- each channel becomes
// {1, 1, OSD_COLOR[n], din[7:3]} -- so the bench prints what the picture did
// as well as where the overlay landed: how many pixels are still exactly MARK,
// how many are something else, and the value of the first such pixel. A run
// passes when the overlay covers OSD_W pixels, the bar is MARK_W wide, every
// remaining pixel is the background, and the one composite value is the one
// the module's rule predicts. What it proves is that the picture does not move
// the overlay and that the overlay is drawn over live video rather than over a
// zero held by the harness.
//
// TAPS is how many bench registers sit in front of the picture, with the sync
// on time. No design does that; it is the control, and the checker walks it
// from 0 to 3: every register must move the bar one column further from the
// overlay, which is what makes a slip between the two visible. `din` is
// assigned half a clock before the posedge that samples it (the loop waits on
// the negedge first), so a register really is one column; assigned on the
// edge, the first one would move the bar two and the ladder would not line up.
//============================================================================
`timescale 1ns / 1ps

module tb_osd_align;

parameter LINE    = 512;      // active clocks per line, so dsp_width
parameter LINES   = 60;       // active lines per frame
parameter SETTLE  = 1;        // frames before the menu is enabled: one
                              // learns dsp_width and starts the enable
                              // shift; the overlay is drawn on the last two
                              // of SETTLE + FRAMES frames either way
parameter FRAMES  = 4;        // the menu registers update every other frame
parameter OSD_W   = 256;
parameter DELAY   = 0;        // one clk_video on every input at once: what
                              // ascal's output stage does to the video
parameter [23:0] MARK = 24'h000000;  // the picture in `din`: a bar of this
parameter [23:0] BG   = 24'h000000;  // colour on a background of this one
parameter MARK_AT = 40;              // where the bar starts in the line
parameter MARK_W  = 32;              // and how many pixels it is
parameter FILL    = 0;               // the whole line is MARK: the level
                                     // the overlay is drawn on top of
parameter TAPS    = 0;               // bench registers on the picture, sync
                                     // on time: the control, 0..3, and each
                                     // one must move the bar one column
parameter PIC_LAG = 1;               // columns the picture trails the
                                     // harness's window: `din` has half a
                                     // clock of setup, so the module's
                                     // `din`->`dout` path shows up one column
                                     // after `de_in`->`de_out`. The one
                                     // place this number is written; the
                                     // checker reads it from the trace


localparam OSD_H = 64;

reg clk_video = 0;
always #3.366 clk_video = ~clk_video;      // 148.5 MHz, pll_hdmi / 3

reg clk_sys = 0;
always #5 clk_sys = ~clk_sys;              // 100 MHz, the menu's write port

reg         io_osd = 0, io_strobe = 0;
reg  [15:0] io_din = 16'h0000;
reg  [23:0] din = 24'h000000;
reg         de_in = 0, hs_in = 0, vs_in = 0;

reg  [23:0] din_d = 24'h000000, din_d2 = 24'h000000, din_d3 = 24'h000000;
always @(posedge clk_video) begin
	din_d  <= din;
	din_d2 <= din_d;
	din_d3 <= din_d2;
end

wire [23:0] din_w = TAPS == 0 ? din :
                    TAPS == 1 ? din_d :
                    TAPS == 2 ? din_d2 : din_d3;

reg  [23:0] din_q = 24'h000000;
reg         de_q = 0, hs_q = 0, vs_q = 0;
always @(posedge clk_video) begin
	din_q <= din;   // DELAY is the whole stream: it takes the raw picture
	de_q  <= de_in;
	hs_q  <= hs_in;
	vs_q  <= vs_in;
end

// DELAY is the ladder's shape: sync, data and blank all one clock late, so
// the overlay's own counters start from the late sync. A register on `de`
// alone is the same thing to this module -- it resets `h_cnt` on the rise of
// `de_in` -- so the control for the late run is a one-pixel-wrong cut behind
// the same delay, in the checker, not a different input skew here.
wire [23:0] din_v = DELAY ? din_q : din_w;
wire        de_v  = DELAY ? de_q : de_in;
wire        hs_v  = DELAY ? hs_q : hs_in;
wire        vs_v  = DELAY ? vs_q : vs_in;

wire [23:0] dout;
wire        de_out, hs_out, vs_out, osd_status;

osd dut (
	.clk_sys(clk_sys),
	.io_osd(io_osd),
	.io_strobe(io_strobe),
	.io_din(io_din),
	.osd_status(osd_status),

	.clk_video(clk_video),
	.din(din_v),
	.de_in(de_v),
	.vs_in(vs_v),
	.hs_in(hs_v),

	.dout(dout),
	.de_out(de_out),
	.vs_out(vs_out),
	.hs_out(hs_out)
);

//------------------------------------------------------------------ menu load
// one 16-bit word per clock while io_strobe rises; command 0x20 sets the write
// pointer to a byte offset, every word after it is the next byte
task menu_write(input [7:0] b);
begin
	io_din = {8'h00, b};
	@(posedge clk_sys);
	io_strobe = 1;
	@(posedge clk_sys);
	io_strobe = 0;
	@(posedge clk_sys);
end
endtask

//------------------------------------------------------------------- the video
task vline(input integer len);
integer c;
begin
	hs_in = 1; #40 hs_in = 0;               // a pulse; it only passes through
	de_in = 1;
	for (c = 0; c < len; c = c + 1) begin
		@(negedge clk_video);            // half a clock of setup for the edge
		din = (FILL || (c >= MARK_AT && c < MARK_AT + MARK_W)) ? MARK : BG;
		@(posedge clk_video);            // that samples it
	end
	din = BG;
	de_in = 0;
	repeat (64) @(posedge clk_video);
end
endtask

// de high (or low) for a long time: the module's frame start is a line that
// takes more than four display widths, so the blank has to be that long
task blank(input integer len);
begin
	repeat (len) @(posedge clk_video);
end
endtask

//----------------------------------------------------------------- the counters
integer li = -1;          // output line index
integer col = 0;          // output column inside the line
integer first = -1, last = -1, lit = 0, de_cnt = 0;
integer rows = 0, rows_ok = 0, errors = 0;
integer left_edge = -1;        // the column every drawn line starts at
reg     deD = 0;
reg     started = 0;           // the run's first de_out rise, so a late
                               // stream can be shown to be late
integer clocks = 0;            // clk_video posedges, counted in the counter
                               // block below: a unit-free time reference

// the video run's counters: mk is the bar, osd everything that is neither the
// bar nor the background, oval the value of the first such pixel
integer mk = 0, bg = 0, osd = 0, vary = 0, mfirst = -1, mlast = -1;
reg [23:0] oval = 24'h000000;

task report_line;
begin
	if (li >= 0) begin
		$display("line %0d de %0d osd %0d first %0d last %0d",
		         li, de_cnt, lit, first, last);
		rows = rows + 1;
		if (lit == 0) begin
			// a line without the OSD is not a failure -- the top of a frame
			// can be outside it -- but it is not evidence either
		end else begin
			rows_ok = rows_ok + 1;
			if (left_edge < 0) left_edge = first;
			if (lit != OSD_W) begin
				errors = errors + 1;
				if (errors < 4)
					$display("FAIL line %0d: %0d pixels, expected %0d",
					         li, lit, OSD_W);
			end else if (first != left_edge || last != left_edge + OSD_W - 1) begin
				errors = errors + 1;
				if (errors < 4)
					$display("FAIL line %0d: %0d..%0d, every other line is %0d..%0d",
					         li, first, last, left_edge, left_edge + OSD_W - 1);
			end
		end
	end
end
endtask

task report_video;
integer want, b0, b1, over;
begin
	if (li >= 0) begin
		$display("video line %0d de %0d mk %0d bg %0d osd %0d mfirst %0d mlast %0d first %0d last %0d oval %h vary %0d",
		         li, de_cnt, mk, bg, osd, mfirst, mlast, first, last, oval, vary);
		rows = rows + 1;
		if (osd == 0) begin
			// a line outside the overlay says nothing about it
		end else begin
			rows_ok = rows_ok + 1;
			// The picture is PIC_LAG columns behind the harness's window, and
			// a bar that runs into the overlay loses the pixels the overlay
			// covers: they are the composite, not MARK. So a full line is the
			// line less that lag, and a bar is MARK_W less the overlap.
			b0 = MARK_AT + PIC_LAG;
			b1 = b0 + MARK_W - 1;
			over = 0;
			if (b1 >= first && b0 <= last)
				over = ((b1 < last ? b1 : last) -
				        (b0 > first ? b0 : first)) + 1;
			want = FILL ? de_cnt - osd - PIC_LAG : MARK_W - over;
			if (osd != OSD_W) begin
				errors = errors + 1;
				if (errors < 4)
					$display("FAIL line %0d: overlay %0d pixels, expected %0d",
					         li, osd, OSD_W);
			end else if (mk != want || vary != over ||
			             bg != de_cnt - osd - mk) begin
				errors = errors + 1;
				if (errors < 4)
					$display("FAIL line %0d: %0d picture pixels (expected %0d), %0d other colours",
					         li, mk, want, vary);
			end
		end
	end
end
endtask

always @(posedge clk_video) begin
	clocks = clocks + 1;
	deD <= de_out;
	if (de_out && !deD) begin
		if (!started) begin
			started = 1;
			$display("start %0d", clocks);
		end
		if (MARK != BG) report_video; else report_line;
		li    = li + 1;
		col   = 0;
		first = -1;
		last  = -1;
		lit   = 0;
		de_cnt = 0;
		mk = 0; bg = 0; osd = 0; vary = 0; mfirst = -1; mlast = -1;
	end
	if (de_out) begin
		if (MARK != BG) begin
			if (dout === MARK) begin
				if (mfirst < 0) mfirst = col;
				mlast = col;
				mk = mk + 1;
			end else if (dout === BG) begin
				bg = bg + 1;
			end else begin
				if (osd == 0) oval = dout;
				else if (dout !== oval) vary = vary + 1;
				if (first < 0) first = col;
				last = col;
				osd = osd + 1;
			end
		end else if (dout != 24'h000000) begin
			if (first < 0) first = col;
			last = col;
			lit  = lit + 1;
		end
		col    = col + 1;
		de_cnt = de_cnt + 1;
	end
end

integer ff, l, b;

// a frame is a blank longer than four display widths, which is what the module
// reads as the start of a frame, followed by active lines
task frame_run(input integer count);
begin
	for (ff = 0; ff < count; ff = ff + 1) begin
		blank(4 * LINE + 256);
		vs_in = 0;
		for (l = 0; l < LINES; l = l + 1) vline(LINE);
		vs_in = 1;
	end
end
endtask

initial begin
	// the number the checker needs to place the picture, printed once so
	// that it lives here and not in two files
	$display("lag %0d", PIC_LAG);

	// a menu of ones: osd_buffer[i] = 8'hFF for every byte the line reads.
	// The write port's own state is X until io_osd has been low once, and a
	// word is a command only on the first strobe after io_osd rises.
	io_osd = 0;
	repeat (8) @(posedge clk_sys);
	io_osd = 1;
	repeat (4) @(posedge clk_sys);
	menu_write(8'h20);                       // write, pointer at byte 0
	for (b = 0; b < 4096; b = b + 1) menu_write(8'hFF);

	// the module has no reset, so `osd_enable` and the pipeline it feeds start
	// as X and only a disable command makes them zero. A core does the same
	// thing the first time it talks to the OSD; without it no frame that
	// follows can light a pixel, whatever the video does.
	io_osd = 0;
	repeat (4) @(posedge clk_sys);
	io_osd = 1;
	repeat (2) @(posedge clk_sys);
	menu_write(8'h40);                       // disable
	io_osd = 0;
	repeat (4) @(posedge clk_sys);

	vline(LINE);                             // pixsz is X until a line ends
	frame_run(SETTLE);                       // settles v_cnt and osd_en

	io_osd = 1;
	repeat (2) @(posedge clk_sys);
	menu_write(8'h41);                       // enable the OSD, not info
	io_osd = 0;
	repeat (4) @(posedge clk_sys);

	frame_run(FRAMES);
	blank(4 * LINE + 256);

	if (MARK != BG) report_video; else report_line;

	$display("left_edge %0d width %0d drawn %0d", left_edge, LINE, rows_ok);
	if (rows_ok == 0) begin
		$display("FAIL no line carried the OSD at all");
		errors = errors + 1;
	end
	if (errors == 0) $display("tb_osd_align(%0d): PASS (%0d lines)", LINE, rows_ok);
	else             $display("tb_osd_align(%0d): FAIL (%0d errors)", LINE, errors);
	$finish;
end

endmodule
