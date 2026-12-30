//============================================================================
// NDS MiSTer Test — nds_rtc bench
//
// Drives the three-wire port exactly as the ARM7 firmware does: write
// 4000138h to move chip select, clock and data, and read bit 0 back after
// raising the clock. Command bytes are the real ones the DS sends (GBATEK
// forward order): 0x86 status 1, 0x96 alarm 1, 0xA6 date and time,
// 0xB6 clock adjustment, 0xC6 status 2, 0xD6 alarm 2, 0xE6 time and
// 0xF6 free register for reads, with bit 7 clear for writes. Checks the
// reset date, the 1 Hz counters and their BCD rollover, the 12/24-hour
// readback and switch with the PM flag in bit 6 (including 8 PM and 9 PM),
// the write-then-readback path for the free register, alarm 1 depending
// on status 2 bit 2, the date/time write path, and that a read snapshots
// the date. Also checks alarm 1/2 matches and their /INT pulse, status 1
// flag auto-clear on read, software reset, the reserved alarm day bits,
// an invalid command's fixed code, the port latch, odd/even leap years,
// the 2099 year wrap and the per-minute INT1 modes.
//============================================================================
`timescale 1ns/1ps

module tb_rtc;

	reg        clk = 0;
	reg        reset = 1;
	reg        sec_tick = 0;
	reg        wr = 0;
	reg [15:0] wdata = 0;
	reg        rtc_load = 0;
	reg [55:0] rtc_host = 0;
	wire [15:0] rdata;
	wire        irq;

	always #10 clk = !clk;

	nds_rtc dut (
		.clk(clk), .reset(reset), .sec_tick(sec_tick),
		.wr(wr), .wdata(wdata), .rdata(rdata), .irq(irq),
		.rtc_load(rtc_load), .rtc_host(rtc_host)
	);

	integer errors = 0;
	integer irq_pulses = 0;
	always @(posedge clk) begin
		#1;
		if (irq) irq_pulses = irq_pulses + 1;
	end
	task check;
		input [1023:0] name;
		input          ok;
		begin
			if (ok) $display("ok   %0s", name);
			else begin $display("FAIL %0s", name); errors = errors + 1; end
		end
	endtask

	// Real write-side command bytes (read adds 0x80): fixed code 0110 in
	// bits 3:0, command field in bits 6:4.
	localparam [7:0] C_STAT1 = 8'h06, C_ALM1  = 8'h16, C_DATE = 8'h26,
	                 C_CADJ  = 8'h36, C_STAT2 = 8'h46, C_ALM2 = 8'h56,
	                 C_TIME  = 8'h66, C_FREE  = 8'h76;

	// ---- one port write ----
	task port_wr;
		input [15:0] v;
		begin
			@(posedge clk); #1;
			wdata = v; wr = 1;
			@(posedge clk); #1;
			wr = 0;
			$display("   port <= %h (rdata %h)", v, rdata);
		end
	endtask

	// port bit helpers: data = bit0, clock = bit1, select = bit2, dir = bit4
	function [15:0] pv(input data, input sck, input sel, input dir);
		begin
			pv     = 16'd0;
			pv[0]  = data;
			pv[1]  = sck;
			pv[2]  = sel;
			pv[4]  = dir;
		end
	endfunction

	// drive one bit into the device (LSB-first transfers)
	task tx_bit;
		input b;
		begin
			port_wr(pv(b, 1'b0, 1'b1, 1'b1));   // data, clock low
			port_wr(pv(b, 1'b1, 1'b1, 1'b1));   // clock high: device latches
			port_wr(pv(b, 1'b0, 1'b1, 1'b1));   // clock low again
		end
	endtask

	// read one bit: raise the clock, sample bit 0
	task rx_bit;
		output b;
		begin
			port_wr(pv(1'b0, 1'b1, 1'b1, 1'b0));
			b = rdata[0];
			port_wr(pv(1'b0, 1'b0, 1'b1, 1'b0));
		end
	endtask

	task tx_byte;
		input [7:0] b;
		integer i;
		begin
			for (i = 0; i < 8; i = i + 1) tx_bit(b[i]);
		end
	endtask

	task rx_byte;
		output [7:0] b;
		integer i;
		reg bit_v;
		begin
			b = 8'h00;
			for (i = 0; i < 8; i = i + 1) begin
				rx_bit(bit_v);
				b[i] = bit_v;
			end
		end
	endtask

	task cs_up;
		begin
			port_wr(pv(1'b0, 1'b0, 1'b1, 1'b1));
		end
	endtask

	task cs_down;
		begin
			port_wr(pv(1'b0, 1'b0, 1'b0, 1'b1));
			port_wr(pv(1'b0, 1'b0, 1'b0, 1'b1));
		end
	endtask

	// send one literal command byte
	task cmd_send;
		input [7:0] b;
		begin
			cs_down;
			cs_up;
			tx_byte(b);
		end
	endtask

	// start a command from its write-side byte plus the read flag
	task cmd_start;
		input [7:0] c;
		input       rd;
		begin
			cmd_send(c | (rd ? 8'h80 : 8'h00));
		end
	endtask

	reg [7:0] b0, b1, b2, b3, b4, b5, b6;

	// read a command's parameter bytes
	task read_params;
		input [7:0] c;
		begin
			cmd_start(c, 1'b1);
			rx_byte(b0);
			rx_byte(b1);
			rx_byte(b2);
			rx_byte(b3);
			rx_byte(b4);
			rx_byte(b5);
			rx_byte(b6);
			cs_down;
			$display("   cmd %h -> %h %h %h %h %h %h %h", c, b0, b1, b2, b3, b4, b5, b6);
		end
	endtask

	// read by sending an exact read command byte, as the DS does
	task read_raw;
		input [7:0] b;
		begin
			cmd_send(b);
			rx_byte(b0);
			rx_byte(b1);
			rx_byte(b2);
			rx_byte(b3);
			rx_byte(b4);
			rx_byte(b5);
			rx_byte(b6);
			cs_down;
			$display("   raw %h -> %h %h %h %h %h %h %h", b, b0, b1, b2, b3, b4, b5, b6);
		end
	endtask

	task write_params;
		input [7:0] c;
		input [7:0] v0, v1, v2, v3, v4, v5, v6;
		input integer n;
		begin
			cmd_start(c, 1'b0);
			if (n > 0) tx_byte(v0);
			if (n > 1) tx_byte(v1);
			if (n > 2) tx_byte(v2);
			if (n > 3) tx_byte(v3);
			if (n > 4) tx_byte(v4);
			if (n > 5) tx_byte(v5);
			if (n > 6) tx_byte(v6);
			cs_down;
		end
	endtask

	task tick;
		input integer n;
		integer i;
		begin
			for (i = 0; i < n; i = i + 1) begin
				@(posedge clk); #1; sec_tick = 1;
				@(posedge clk); #1; sec_tick = 0;
			end
			repeat (2) @(posedge clk); #1;
		end
	endtask

	initial begin
		repeat (4) @(posedge clk);
		reset = 0;
		repeat (2) @(posedge clk);

		// ---- 1. reset state and the real command bytes ----
		read_raw(8'h86);
		check("0x86 reads status 1", b0 === 8'h02);
		read_raw(8'hC6);
		check("0xC6 reads status 2", b0 === 8'h00);
		read_raw(8'hA6);
		check("0xA6 reads date and time",
		      b0 === 8'h26 && b1 === 8'h10 && b2 === 8'h26 &&
		      b4 === 8'h52 && b5 === 8'h00 && b6 === 8'h00);
		read_raw(8'hE6);
		check("0xE6 reads the time", b0 === 8'h52 && b1 === 8'h00 && b2 === 8'h00);
		read_raw(8'hB6);
		check("0xB6 reads clock adjustment", b0 === 8'h00);
		read_raw(8'h96);
		check("0x96 reads the shared frequency byte when status 2 bit 2 is clear",
		      b0 === 8'h80);
		read_raw(8'hD6);
		check("0xD6 reads alarm 2", b0 === 8'h80 && b1 === 8'h80 && b2 === 8'h80);
		read_raw(8'hF6);
		check("0xF6 reads the free register", b0 === 8'h00);

		// port bits 3..7 read back as written (direction bits, unused line)
		port_wr(16'h00F4);
		check("port latches bits 3..7 read back", rdata[7:3] === 5'b11110);
		port_wr(16'h0000);

		read_params(C_STAT1);
		check("status 1 reports 24-hour mode", b0[1] === 1'b1);
		check("status 1 has no power-off flag", b0[7] === 1'b0);
		check("and no interrupt flags", b0[5:4] === 2'b00);

		read_params(C_DATE);
		check("reset date is 2026-10-26", b0 === 8'h26 && b1 === 8'h10 && b2 === 8'h26);
		check("reset time is 12:00:00 with the 24-hour PM bit",
		      b4 === 8'h52 && b5 === 8'h00 && b6 === 8'h00);
		check("day of week is in range", b3[2:0] <= 3'd6);

		// 12 o'clock is 00h with PM in 12-hour mode
		write_params(C_STAT1, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("12-hour mode reads 12:00 as 00h PM", b0 === 8'h40 && b1 === 8'h00);
		write_params(C_STAT1, 8'h02, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("switching back reads 12h with the PM bit", b0 === 8'h52 && b1 === 8'h00);

		// ---- 2. the counters ----
		tick(61);
		read_params(C_TIME);
		check("61 seconds advances to 12:01:01", b0 === 8'h52 && b1 === 8'h01 && b2 === 8'h01);

		tick(59 * 60);
		read_params(C_TIME);
		check("59 more minutes advances the hour", b0 === 8'h53 && b1 === 8'h00 && b2 === 8'h01);

		// ---- 3. write then read back: free register and a full date ----
		write_params(C_FREE, 8'h5A, 0, 0, 0, 0, 0, 0, 1);
		read_raw(8'hF6);
		check("free register round-trips through 0x76/0xF6", b0 === 8'h5A);

		// command fixed code must be 0110: 0x70 would write the free register
		cmd_start(8'h70, 1'b0);
		tx_byte(8'h99);
		cs_down;
		read_raw(8'hF6);
		check("a command with a bad fixed code is ignored", b0 === 8'h5A);

		// 2026-10-31 23:59:59, then one tick must roll into November
		write_params(C_DATE, 8'h26, 8'h10, 8'h31, 8'h05, 8'h23, 8'h59, 8'h59, 7);
		read_params(C_DATE);
		check("a written date reads back", b0 === 8'h26 && b1 === 8'h10 && b2 === 8'h31);
		check("a written time reads back", b4 === 8'h63 && b5 === 8'h59 && b6 === 8'h59);

		tick(1);
		read_params(C_DATE);
		check("midnight rolls the day and month", b2 === 8'h01 && b1 === 8'h11 && b3 === 3'd6);
		check("midnight rolls the time to 00:00:00", b4 === 8'h00 && b5 === 8'h00 && b6 === 8'h00);

		// February in a leap year: 2028-02-28 23:59:59 -> 29th, then 01 March
		write_params(C_DATE, 8'h28, 8'h02, 8'h28, 8'h01, 8'h23, 8'h59, 8'h59, 7);
		tick(1);
		read_params(C_DATE);
		check("2028 is a leap year: February has 29 days", b2 === 8'h29 && b1 === 8'h02);
		tick(24 * 60 * 60);
		read_params(C_DATE);
		check("the 29th rolls into March", b2 === 8'h01 && b1 === 8'h03);

		// 2030 has odd tens: not a leap year; 2032 is a leap year
		write_params(C_DATE, 8'h30, 8'h02, 8'h28, 8'h01, 8'h23, 8'h59, 8'h59, 7);
		tick(1);
		read_params(C_DATE);
		check("2030 is not a leap year", b2 === 8'h01 && b1 === 8'h03);
		write_params(C_DATE, 8'h32, 8'h02, 8'h28, 8'h01, 8'h23, 8'h59, 8'h59, 7);
		tick(1);
		read_params(C_DATE);
		check("2032 is a leap year", b2 === 8'h29 && b1 === 8'h02);

		// the century register ends at 2099 and restarts at 2000
		write_params(C_DATE, 8'h99, 8'h12, 8'h31, 8'h06, 8'h23, 8'h59, 8'h59, 7);
		tick(1);
		read_params(C_DATE);
		check("2099 rolls into 2000",
		      b0 === 8'h00 && b1 === 8'h01 && b2 === 8'h01 && b3 === 3'd0);

		// ---- 4. 12-hour mode ----
		write_params(C_TIME, 8'h14, 8'h30, 8'h00, 0, 0, 0, 0, 3);   // 14:30, 24h
		read_params(C_TIME);
		check("14:30 reads as 14h with the PM bit", b0 === 8'h54 && b1 === 8'h30);
		write_params(C_STAT1, 8'h00, 0, 0, 0, 0, 0, 0, 1);          // 12-hour
		read_params(C_STAT1);
		check("status 1 follows the hour-mode write", b0[1] === 1'b0);

		read_params(C_TIME);
		check("12-hour mode reports 02h with PM", b0 === 8'h42 && b1 === 8'h30);
		write_params(C_TIME, 8'h42, 8'h30, 8'h00, 0, 0, 0, 0, 3);   // 02h PM
		write_params(C_STAT1, 8'h02, 0, 0, 0, 0, 0, 0, 1);           // back to 24-hour
		read_params(C_TIME);
		check("02h PM writes back as 14h with PM", b0 === 8'h54 && b1 === 8'h30);

		// 8 PM was the BCD corner: 20h <-> 08h PM
		write_params(C_TIME, 8'h20, 8'h30, 8'h00, 0, 0, 0, 0, 3);
		read_params(C_TIME);
		check("20:30 reads as 20h with the PM bit", b0 === 8'h60 && b1 === 8'h30);
		write_params(C_STAT1, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("12-hour mode reports 08h with PM", b0 === 8'h48 && b1 === 8'h30);
		write_params(C_TIME, 8'h48, 8'h30, 8'h00, 0, 0, 0, 0, 3);
		write_params(C_STAT1, 8'h02, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("08h PM writes back as 20h with PM", b0 === 8'h60 && b1 === 8'h30);

		// 9 PM too
		write_params(C_TIME, 8'h21, 8'h05, 8'h00, 0, 0, 0, 0, 3);
		write_params(C_STAT1, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("12-hour mode reports 09h with PM", b0 === 8'h49 && b1 === 8'h05);
		write_params(C_TIME, 8'h49, 8'h05, 8'h00, 0, 0, 0, 0, 3);
		write_params(C_STAT1, 8'h02, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_TIME);
		check("09h PM writes back as 21h with PM", b0 === 8'h61 && b1 === 8'h05);

		// ---- 5. alarm 1 follows status 2 bit 2 ----
		write_params(C_ALM2, 8'h12, 8'h10, 8'h20, 0, 0, 0, 0, 3);
		read_params(C_ALM2);
		check("alarm 2 writes and reads three bytes, reserved day bits zero",
		      b0 === 8'h02 && b1 === 8'h10 && b2 === 8'h20);

		write_params(C_ALM1, 8'hA5, 0, 0, 0, 0, 0, 0, 1);
		read_raw(8'h96);
		check("command 1 reads one shared byte while status 2 bit 2 is clear",
		      b0 === 8'hA5);

		write_params(C_STAT2, 8'h04, 0, 0, 0, 0, 0, 0, 1);
		read_raw(8'hC6);
		check("status 2 reads back through 0xC6", b0 === 8'h04);
		write_params(C_ALM1, 8'h01, 8'h22, 8'h59, 0, 0, 0, 0, 3);
		read_raw(8'h96);
		check("command 1 reads alarm 1's three bytes when status 2 bit 2 is set",
		      b0 === 8'h01 && b1 === 8'h22 && b2 === 8'h59);

		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		write_params(C_ALM1, 8'h5A, 0, 0, 0, 0, 0, 0, 1);
		read_raw(8'h96);
		check("the shared byte is the alarm 1 minute register", b0 === 8'h5A);

		// ---- 6. a read snapshots the date ----
		write_params(C_TIME, 8'h00, 8'h00, 8'h00, 0, 0, 0, 0, 3);
		cmd_start(C_DATE, 1'b1);
		rx_byte(b0);   // year
		rx_byte(b1);   // month
		rx_byte(b2);   // day
		rx_byte(b3);   // dow
		rx_byte(b4);   // hour
		tick(2);       // seconds roll over in the middle of the read
		rx_byte(b5);   // minute
		rx_byte(b6);   // second
		cs_down;
		check("a read keeps the snapshot across a rollover",
		      b5 === 8'h00 && b6 === 8'h00);

		// ---- 7. the host calendar ----
		// {weekday, year, month, day, hour, minute, second}, the layout the
		// HPS sends in: 2024-02-29 23:58:07, a Thursday. One pulse is all it
		// gets — the counters run from there, which is the whole contract.
		rtc_host = {8'h04, 8'h24, 8'h02, 8'h29, 8'h23, 8'h58, 8'h07};
		@(posedge clk); #1; rtc_load = 1;
		@(posedge clk); #1; rtc_load = 0;
		read_params(C_DATE);
		check("the host calendar loads whole",
		      b0 === 8'h24 && b1 === 8'h02 && b2 === 8'h29 && b3 === 3'd4 &&
		      b4 === 8'h63 && b5 === 8'h58 && b6 === 8'h07);

		tick(113);   // 23:58:07 -> midnight
		read_params(C_DATE);
		check("the loaded leap day rolls into March",
		      b0 === 8'h24 && b1 === 8'h03 && b2 === 8'h01 && b3 === 3'd5);
		check("and the loaded time is counted up to midnight",
		      b4 === 8'h00 && b5 === 8'h00 && b6 === 8'h00);

		// the same host hour in 12-hour mode: 23:00 -> 11h PM
		write_params(C_STAT1, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		rtc_host = {8'h05, 8'h24, 8'h03, 8'h01, 8'h23, 8'h00, 8'h00};
		@(posedge clk); #1; rtc_load = 1;
		@(posedge clk); #1; rtc_load = 0;
		read_params(C_DATE);
		check("the host 23:00 loads as 11h PM in 12-hour mode",
		      b4 === 8'h51 && b5 === 8'h00 && b6 === 8'h00);
		write_params(C_STAT1, 8'h02, 0, 0, 0, 0, 0, 0, 1);

		// ---- 8. alarms, /INT and the auto-cleared status flags ----
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		write_params(C_TIME, 8'h14, 8'h30, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_ALM2, 8'h00, 8'hD4, 8'hB1, 0, 0, 0, 0, 3);
		write_params(C_STAT2, 8'h40, 0, 0, 0, 0, 0, 0, 1);
		irq_pulses = 0;
		tick(1);   // 14:30:59 -> 14:31:00
		check("alarm 2 pulls the shared /INT low at a match",
		      dut.int2_line === 1'b1 && irq_pulses == 1);
		read_params(C_STAT1);
		check("alarm 2 sets status 1 bit 5 and leaves bit 4 clear",
		      b0[5] === 1'b1 && b0[4] === 1'b0);
		read_params(C_STAT1);
		check("reading status 1 auto-clears bit 5", b0[5] === 1'b0);
		check("clearing the flag keeps /INT low for the matching minute",
		      dut.int2_line === 1'b1);
		tick(1);
		check("the line stays low through the matching minute",
		      dut.int2_line === 1'b1);
		tick(59);  // 14:31:01 -> 14:32:00
		check("the line releases when the minute no longer matches",
		      dut.int2_line === 1'b0);
		read_params(C_STAT1);
		check("releasing the line sets no new flag", b0[5] === 1'b0);

		// Alarm 1: day, hour and minute compares all enabled.
		write_params(C_STAT2, 8'h04, 0, 0, 0, 0, 0, 0, 1);
		write_params(C_DATE, 8'h24, 8'h03, 8'h01, 8'h03,
		             8'h09, 8'h15, 8'h59, 7);
		write_params(C_ALM1, 8'h83, 8'h89, 8'h96, 0, 0, 0, 0, 3);
		irq_pulses = 0;
		tick(1);   // 09:15:59 -> 09:16:00
		check("alarm 1 pulls /INT low when day, hour and minute match",
		      dut.int1_line === 1'b1 && irq_pulses == 1);
		read_params(C_STAT1);
		check("alarm 1 sets status 1 bit 4 and leaves bit 5 clear",
		      b0[4] === 1'b1 && b0[5] === 1'b0);
		read_params(C_STAT1);
		check("reading status 1 auto-clears bit 4", b0[4] === 1'b0);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		check("changing the INT1 mode releases the alarm 1 line",
		      dut.int1_line === 1'b0);

		// A mismatching day compare must not fire.
		write_params(C_STAT2, 8'h04, 0, 0, 0, 0, 0, 0, 1);
		write_params(C_TIME, 8'h09, 8'h16, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_ALM1, 8'h82, 8'h89, 8'h97, 0, 0, 0, 0, 3);
		irq_pulses = 0;
		tick(1);   // 09:17:00, dow 3 != alarm dow 2
		check("a mismatching alarm day does not fire",
		      dut.int1_line === 1'b0 && irq_pulses == 0);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);

		// With every compare bit clear the alarm matches every minute.
		write_params(C_ALM2, 8'h00, 8'h00, 8'h00, 0, 0, 0, 0, 3);
		write_params(C_TIME, 8'h10, 8'h00, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_STAT2, 8'h40, 0, 0, 0, 0, 0, 0, 1);
		irq_pulses = 0;
		tick(1);   // 10:00:59 -> 10:01:00
		check("a wildcard alarm 2 matches every minute",
		      dut.int2_line === 1'b1 && irq_pulses == 1);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		check("clearing INT2 enable releases its line", dut.int2_line === 1'b0);

		// INT1 per-minute edge: low from the minute carry until mode change.
		write_params(C_TIME, 8'h10, 8'h02, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_STAT2, 8'h02, 0, 0, 0, 0, 0, 0, 1);
		irq_pulses = 0;
		tick(1);   // 10:02:59 -> 10:03:00
		check("INT1 per-minute edge pulls /INT low at the minute",
		      dut.int1_line === 1'b1 && irq_pulses == 1);
		read_params(C_STAT1);
		check("per-minute edge sets status 1 bit 4", b0[4] === 1'b1);
		tick(1);
		check("per-minute edge stays low between minutes", dut.int1_line === 1'b1);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);
		check("changing the mode releases the per-minute edge", dut.int1_line === 1'b0);

		// INT1 per-minute steady 1: low for 30 seconds.
		write_params(C_TIME, 8'h10, 8'h03, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_STAT2, 8'h03, 0, 0, 0, 0, 0, 0, 1);
		tick(1);   // 10:03:59 -> 10:04:00
		check("INT1 steady 1 pulls /INT low at the minute", dut.int1_line === 1'b1);
		tick(29);  // through second 29
		check("steady 1 holds through 29 seconds", dut.int1_line === 1'b1);
		tick(1);   // second 30 releases it
		check("steady 1 releases at 30 seconds", dut.int1_line === 1'b0);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);

		// INT1 per-minute steady 2: the short pulse is stretched to 1 s.
		write_params(C_TIME, 8'h10, 8'h04, 8'h59, 0, 0, 0, 0, 3);
		write_params(C_STAT2, 8'h07, 0, 0, 0, 0, 0, 0, 1);
		tick(1);   // 10:04:59 -> 10:05:00
		check("INT1 steady 2 pulls /INT low at the minute", dut.int1_line === 1'b1);
		tick(1);
		check("steady 2 releases after one second", dut.int1_line === 1'b0);
		write_params(C_STAT2, 8'h00, 0, 0, 0, 0, 0, 0, 1);

		// Status 1 bit 0 resets the chip to 12-hour 2000-01-01 00:00:00.
		write_params(C_STAT1, 8'h01, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_STAT1);
		check("software reset clears status 1 to 12-hour mode", b0 === 8'h00);
		read_params(C_DATE);
		check("software reset puts the clock at 2000-01-01 00:00:00",
		      b0 === 8'h00 && b1 === 8'h01 && b2 === 8'h01 &&
		      b3 === 8'h00 && b4 === 8'h00 && b5 === 8'h00 && b6 === 8'h00);
		read_params(C_ALM2);
		check("software reset clears the alarm registers",
		      b0 === 8'h00 && b1 === 8'h00 && b2 === 8'h00);

		// a reset write still takes the mode bit from the same byte
		write_params(C_STAT1, 8'h03, 0, 0, 0, 0, 0, 0, 1);
		read_params(C_STAT1);
		check("reset with status 1 bit 1 set leaves 24-hour mode", b0 === 8'h02);

		check("nothing drives /INT", irq === 1'b0);

		if (errors == 0) $display("TB RTC PASS");
		else             $display("TB RTC FAIL (%0d errors)", errors);
		$finish;
	end

endmodule
