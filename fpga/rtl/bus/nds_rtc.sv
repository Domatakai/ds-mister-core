//============================================================================
// NDS MiSTer Test — real-time clock (Seiko S-35180, DS 4000138h)
//
// The DS does not expose the RTC as a register file: 4000138h is a three-wire
// GPIO port the ARM7 bit-bangs (GBATEK, *DS Real-Time Clock*):
//
//   bit 0  data I/O      bit 4  data direction (0 = read, 1 = write)
//   bit 1  clock out     bit 5  clock direction (write)
//   bit 2  select out    bit 6  select direction (write)
//
// Chip select high starts a command byte, transferred LSB first, eight clocks
// per byte. Command bits: 0 = 0, 1 = 1, 2 = 1, 3 = 0 (DSi extended command
// when set), 4-6 = command number, 7 = parameter direction (0 write,
// 1 read). Parameters follow, one byte at a time, over the same bus.
// Command numbers are GBATEK's forward (LSB-first) values, which are the
// bytes real DS software sends: 0x86 status 1, 0x96 alarm 1, 0xA6 date and
// time, 0xB6 clock adjustment, 0xC6 status 2, 0xD6 alarm 2, 0xE6 time and
// 0xF6 free register for reads (with 0x80 clear for writes).
//
//   0  status register 1     4  status register 2
//   1  INT1 / alarm 1        5  alarm 2 (dow, hour, minute)
//      (alarm 1 is three bytes while status 2 bit 2 is set; with that bit
//       clear, command 1 is the one-byte frequency duty register, which
//       shares the alarm 1 minute byte)
//   2  date and time, 7 bytes (year, month, day, dow, hour, minute, second)
//   3  clock adjustment      6  time, 3 bytes (hour, minute, second)
//   7  free register
//
// The hour register is held as the part holds it: BCD hour in bits 0-5 and
// bit 6 = PM (GBATEK: in 24-hour mode bit 6 is read-only and set for hours
// 12..23; in 12-hour mode it is read/write and 12 o'clock is 00h). Changing
// the 12/24-hour bit converts the hour between the two formats, as melonDS
// does, and the seconds tick counts and wraps in whichever mode is selected.
//
// A read therefore shifts out a *snapshot*, taken when the command byte
// completes — the real part latches the registers at that point, so a seconds
// rollover in the middle of the seven-byte date read cannot tear it. Writes
// shift a byte in and are committed as a set when chip select drops.
//
// Time itself is BCD counters driven by a one-second enable. The DS's part is
// battery-backed and free-running; here they start at a fixed date from reset
// and any date/time the game writes becomes the setting, so the "set the
// clock" path round-trips exactly.
//
// Alarm 1 and alarm 2 compare their day, hour and minute bytes as GBATEK
// describes: each byte's bit 7 enables that field, a disabled field is a
// wildcard, and a match at a minute change sets the matching flag and pulls
// /INT low for the minute that matches. Their flags in status register 1 are
// auto-cleared when that register is read. INT1's per-minute edge and steady
// modes are modelled at one-second resolution (steady 2 is stretched to its
// first second); the selected-frequency and 32 kHz modes, clock adjustment's
// oscillator effect, and the DSi extended register set are not modelled.
//============================================================================
module nds_rtc (
	input             clk,
	input             reset,

	input             sec_tick,   // one-cycle enable, once per second

	// the host calendar, in this part's own BCD fields, loaded whole when
	// the OSD "RTC source" row selects the HPS's clock
	input             rtc_load,
	input      [55:0] rtc_host,   // {weekday, year, month, day, hour, min, sec}

	// 4000138h, ARM7 only
	input             wr,
	input      [15:0] wdata,
	output reg [15:0] rdata,

	output            irq         // /INT to the ARM7 SIO input
);

	//------------------------------------------------------------------
	// port register
	//------------------------------------------------------------------
	reg data_wr  = 1'b0;      // value the ARM7 drives on the data line
	reg data_dir = 1'b0;      // 0 = read, 1 = write
	reg sck      = 1'b0;      // bit 1
	reg cs       = 1'b0;      // bit 2
	reg [4:0] port_hi = 5'd0; // bits 3..7 as written: unused line, direction
	                          // bits and the data direction, read back on 4000138h

	//------------------------------------------------------------------
	// time counters, BCD like the part
	//------------------------------------------------------------------
	reg [7:0] sec = 8'h00;
	reg [7:0] min = 8'h00;
	reg [7:0] hr  = 8'h52;    // 12:00 in 24-hour mode: 0x12 plus the PM bit
	reg [7:0] day = 8'h26;
	reg [7:0] mon = 8'h10;
	reg [7:0] yr  = 8'h26;
	reg [2:0] dow = 3'd1;

	// configurable registers
	reg       mode24 = 1'b1;      // status 1 bit 1
	reg [1:0] gp     = 2'b00;     // status 1 bits 2-3
	reg       intr1  = 1'b0;      // status 1 bit 4
	reg       intr2  = 1'b0;      // status 1 bit 5
	reg       p_low  = 1'b0;      // status 1 bit 6
	reg       p_off  = 1'b0;      // status 1 bit 7
	reg [7:0] stat2  = 8'h00;
	reg [7:0] alarm1_dow = 8'h80, alarm1_hr = 8'h80, alarm1_min = 8'h80;
	reg [7:0] alarm2_dow = 8'h80, alarm2_hr = 8'h80, alarm2_min = 8'h80;
	reg [7:0] clk_adj = 8'h00;
	reg [7:0] free_r  = 8'h00;

	// /INT is one shared line, active while either alarm comparison matches.
	reg       int1_line = 1'b0;
	reg       int2_line = 1'b0;
	reg       line_d    = 1'b0;
	wire      line_now  = int1_line | int2_line;

	//------------------------------------------------------------------
	// BCD helpers
	//------------------------------------------------------------------
	function [7:0] bcd_inc(input [7:0] v);
		begin
			if (v[3:0] == 4'd9)
				bcd_inc = {(v[7:4] == 4'd9) ? 4'd0 : (v[7:4] + 4'd1), 4'd0};
			else
				bcd_inc = v + 8'd1;
		end
	endfunction

	// 2000..2099: a year is leap when its last two BCD digits are divisible
	// by four. The tens digit contributes 10*t mod 4 = 2*(t mod 2), so the
	// low two bits of the units digit must equal 00 for an even tens digit or
	// 10 for an odd one. Checking only the BCD low nibble misses 2012/2032 and
	// calls 2030 a leap year.
	wire       leap = (yr[1:0] == {yr[4], 1'b0});
	wire [7:0] dim  =
		(mon == 8'h02) ? (leap ? 8'h29 : 8'h28) :
		(mon == 8'h04 || mon == 8'h06 || mon == 8'h09 || mon == 8'h11) ? 8'h30
		                                                              : 8'h31;

	// hour-register conversions between the two formats (bit 6 = PM)
	function [7:0] h24_byte(input [7:0] h);
		begin
			h24_byte = h | ((h >= 8'h12) ? 8'h40 : 8'h00);
		end
	endfunction

	function [7:0] h12_to_h24(input [7:0] h, input pm);
		reg [7:0] t;
		begin
			t = h;
			if (pm) begin
				t = h + 8'h12;
				if (t[3:0] >= 4'hA) t = t + 8'h06;
			end
			h12_to_h24 = t;
		end
	endfunction

	function [7:0] h12_byte(input [7:0] h);
		reg [7:0] t;
		begin
			if (h >= 8'h12) begin
				t = h - 8'h12;
				if (t[3:0] >= 4'hA) t = t - 8'h06;
				h12_byte = t | 8'h40;
			end else
				h12_byte = h;
		end
	endfunction

	//------------------------------------------------------------------
	// One clocked block for the whole part
	//------------------------------------------------------------------
	// The counters below and the port/transfer state share a single
	// `always @(posedge clk)` (further down, after the helpers it uses). They
	// are not separable: `sec` and the rest are written both by the one-second
	// tick and by a command parameter commit (`apply_byte`), and the port bits
	// (data_wr/sck/cs/data_dir) by both the ARM7's register writes and this
	// module's reset. Driving the same regs from two clocked blocks is a
	// simulation-only fiction — Icarus silently keeps whichever assignment ran
	// last in its event ordering, Quartus refuses the design outright
	// (Error 10028/10029 on 19 nets). With one block the tick is placed last,
	// so a tick and a parameter commit in the same cycle always resolve the
	// same way rather than racing.

	//------------------------------------------------------------------
	// command / parameter transfer
	//------------------------------------------------------------------
	reg [2:0]  bit_i   = 3'd0;      // bit within the current byte
	reg [2:0]  byte_i  = 3'd0;      // parameter byte being transferred
	reg [7:0]  sh      = 8'd0;      // shift-in register, first bit lands in bit 0
	reg        is_read = 1'b0;
	reg        ignore_xfer = 1'b0;  // bad command: ignore bits until CS low
	reg [2:0]  cmd     = 3'd0;
	reg [63:0] snap    = 64'd0;     // parameter snapshot, byte 0 in bits 7:0
	reg [5:0]  pos     = 6'd0;      // bit within the snapshot
	reg        data_in = 1'b0;      // what the ARM7 reads on bit 0
	reg        active  = 1'b0;      // a command byte has been received
	reg [7:0]  wbuf [0:6];

	// status register 1 as the port reports it
	wire [7:0] stat1 = {p_off, p_low, intr2, intr1, gp, mode24, 1'b0};

	// (`pack_val`, the parameter byte the port shifts out, is the combinational
	// mux after `cmd_now` below: it is not a function because the front end
	// does not credit a function's read of these signals and reports each of
	// them as 10036. The netlist is the same either way -- 262 registers with
	// the mux and with a forced port read of `stat1` -- so the mux only makes
	// the warning list honest.

	// commit one parameter byte of a write command
	task apply_byte;
		input [2:0] c;
		input [2:0] i;
		input [7:0] d;
		begin
			case (c)
			3'd0: begin                    // status register 1
				if (i == 3'd0) begin
					if (d[0]) begin        // bit 0: chip reset (GBATEK)
						sec <= 8'h00; min <= 8'h00; hr <= 8'h00;
						day <= 8'h01; mon <= 8'h01; yr <= 8'h00; dow <= 3'd0;
						stat2 <= 8'h00;
						alarm1_dow <= 8'h00; alarm1_hr <= 8'h00; alarm1_min <= 8'h00;
						alarm2_dow <= 8'h00; alarm2_hr <= 8'h00; alarm2_min <= 8'h00;
						clk_adj <= 8'h00; free_r <= 8'h00;
						intr1 <= 1'b0; intr2 <= 1'b0; p_low <= 1'b0; p_off <= 1'b0;
						int1_line <= 1'b0; int2_line <= 1'b0;
					end else if (d[1] != mode24) begin
						if (d[1])
							hr <= h24_byte(h12_to_h24(hr[5:0], hr[6]));
						else
							hr <= h12_byte(hr[5:0]);
					end
					mode24 <= d[1];
					gp     <= d[3:2];
				end
			end
			3'd1: begin                    // INT1: alarm 1 or frequency duty
				if (stat2[2]) begin
					case (i)
					3'd0: alarm1_dow <= d & 8'h87;
					3'd1: alarm1_hr  <= d;
					default: alarm1_min <= d;
					endcase
				end else if (i == 3'd0)
					alarm1_min <= d;       // shared with the minute byte
			end
			3'd2: begin                    // date and time, 7 bytes
				case (i)
				3'd0: yr  <= d;
				3'd1: mon <= d[4:0];
				3'd2: day <= d[5:0];
				3'd3: dow <= d[2:0];
				3'd4: hr  <= mode24 ? h24_byte(d[5:0]) : (d & 8'h7F);
				3'd5: min <= d[6:0];
				default: sec <= d[6:0];
				endcase
			end
			3'd3: if (i == 3'd0) clk_adj <= d;   // clock adjustment
			3'd4: if (i == 3'd0) begin            // status register 2
				if (d[3:0] != stat2[3:0]) int1_line <= 1'b0;
				if (!d[6]) int2_line <= 1'b0;
				stat2 <= d;
			end
			3'd5: begin                          // alarm 2
				case (i)
				3'd0: alarm2_dow <= d & 8'h87;
				3'd1: alarm2_hr  <= d;
				default: alarm2_min <= d;
				endcase
			end
			3'd6: begin                          // time, 3 bytes
				case (i)
				3'd0: hr  <= mode24 ? h24_byte(d[5:0]) : (d & 8'h7F);
				3'd1: min <= d[6:0];
				default: sec <= d[6:0];
				endcase
			end
			default: if (i == 3'd0) free_r <= d; // command 7: free register
			endcase
		end
	endtask

	// the byte formed by this clock edge, LSB first
	wire [7:0]  in_byte  = {data_wr, sh[7:1]};
	wire [2:0]  cmd_now  = in_byte[6:4];
	reg  [63:0] pack_val;
	always @(*) begin
		case (cmd_now)
		3'd0: pack_val = {56'd0, stat1};
		3'd1: pack_val = stat2[2]
		                 ? {40'd0, alarm1_min, alarm1_hr, alarm1_dow}
		                 : {56'd0, alarm1_min};
		3'd2: pack_val = {8'd0, sec, min, hr, {5'd0, dow}, day, mon, yr};
		3'd3: pack_val = {56'd0, clk_adj};
		3'd4: pack_val = {56'd0, stat2};
		3'd5: pack_val = {40'd0, alarm2_min, alarm2_hr, alarm2_dow};
		3'd6: pack_val = {40'd0, sec, min, hr};
		default: pack_val = {56'd0, free_r};
		endcase
	end

	wire [63:0] pack_now = pack_val;

	// The ARM7 moves the port by writing 4000138h: the bit it sends is the data
	// bit it wrote last, and the edge is the clock bit it writes now. Detecting
	// the edge on the write itself (rather than a cycle later on a registered
	// copy of the clock) keeps the transfer in step with the bus.
	wire rise = wr && !sck && wdata[1] && (cs || wdata[2]);
	wire fall = wr &&  sck && !wdata[1] && cs;

	// next hour and midnight wrap in the selected mode
	wire [7:0] h_inc   = bcd_inc({2'b00, hr[5:0]});
	wire       hr_wrap = mode24 ? (hr[5:0] == 6'h23)
	                            : ((h_inc >= 8'h12) && hr[6]);

	// next time values at a minute carry, shared with the alarm compares
	wire [7:0] min_next = (min == 8'h59) ? 8'h00 : bcd_inc(min);
	wire       midnight = (min == 8'h59) && hr_wrap;
	wire [7:0] hr_next  = mode24
		? (hr_wrap ? 8'h00 : h24_byte(h_inc))
		: ((h_inc >= 8'h12) ? (hr[6] ? 8'h00 : 8'h40)
		                    : {hr[6], h_inc[5:0]});
	wire [2:0] dow_next = midnight
		? ((dow == 3'd6) ? 3'd0 : (dow + 3'd1))
		: dow;
	wire [7:0] hr_cmp   = (min == 8'h59) ? hr_next : hr;
	wire [2:0] dow_cmp  = (min == 8'h59) ? dow_next : dow;
	wire alarm1_match =
		(!alarm1_dow[7] || (alarm1_dow[2:0] == dow_cmp)) &&
		(!alarm1_hr[7]  || (alarm1_hr[6:0]  == hr_cmp)) &&
		(!alarm1_min[7] || (alarm1_min[6:0] == min_next));
	wire alarm2_match =
		(!alarm2_dow[7] || (alarm2_dow[2:0] == dow_cmp)) &&
		(!alarm2_hr[7]  || (alarm2_hr[6:0]  == hr_cmp)) &&
		(!alarm2_min[7] || (alarm2_min[6:0] == min_next));

	integer k;

	always @(posedge clk) begin
		if (reset) begin
			// transfer state
			bit_i <= 3'd0; byte_i <= 3'd0; sh <= 8'd0;
			data_in <= 1'b0; snap <= 64'd0;
			is_read <= 1'b0; cmd <= 3'd0; active <= 1'b0; pos <= 6'd0;
			data_wr <= 1'b0; data_dir <= 1'b0; sck <= 1'b0; cs <= 1'b0;
			port_hi <= 5'd0; ignore_xfer <= 1'b0;
			// counters and configuration: the S-35180's own defaults
			sec <= 8'h00; min <= 8'h00; hr <= 8'h52;
			day <= 8'h26; mon <= 8'h10; yr <= 8'h26; dow <= 3'd1;
			mode24 <= 1'b1; gp <= 2'b00;
			intr1 <= 1'b0; intr2 <= 1'b0; p_low <= 1'b0; p_off <= 1'b0;
			stat2 <= 8'h00;
			alarm1_dow <= 8'h80; alarm1_hr <= 8'h80; alarm1_min <= 8'h80;
			alarm2_dow <= 8'h80; alarm2_hr <= 8'h80; alarm2_min <= 8'h80;
			clk_adj <= 8'h00; free_r <= 8'h00;
			int1_line <= 1'b0; int2_line <= 1'b0; line_d <= 1'b0;
		end else begin
			line_d <= line_now;
			// ---- port writes ----
			if (wr) begin
				data_wr  <= wdata[0];
				sck      <= wdata[1];
				cs       <= wdata[2];
				data_dir <= wdata[4];
				port_hi  <= wdata[7:3];
			end

			// ---- chip select released: commit a write, or just end a read ----
			if (wr && cs && !wdata[2]) begin
				if (active && !is_read)
					for (k = 0; k < 7; k = k + 1)
						if (k < byte_i)
							apply_byte(cmd, k[2:0], wbuf[k]);
				bit_i  <= 3'd0;
				byte_i <= 3'd0;
				pos    <= 6'd0;
				active <= 1'b0;
				ignore_xfer <= 1'b0;
			end

			// ---- clock rising edge ----
			if (rise) begin
				if (ignore_xfer) begin
					// stay quiet until chip select drops
				end else if (!active) begin
					sh <= in_byte;
					if (bit_i == 3'd7) begin
						// the command byte is complete: fixed code 0110 in bits 3:0
						if (in_byte[3:0] != 4'b0110) begin
							ignore_xfer <= 1'b1;
							bit_i <= 3'd0;
						end else begin
							active  <= 1'b1;
							cmd     <= cmd_now;
							is_read <= in_byte[7];
							snap    <= pack_now;
							if (in_byte[7] && cmd_now == 3'd0) begin
								intr1 <= 1'b0; intr2 <= 1'b0;
								p_low <= 1'b0; p_off <= 1'b0;
							end
							data_in <= 1'b0;
							pos     <= 6'd0;
							bit_i   <= 3'd0;
							byte_i  <= 3'd0;
						end
					end else
						bit_i <= bit_i + 3'd1;
				end else if (is_read) begin
					// counters only: the data line moves on the falling edge
					if (bit_i == 3'd7) begin
						bit_i  <= 3'd0;
						byte_i <= byte_i + 3'd1;
					end else
						bit_i <= bit_i + 3'd1;
				end else begin
					sh <= in_byte;
					if (bit_i == 3'd7) begin
						wbuf[byte_i] <= in_byte;
						byte_i <= byte_i + 3'd1;
						bit_i  <= 3'd0;
					end else
						bit_i <= bit_i + 3'd1;
				end
			end

			// ---- clock falling edge: present the next output bit ----
			if (fall && active && is_read) begin
				data_in <= snap[pos];
				if (pos < 6'd63)
					pos <= pos + 6'd1;
			end

			// ---- host calendar load ----
			// The HPS sends the time once per core start, already in the BCD
			// fields this part keeps, so nothing is converted here; the
			// counters just start from it and run on the crystal. The weekday
			// arrives as a plain 0..6 binary (tm_wday), which is the DS's own
			// convention, 0 = Sunday. Last before the tick, so a load and a
			// tick in the same cycle resolve the same way every time.
			if (rtc_load) begin
				sec <= rtc_host[7:0];
				min <= rtc_host[15:8];
				hr  <= mode24 ? h24_byte(rtc_host[23:16])
				              : h12_byte(rtc_host[23:16]);
				day <= rtc_host[31:24];
				mon <= rtc_host[39:32];
				yr  <= rtc_host[47:40];
				dow <= rtc_host[50:48];
			end

			// ---- one-second tick: the BCD counters ----
			// Last in the block on purpose: a parameter write committed in the
			// same cycle as a tick is overwritten by the tick, which is what
			// the hardware does (the counters keep running while the port is
			// being bit-banged) and, unlike the old split blocks, it is the
			// same answer every time.
			if (sec_tick) begin
				if (sec == 8'h59) begin
					sec <= 8'h00;
					min <= min_next;
					if (min == 8'h59) begin
						if (hr_wrap) begin
							dow <= dow_next;
							if (day == dim) begin
								day <= 8'h01;
								if (mon == 8'h12) begin
									mon <= 8'h01;
									yr  <= bcd_inc(yr);
								end else
									mon <= bcd_inc(mon);
							end else
								day <= bcd_inc(day);
						end
						hr <= hr_next;
					end
					// alarms are compared on the new minute; per-minute
					// INT1 modes pull the line low at every minute carry
					if (stat2[3:0] == 4'b0100) begin
						if (alarm1_match) begin
							int1_line <= 1'b1;
							intr1     <= 1'b1;
						end else
							int1_line <= 1'b0;
					end else if (stat2[3:0] == 4'b0010 ||
					             stat2[3:0] == 4'b0110 ||
					             stat2[3:0] == 4'b0011 ||
					             stat2[3:0] == 4'b0111) begin
						int1_line <= 1'b1;
						intr1     <= 1'b1;
					end else
						int1_line <= 1'b0;
					if (stat2[6]) begin
						if (alarm2_match) begin
							int2_line <= 1'b1;
							intr2     <= 1'b1;
						end else
							int2_line <= 1'b0;
					end else
						int2_line <= 1'b0;
				end else begin
					sec <= bcd_inc(sec);
					// per-minute steady 1 releases 30 s after the carry;
					// steady 2 is a 7.9 ms pulse, stretched to one second
					// because this model's clock only ticks once a second
					if (stat2[3:0] == 4'b0011 && sec == 8'h29)
						int1_line <= 1'b0;
					if (stat2[3:0] == 4'b0111)
						int1_line <= 1'b0;
				end
			end
		end
	end

	//------------------------------------------------------------------
	// port read
	//------------------------------------------------------------------
	always @(*) begin
		rdata    = 16'd0;
		rdata[0] = data_dir ? data_wr : data_in;
		rdata[1] = sck;
		rdata[2] = cs;
		rdata[7:3] = port_hi;
	end

	// /INT is one shared line, asserted while either alarm is matching. The
	// ARM7 only sees a falling edge on SIO, so the IF source is a one-cycle
	// pulse when the combined line goes active.
	assign irq = line_now & ~line_d;

endmodule
