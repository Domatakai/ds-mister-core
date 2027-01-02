//============================================================================
// NDS MiSTer Test — input mapper
//
// Turns the MiSTer virtual gamepad into Nintendo DS controls:
//
//   MiSTer pad (from "Define joystick buttons" order):
//     0 Right  1 Left  2 Down  3 Up   4 A    5 B    6 X    7 Y
//     8 L     9 R    10 Select 11 Start  12 L2  13 R2  14 L3  15 R3
//     (constants below — one-line change if a pad exposes another order;
//      the OSD Face/Shoulder swaps cover the common variants)
//
//   DS KEYINPUT (0x04000130, GBATEK — 0=Pressed, 1=Released):
//     0 A  1 B  2 Select  3 Start  4 Right 5 Left
//     6 Down 7 Up  8 R  9 L  10 X  11 Y
//
//   Stylus (bottom screen, 256x192):
//     OSD "Stylus cursor": Off / D-pad / Left stick / Pointer
//     OSD "Stylus tap":    L2 / R2 / L3 / R3  (any extra button)
//     Cursor accelerates while held; tap presses the "screen".
//     OSD "Rotation" rotates the pen with the screen: 180 flips both
//     the cursor steps and the pointer or absolute touchpad axes, so the
//     pen follows what the rotated picture shows. The 90/270 turns stay
//     in this mapper for the day the display path supports them.
//     Pointer moves the same cursor from hps_io's ps2_mouse -- a USB or
//     Bluetooth mouse, a trackpad, or a pen tablet in mouse mode -- and
//     its left button is the pen tip.  A hovering pen moves the cursor
//     without touching the screen, which is what the pen does on the DS.
//     OSD "Touchpad stylus": Off / Absolute.  MiSTer's Light Gun mode --
//     press the pad's OSD button with a finger on a DualShock 4 or a
//     DualSense touchpad -- sends that touchpad's position edge to edge on
//     joystick_l_analog_0, the wire the left stick already uses and this
//     core feeds to no game input.  Absolute puts the pen where the finger
//     is instead of walking a cursor there, and the tap button is the tip.
//     Without Light Gun mode the same touchpad arrives as a mouse and
//     drives the pointer mode above; that needs no option.
//     OSD "Microphone": Off / Button (hold R3) / Host device
//     "Host device" is the board ADC (mic_adc): an analog microphone wired to
//     the DE10-Nano's converter, sampled at 48 kHz. The DS reads it through
//     the touchscreen's AUX channel, so what leaves here is a 12-bit level,
//     not a pressed flag.
//
//   Lid (hinge): OSD "Lid close" picks the chord that shuts the shell —
//     L2+R2 (default when enabled) or L3+R3. While it is held the core
//     reports the hinge closed on EXTKEYIN bit 7 and the screens go dark,
//     which is what closing a real DS does.
//
// Keyboard users are covered by the framework — map the keyboard as a
// joystick in the MiSTer menu core and it arrives here as joy0.
//
// Player 2 joins in M5 with local DS-to-DS wireless play.
//============================================================================
module input_mapper (
	input            clk,
	input            reset,

	input     [31:0] joy0,
	input     [31:0] joy1,
	input     [15:0] stick0,   // hps_io joystick_l_analog_0: {Y[15:8], X[7:0]} signed
	input     [24:0] mouse,    // hps_io ps2_mouse: {toggle, Y, X, buttons}

	// OSD configuration
	input            menu_active,   // boot menu owns the screen: keys released
	input      [1:0] stylus_cursor, // 0 off, 1 d-pad, 2 left stick, 3 pointer
	input            stylus_abs,    // OSD "Touchpad stylus": 1 = absolute
	input      [1:0] rotation,      // code: 0, 1=90 CW, 2=180, 3=270 CW
	input      [1:0] tap_sel,       // 0 L2, 1 R2, 2 L3, 3 R3
	input            face_swap,     // A<->B, X<->Y
	input            shoulder_swap, // L<->R
	input      [1:0] mic_source,    // 0 off, 1 button (R3), 2 board ADC
	input     [11:0] mic_adc,       // the ADC's latest sample (mic_adc)
	input      [1:0] lid_sel,       // 0 ignore, 1 L2+R2, 2 L3+R3

	// toward main_bus (KEYINPUT/TSC servicing lands with the CPUs in M1)
	output reg [11:0] keys,        // KEYINPUT image, active low
	output reg  [8:0] touch_x,     // 0..255
	output reg  [7:0] touch_y,     // 0..191
	output reg        touch_down,
	output reg [11:0] mic_lvl,
	output reg        hinge_closed  // EXTKEYIN bit 7 (1 = closed)
);

//------------------------------------------------------------------
// MiSTer virtual gamepad bit positions
//------------------------------------------------------------------
localparam JR = 0, JL = 1, JD = 2, JU = 3;
localparam JA = 4, JB = 5, JX = 6, JY = 7;
localparam JLS = 8, JRS = 9, JSEL = 10, JST = 11;
localparam JL2 = 12, JR2 = 13, JL3 = 14, JR3 = 15;

wire btn_a = face_swap   ? joy0[JB] : joy0[JA];
wire btn_b = face_swap   ? joy0[JA] : joy0[JB];
wire btn_x = face_swap   ? joy0[JY] : joy0[JX];
wire btn_y = face_swap   ? joy0[JX] : joy0[JY];
wire btn_l = shoulder_swap ? joy0[JRS] : joy0[JLS];
wire btn_r = shoulder_swap ? joy0[JLS] : joy0[JRS];

wire joy_up = joy0[JU], joy_down = joy0[JD];
wire joy_left = joy0[JL], joy_right = joy0[JR];

// an absolute touchpad owns the pen outright, so the d-pad keeps its game
// meaning whatever the cursor row says
wire abs_mode = stylus_abs;
wire dpad_live = abs_mode ? 1'b1 : (stylus_cursor != 2'd1);

wire tap =
	(tap_sel == 2'd0) ? joy0[JL2] :
	(tap_sel == 2'd1) ? joy0[JR2] :
	(tap_sel == 2'd2) ? joy0[JL3] : joy0[JR3];

// The lid chord deliberately avoids Select and Start: those already drive
// the boot menu (its rising edge toggles the picker), so a Select-based
// chord would open the picker every time the shell was shut.
wire lid_chord =
	(lid_sel == 2'd1) ? (joy0[JL2] & joy0[JR2]) :
	(lid_sel == 2'd2) ? (joy0[JL3] & joy0[JR3]) : 1'b0;

wire [11:0] pressed; // active high
assign pressed[0]  = btn_a;
assign pressed[1]  = btn_b;
assign pressed[2]  = joy0[JSEL];
assign pressed[3]  = joy0[JST];
assign pressed[4]  = dpad_live ? joy_right : 1'b0;
assign pressed[5]  = dpad_live ? joy_left  : 1'b0;
assign pressed[6]  = dpad_live ? joy_down  : 1'b0;
assign pressed[7]  = dpad_live ? joy_up    : 1'b0;
assign pressed[8]  = btn_r;
assign pressed[9]  = btn_l;
assign pressed[10] = btn_x;
assign pressed[11] = btn_y;

//------------------------------------------------------------------
// Stylus cursor: step timing with hold acceleration
//   base 4 ms/step (250 px/s), after ~1 s held: 1 ms/step (1000 px/s)
//------------------------------------------------------------------
// clk_sys is the DS's 67.027964 MHz, so a 4 ms step is 268,112 cycles and
// the accelerated 1 ms step is 67,028. The acceleration point has always been
// 0.1 s (the 24-bit hold counter cannot hold a whole second at either clock),
// which is what this preserves.
localparam STEP_BASE = 24'd268_112; // cycles per step
localparam STEP_FAST = 24'd67_028;  // accelerated: 1 ms/step
localparam ACCEL_AFTER = 24'd6_702_796; // 0.1 s of hold

wire stick_right = $signed(stick0[7:0])   >  $signed(8'd40);
wire stick_left  = $signed(stick0[7:0])   < -$signed(8'd40);
wire stick_down  = $signed(stick0[15:8])  >  $signed(8'd40);
wire stick_up    = $signed(stick0[15:8])  < -$signed(8'd40);

wire use_stick = (stylus_cursor == 2'd2) && !abs_mode;
wire cur_r = use_stick ? stick_right : (stylus_cursor == 2'd1) ? joy_right : 1'b0;
wire cur_l = use_stick ? stick_left  : (stylus_cursor == 2'd1) ? joy_left  : 1'b0;
wire cur_d = use_stick ? stick_down  : (stylus_cursor == 2'd1) ? joy_down  : 1'b0;
wire cur_u = use_stick ? stick_up    : (stylus_cursor == 2'd1) ? joy_up    : 1'b0;

wire any_dir = cur_r | cur_l | cur_d | cur_u;

// Cursor steps in native screen axes, turned by the OSD rotation. The
// OSD offers 0 and 180 (code 2); the 90/270 codes keep their turns for
// the future display path: at 90 right display right is native up.
reg signed [1:0] step_x, step_y;
always @(*) begin
	case (rotation)
	2'd1: begin
		step_x = $signed({1'b0, cur_d}) - $signed({1'b0, cur_u});
		step_y = $signed({1'b0, cur_l}) - $signed({1'b0, cur_r});
	end
	2'd2: begin
		step_x = $signed({1'b0, cur_l}) - $signed({1'b0, cur_r});
		step_y = $signed({1'b0, cur_u}) - $signed({1'b0, cur_d});
	end
	2'd3: begin
		step_x = $signed({1'b0, cur_u}) - $signed({1'b0, cur_d});
		step_y = $signed({1'b0, cur_r}) - $signed({1'b0, cur_l});
	end
	default: begin
		step_x = $signed({1'b0, cur_r}) - $signed({1'b0, cur_l});
		step_y = $signed({1'b0, cur_d}) - $signed({1'b0, cur_u});
	end
	endcase
end

//------------------------------------------------------------------
// Pointer: the only pointing device a core is ever given
//------------------------------------------------------------------
// hps_io's ps2_mouse is one packet per toggle of bit 24: X in 15:8 and Y
// in 23:16 as a sign bit (4 and 5) plus a magnitude, the three buttons in
// 2:0. PS/2's Y grows upward and the screen's grows down, so Y is
// subtracted. Nothing here is absolute -- the HPS sends relative motion
// even for a tablet -- so the cursor starts at the centre and is moved,
// and a pen in mouse mode hovers (no button) and taps (left button).
wire pointer    = (stylus_cursor == 2'd3);
wire [8:0] m_dx = {mouse[4], mouse[15:8]};
wire [8:0] m_dy = {mouse[5], mouse[23:16]};
reg        m_tog = 1'b0;
wire       m_new = (m_tog ^ mouse[24]) && pointer && !menu_active;

// The mouse moves in displayed axes; turn its delta into native axes.
wire signed [9:0] mdx_s = {m_dx[8], m_dx};
wire signed [9:0] mdy_s = {m_dy[8], m_dy};
reg signed [9:0] ndx, ndy;
always @(*) begin
	case (rotation)
	2'd1: begin ndx = -mdy_s;       ndy = -mdx_s;       end
	2'd2: begin ndx = -mdx_s;       ndy =  mdy_s;       end
	2'd3: begin ndx =  mdy_s;       ndy =  mdx_s;       end
	default: begin ndx = mdx_s;     ndy = -mdy_s;       end
	endcase
end

reg signed [11:0] px, py;   // the move, before the clamp
always @(*) begin
	px = $signed({3'd0, touch_x}) + {{2{ndx[9]}}, ndx};
	py = $signed({4'd0, touch_y}) + {{2{ndy[9]}}, ndy};
end

//------------------------------------------------------------------
// Touchpad: the stick wire, read as an absolute position
//------------------------------------------------------------------
// MiSTer's Light Gun mode normalises the touchpad to -127..+127 edge to
// edge and sends X in stick0[7:0] and Y in stick0[15:8], signed, the same
// port the left stick uses.  The extremes land one count short of the
// screen's own range (254, not 255 or 191), so x gains its own top bit and
// y is scaled by 191/254 in shifts: the pen reaches column 255 and row 191
// instead of stopping a pixel short of the corner.  A stick can also send
// -128, which would wrap if it were added as unsigned, so the sum is signed
// and clamped at zero.
wire signed [8:0]  abx   = {stick0[7],  stick0[7:0]};   // signed, -128..127
wire signed [8:0]  aby   = {stick0[15], stick0[15:8]};
wire signed [9:0]  abx_n = abx + 10'sd127;             // -1..254
wire signed [9:0]  aby_n = aby + 10'sd127;
wire [8:0] abx_c = (abx_n < 0) ? 9'd0 : abx_n[8:0];
wire [8:0] aby_c = (aby_n < 0) ? 9'd0 : aby_n[8:0];
wire [8:0] abs_x = abx_c + {8'd0, abx_c[7]};           // 0..255
wire [7:0] abs_y = (aby_c[7:0] >> 1) + (aby_c[7:0] >> 2) +
                   (aby_c[7:0] >> 7);                  // 0..191

// The absolute touchpad reads in displayed axes: turn the point into the
// native screen rectangle. 90 degrees swaps the 256x192 axes, so each
// axis is rescaled (255/191 ~ 1.34375 and 191/255 ~ 0.75, shifts only).
wire [8:0] ay9 = {1'b0, abs_y};
wire [8:0] ay_raw = ay9 + (ay9 >> 1) - (ay9 >> 3) - (ay9 >> 5);
wire [8:0] ay_fit = (ay_raw > 9'd255) ? 9'd255 : ay_raw;
wire [8:0] ax9 = abs_x;
wire [8:0] ax_raw = ax9 - (ax9 >> 2);
wire [7:0] ax_fit = (ax_raw > 9'd191) ? 8'd191 : ax_raw[7:0];
reg [8:0] abs_rot_x;
reg [7:0] abs_rot_y;
always @(*) begin
	case (rotation)
	2'd1: begin abs_rot_x = ay_fit;          abs_rot_y = 8'd191 - ax_fit; end
	2'd2: begin abs_rot_x = 9'd255 - abs_x;  abs_rot_y = 8'd191 - abs_y;  end
	2'd3: begin abs_rot_x = 9'd255 - ay_fit; abs_rot_y = ax_fit;         end
	default: begin abs_rot_x = abs_x;        abs_rot_y = abs_y;          end
	endcase
end

reg [23:0] hold_cnt = 0;
reg [23:0] step_cnt = 0;
wire [23:0] step_period = (hold_cnt > ACCEL_AFTER) ? STEP_FAST : STEP_BASE;

always @(posedge clk) begin
	m_tog <= mouse[24];
	if (reset) begin
		hold_cnt <= 0;
		step_cnt <= 0;
		touch_x  <= 9'd128;
		touch_y  <= 8'd96;
	end else if (abs_mode) begin
		hold_cnt <= 0;
		step_cnt <= 0;
		touch_x  <= abs_rot_x;
		touch_y  <= abs_rot_y;
	end else if (m_new) begin
		hold_cnt <= 0;
		step_cnt <= 0;
		touch_x  <= (px < 12'sd0)   ? 9'd0   :
		            (px > 12'sd255) ? 9'd255 : px[8:0];
		touch_y  <= (py < 12'sd0)   ? 8'd0   :
		            (py > 12'sd191) ? 8'd191 : py[7:0];
	end else if (any_dir) begin
		hold_cnt <= (hold_cnt == 24'hFFFFFF) ? hold_cnt : hold_cnt + 1'd1;
		if (step_cnt >= step_period - 1'd1) begin
			step_cnt <= 0;
			if (step_x > 0 && touch_x < 9'd255) touch_x <= touch_x + 1'd1;
			else if (step_x < 0 && touch_x > 9'd0) touch_x <= touch_x - 1'd1;
			if (step_y > 0 && touch_y < 8'd191) touch_y <= touch_y + 1'd1;
			else if (step_y < 0 && touch_y > 8'd0) touch_y <= touch_y - 1'd1;
		end else begin
			step_cnt <= step_cnt + 1'd1;
		end
	end else begin
		hold_cnt <= 0;
		step_cnt <= 0;
	end
end

//------------------------------------------------------------------
// KEYINPUT (active low) + touch + mic
//------------------------------------------------------------------
always @(posedge clk) begin
	if (reset) begin
		keys         <= 12'hFFF;
		touch_down   <= 1'b0;
		mic_lvl      <= 12'h400;
		hinge_closed <= 1'b0;
	end else begin
		// while the boot menu has the screen, the game gets no input: the
		// same pad drives the picker, and a game left running in the
		// background must not see Select/A presses aimed at it
		keys <= menu_active ? 12'hFFF : ~pressed;
		// the pointer's left button is the pen tip; the pad modes keep the
		// OSD-selected tap button, and an absolute touchpad has no button of
		// its own (Light Gun mode drops the touchpad's click), so it taps too
		touch_down <= !menu_active &&
		              (abs_mode ? tap :
		               pointer ? mouse[0]
		                       : (stylus_cursor != 2'd0 && tap));
		// mid-scale is the DS's silent reading; R3 drives it high, the board
		// ADC passes through, and Off holds the floor whatever arrives
		mic_lvl <= (mic_source == 2'd1) ? (joy0[JR3] ? 12'hC00 : 12'h400) :
		           (mic_source == 2'd2) ? mic_adc : 12'h400;
		// the boot menu swallows the pad, so it owns the lid too
		hinge_closed <= !menu_active && lid_chord;
	end
end

initial begin
	touch_x = 9'd128;
	touch_y = 8'd96;
end

wire _unused = &{1'b0, joy1, 1'b0};
	// Read the sink so the analyser does not call it "assigned but never read"
	// (warning 10036). The branch cannot be taken and synthesises to nothing:
	// measured on a throwaway module, the warning goes from 1 to 0 with this
	// line and the netlist is unchanged.
	always @(*) if (_unused) begin end


endmodule
