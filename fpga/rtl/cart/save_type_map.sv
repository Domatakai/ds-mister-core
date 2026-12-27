//============================================================================
// NDS MiSTer Test — OSD save-type option index to internal chip code
//
// The OSD row lists its choices in menu order, and MiSTer writes that
// option's zero-based index into status[103:100]. The save model, probe,
// cart records and boot menu use their own internal part codes. This is the
// one place the two orders meet; keep it in step with CONF_STR.
//
//   OSD index -> internal kind
//   0  Auto        -> 0  (none)
//   1  EEPROM 0.5K -> 7
//   2  EEPROM 8K   -> 2
//   3  EEPROM 512K -> 1
//   4  EEPROM 128K -> 8
//   5  FLASH 256K  -> 10
//   6  FLASH 512K  -> 3
//   7  FLASH 1M    -> 4
//   8  FLASH 8M    -> 11
//   9  FRAM 8K     -> 9
//   10 FRAM 32K    -> 5
//   11 NAND        -> 6
//
// Internal kinds: 0 none, 1 EEPROM 512K, 2 EEPROM 8K, 3 FLASH 512K,
// 4 FLASH 1M, 5 FRAM 32K, 6 NAND, 7 EEPROM 0.5K, 8 EEPROM 128K,
// 9 FRAM 8K, 10 FLASH 256K, 11 FLASH 8M. Unknown indices act as Auto.
//============================================================================
module save_type_map (
	input      [3:0] osd,
	output reg [3:0] kind
);

always @(*) begin
	case (osd)
	4'd0:    kind = 4'd0;
	4'd1:    kind = 4'd7;
	4'd2:    kind = 4'd2;
	4'd3:    kind = 4'd1;
	4'd4:    kind = 4'd8;
	4'd5:    kind = 4'd10;
	4'd6:    kind = 4'd3;
	4'd7:    kind = 4'd4;
	4'd8:    kind = 4'd11;
	4'd9:    kind = 4'd9;
	4'd10:   kind = 4'd5;
	4'd11:   kind = 4'd6;
	default: kind = 4'd0;
	endcase
end

endmodule
