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
//============================================================================
`timescale 1ns / 1ps

module tb_osd_align;

parameter LINE    = 512;      // active clocks per line, so dsp_width
parameter LINES   = 60;       // active lines per frame
parameter FRAMES  = 4;        // the menu registers update every other frame
parameter OSD_W   = 256;
parameter DELAY   = 0;        // one clk_video on every input at once: what
                              // ascal's output stage does to the video


localparam OSD_H = 64;

reg clk_video = 0;
always #3.366 clk_video = ~clk_video;      // 148.5 MHz, pll_hdmi / 3

reg clk_sys = 0;
always #5 clk_sys = ~clk_sys;              // 100 MHz, the menu's write port

reg         io_osd = 0, io_strobe = 0;
reg  [15:0] io_din = 16'h0000;
reg  [23:0] din = 24'h000000;
reg         de_in = 0, hs_in = 0, vs_in = 0;

reg  [23:0] din_q = 24'h000000;
reg         de_q = 0, hs_q = 0, vs_q = 0;
always @(posedge clk_video) begin
	din_q <= din;
	de_q  <= de_in;
	hs_q  <= hs_in;
	vs_q  <= vs_in;
end

// DELAY is the ladder's shape: sync, data and blank all one clock late, so
// the overlay's own counters start from the late sync. A register on `de`
// alone is the same thing to this module -- it resets `h_cnt` on the rise of
// `de_in` -- so the control for the late run is a one-pixel-wrong cut behind
// the same delay, in the checker, not a different input skew here.
wire [23:0] din_v = DELAY ? din_q : din;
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
begin
	hs_in = 1; #40 hs_in = 0;               // a pulse; it only passes through
	de_in = 1;
	repeat (len) @(posedge clk_video);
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

always @(posedge clk_video) begin
	deD <= de_out;
	if (de_out && !deD) begin
		report_line;
		li    = li + 1;
		col   = 0;
		first = -1;
		last  = -1;
		lit   = 0;
		de_cnt = 0;
	end
	if (de_out) begin
		if (dout != 24'h000000) begin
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
	frame_run(3);                            // settles v_cnt and osd_en

	io_osd = 1;
	repeat (2) @(posedge clk_sys);
	menu_write(8'h41);                       // enable the OSD, not info
	io_osd = 0;
	repeat (4) @(posedge clk_sys);

	frame_run(FRAMES);
	blank(4 * LINE + 256);

	report_line;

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
