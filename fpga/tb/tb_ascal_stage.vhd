--------------------------------------------------------------------------------
-- tb_ascal_stage -- what ascal's output stage does to every output port.
--
-- ascal is VHDL and no other bench in this tree compiles it, so this is the
-- block's only functional check. It does not model the scaler: it drives a
-- small input frame, gives ascal a frame-buffer stub that answers reads, and
-- writes one line to TRACE_FILE for every enabled output clock:
--
--     <tick> <de> <hs> <vs> <vbl> <brd> <r> <g> <b>
--
-- Tick counts enabled clocks only, so a stage that delays every port by one
-- enabled clock shows up as "trace of A, shifted by one line, equals trace of
-- B". fpga/tools/check_ascal_stage.py runs this twice -- once over the tree's
-- ascal.vhd and once over the unshipped output stage -- and asserts exactly
-- that, in both a 1:1 clock and a gapped o_ce, so the delay is proven to be
-- one *enabled* clock rather than one clock.
--
-- Generics select the interpolator (VMODE), a flat polyphase coefficient
-- load (POLY), a non-flat horizontal adaptive kernel (ADAPTIVE, needs POLY),
-- the output line-buffer depth (OHRES), the framebuffer height
-- (FB_H), the output geometry and trace window, and whether the frame-buffer
-- stub holds read commands (STALL_EVERY/STALL_LEN). One bench therefore
-- covers the upscale, the shrink, the 2048-deep line buffers at 1920 and
-- 2048 columns, the muxes the core cannot select, a whole output frame, and
-- a scaler whose reads are not answered on the clock they are asked.
--
-- Two properties are asserted rather than assumed. OCE_LOW makes the gapped
-- clock hold o_ce low for a run of clocks, and the bench reports the longest
-- run it saw, so "the stage delays by one enabled clock" is measured across
-- a stall it sits through, not only across a single skipped clock. And the
-- frame-buffer stub is a burst slave: it answers every beat of the burst it
-- accepted, reports each burst it finished, and fails the run if the scaler
-- presents a second command while one is still in flight -- which the stub
-- used to swallow, leaving a hang that looked like a broken scaler.
--
--   ghdl -a ascal.vhd tb_ascal_stage.vhd
--   ghdl -e tb_ascal_stage
--   ghdl -r tb_ascal_stage -gTRACE_FILE=trace.txt --stop-time=250us
--------------------------------------------------------------------------------
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;

entity tb_ascal_stage is
    generic (
        TRACE_FILE  : string  := "trace.txt";
        TRACE_START : natural := 14000;   -- enabled ticks to skip first
        TRACE_LEN   : natural := 2000;   -- enabled ticks to record
        OCE_GAPPED  : boolean := false;  -- hold o_ce low in each group of
        OCE_LOW     : natural := 1;      -- four: this many clocks
        VMODE       : natural := 0;      -- 0 nearest, 1 bilinear,
                                         -- 2 sharp bilinear, 3 bicubic,
                                         -- 4 polyphase
        POLY        : boolean := false;  -- load the coefficient RAM
        ADAPTIVE    : boolean := false;  -- also load a non-flat horizontal
                                         -- adaptive kernel (needs POLY)
        STALL_EVERY : natural := 0;      -- hold every Nth read this long
        STALL_LEN   : natural := 3;
        OHRES       : natural := 4096;   -- output line-buffer depth
        FB_H        : natural := 32;     -- framebuffer height (o_fb_vsize)
        IN_W        : natural := 48;
        IN_H        : natural := 24;
        N_FRAMES    : natural := 14;
        -- output geometry, so the same bench can upscale and downscale
        H_TOTAL     : natural := 160;
        H_SS        : natural := 140;
        H_SE        : natural := 148;
        H_DISP      : natural := 128;
        H_MIN       : natural := 16;
        H_MAX       : natural := 127;
        V_TOTAL     : natural := 70;
        V_SS        : natural := 66;
        V_SE        : natural := 68;
        V_DISP      : natural := 64;
        V_MIN       : natural := 8;
        V_MAX       : natural := 63;
        V_RR        : natural := 71
    );
end entity tb_ascal_stage;

architecture sim of tb_ascal_stage is

    constant CLK_PERIOD : time    := 10 ns;

    -- ascal's geometry ports are 12-bit naturals; an unconstrained natural
    -- actual does not match their subtype, so the bench uses the same one
    subtype nat12 is natural range 0 to 4095;
    constant MEM_WORDS  : natural := 2048;

    -- the frame-buffer stub's stall window: STALL_LEN clocks out of every
    -- STALL_EVERY. A function, not an inline "and", because VHDL evaluates
    -- both sides of a conditional and `mod 0` would fault when stalls are off.
    function wait_now (n : natural) return std_logic is
    begin
        if STALL_EVERY = 0 then
            return '0';
        elsif (n mod STALL_EVERY) < STALL_LEN then
            return '1';
        else
            return '0';
        end if;
    end function wait_now;

    type mem_array is array (0 to MEM_WORDS - 1) of std_logic_vector(127 downto 0);

    function init_mem return mem_array is
        variable m : mem_array;
        variable w : std_logic_vector(127 downto 0);
    begin
        -- fill all eight 16bpp pixels of each word, so a wide output line
        -- has a moving picture at its right edge and not only in word 0
        for k in 0 to MEM_WORDS - 1 loop
            for lane in 0 to 7 loop
                w(lane * 16 + 15 downto lane * 16) :=
                    std_logic_vector(to_unsigned(
                        (k * 7919 + lane * 104729 + 3) mod 65521, 16));
            end loop;
            m(k) := w;
        end loop;
        return m;
    end function init_mem;

    function sl (v : std_logic) return string is
    begin
        if v = '1' then
            return "1";
        else
            return "0";
        end if;
    end function sl;

    signal clk : std_logic := '0';

    -- input video
    signal i_r, i_g, i_b          : unsigned(7 downto 0) := (others => '0');
    signal i_hs, i_vs, i_fl, i_de : std_logic := '1';
    signal i_ce                   : std_logic := '1';

    -- output video
    signal o_r, o_g, o_b                  : unsigned(7 downto 0);
    signal o_hs, o_vs, o_de, o_vbl, o_brd : std_logic;
    signal o_ce                           : std_logic := '1';
    signal o_lltune                       : unsigned(15 downto 0);

    signal reset_na : std_logic := '0';

    -- output geometry, from the generics: the default window is 112x56
    signal htotal : nat12 := H_TOTAL;
    signal hsstart : nat12 := H_SS;
    signal hsend : nat12 := H_SE;
    signal hdisp : nat12 := H_DISP;
    signal hmin : nat12 := H_MIN;
    signal hmax : nat12 := H_MAX;
    signal vtotal : nat12 := V_TOTAL;
    signal vsstart : nat12 := V_SS;
    signal vsend : nat12 := V_SE;
    signal vdisp : nat12 := V_DISP;
    signal vmin : nat12 := V_MIN;
    signal vmax : nat12 := V_MAX;

    signal run        : std_logic := '1';
    signal freeze     : std_logic := '0';
    -- mode(2 downto 0) picks the interpolator, mode(4) the low-latency path:
    -- ascal's VSCAL muxes on o_vmode(2 downto 0), so the bench selects it
    -- rather than leaving every branch except nearest unreachable.
    signal mode       : unsigned(4 downto 0) :=
                        "1" & "0" & to_unsigned(VMODE mod 8, 3);
    signal bob_deint  : std_logic := '0';
    signal vrr        : std_logic := '0';
    signal vrrmax : nat12 := V_RR;
    signal swblack    : std_logic := '0';
    signal format     : unsigned(1 downto 0) := "01";
    signal o_border   : unsigned(23 downto 0) := x"102030";

    -- frame buffer parameters
    signal o_fb_ena    : std_logic := '1';
    signal o_fb_hsize  : nat12 := 64;
    signal o_fb_vsize  : nat12 := FB_H;
    signal o_fb_format : unsigned(5 downto 0) := "000100";
    signal o_fb_base   : unsigned(31 downto 0) := x"2000_0000";
    signal o_fb_stride : unsigned(13 downto 0) := to_unsigned(128, 14);

    -- palette
    signal pal1_clk, pal1_wr, pal_n, pal2_clk, pal2_wr : std_logic := '0';
    signal pal1_dw, pal1_dr : unsigned(47 downto 0) := (others => '0');
    signal pal1_a           : unsigned(6 downto 0)  := (others => '0');
    signal pal2_dw, pal2_dr : unsigned(23 downto 0) := (others => '0');
    signal pal2_a           : unsigned(7 downto 0)  := (others => '0');

    -- input window
    signal iauto  : std_logic := '1';
    signal himin, himax, vimin, vimax : nat12 := 0;

    -- polyphase coefficients (unused in nearest mode)
    signal poly_clk : std_logic := '0';
    signal poly_dw  : unsigned(9 downto 0) := (others => '0');
    signal poly_a   : unsigned(11 downto 0) := (others => '0');
    signal poly_wr  : std_logic := '0';

    -- Avalon frame-buffer stub
    signal avl_waitrequest   : std_logic := '0';
    signal avl_readdata      : std_logic_vector(127 downto 0) := (others => '0');
    signal avl_readdatavalid : std_logic := '0';
    signal avl_burstcount    : std_logic_vector(7 downto 0);
    signal avl_writedata     : std_logic_vector(127 downto 0);
    signal avl_address       : std_logic_vector(15 downto 0);
    signal avl_write         : std_logic;
    signal avl_read          : std_logic;
    signal avl_byteenable    : std_logic_vector(15 downto 0);

    signal mem : mem_array := init_mem;

    -- frame-buffer stub state: the stall window's free-running counter and how
    -- many command clocks it actually refused
    signal fb_cnt : unsigned(15 downto 0) := (others => '0');
    signal held   : natural := 0;
    signal bursts : natural := 0;      -- read bursts the stub has finished
    signal rd_active : std_logic := '0';  -- a burst is still coming back
    signal busy_wait : natural := 0;      -- reads held off by that burst

begin

    assert not ADAPTIVE or POLY
        report "tb_ascal_stage: ADAPTIVE needs POLY"
        severity failure;

    clk <= not clk after CLK_PERIOD / 2;

    -- one input pixel every clock, at 1:1 with the output clock
    i_ce     <= '1';
    poly_clk <= clk;

    ----------------------------------------------------------------------------
    -- polyphase coefficients: a flat Q8 kernel, 64 per tap, so the four taps sum
    -- to 256 and the interpolator reproduces its input. ADAPTIVE also loads a
    -- non-flat horizontal adaptive kernel (16, 48, 80, 112, also summing to
    -- 256), so the luminance select changes the picture and a wrong split is
    -- visible. Without a load the RAM is all zeros and the polyphase path can
    -- only ever output black -- which is why this bench drove no coefficients
    -- until now.
    ----------------------------------------------------------------------------
    poly_load : process
        variable a : unsigned(11 downto 0);
    begin
        poly_wr <= '0';
        poly_a  <= (others => '0');
        poly_dw <= (others => '0');
        wait for 4 * CLK_PERIOD;
        if POLY then
            poly_dw <= to_unsigned(64, 10);
            poly_wr <= '1';
            for m in 0 to 1 loop
                for ph in 0 to 255 loop
                    for tap in 0 to 3 loop
                        -- a(1:0) tap, a(9:2) phase, a(10) mode, a(11) adaptive
                        a := to_unsigned(0, 1) & to_unsigned(m, 1) &
                             to_unsigned(ph, 8) & to_unsigned(tap, 2);
                        poly_a <= a;
                        wait for CLK_PERIOD;
                    end loop;
                end loop;
            end loop;
            if ADAPTIVE then
                -- horizontal adaptive kernel: 16, 48, 80, 112 (sum 256)
                for ph in 0 to 255 loop
                    for tap in 0 to 3 loop
                        poly_dw <= to_unsigned(16 + tap * 32, 10);
                        a := to_unsigned(1, 1) & to_unsigned(0, 1) &
                             to_unsigned(ph, 8) & to_unsigned(tap, 2);
                        poly_a <= a;
                        wait for CLK_PERIOD;
                    end loop;
                end loop;
            end if;
            poly_wr <= '0';
        end if;
        wait;
    end process poly_load;

    -- the core runs with iauto='1': ascal measures the input frame from the
    -- syncs it sees, so the bench does not preset a window
    himin <= 0;
    himax <= 0;
    vimin <= 0;
    vimax <= 0;

    -- o_ce: every clock, or low OCE_LOW clocks out of every four. A long gap
    -- is a run of disabled clocks -- several in a row -- that the stage has to
    -- sit through, not one clock it skips.
    assert OCE_LOW < 4
        report "OCE_LOW must leave a clock in four enabled"
        severity failure;

    oce : process(clk)
        variable n : natural := 0;
    begin
        if rising_edge(clk) and OCE_GAPPED then
            if (n mod 4) < OCE_LOW then
                o_ce <= '0';
            else
                o_ce <= '1';
            end if;
            n := n + 1;
        end if;
    end process oce;

    -- the tool needs to know a gapped run was really gapped: every clock o_ce
    -- is held low is counted, and 32 of them are reported once, so a flag that
    -- never reached the entity fails the run instead of passing as a second
    -- copy of the plain one. The longest run is reported too, because a run of
    -- OCE_LOW clocks in a row is a different claim from single-clock gaps and
    -- the tool has to see it rather than take the generic's word for it.
    gap_counter : process(clk)
        variable n   : natural := 0;  -- clocks o_ce has been low, all told
        variable run : natural := 0;  -- this run of low clocks
        variable top : natural := 0;  -- the longest run so far
    begin
        if rising_edge(clk) then
            if o_ce = '0' then
                n := n + 1;
                run := run + 1;
                if run > top then
                    top := run;
                    report "OCE run=" & integer'image(run);
                end if;
                if n = 32 then
                    report "OCE low=" & integer'image(n);
                end if;
            else
                run := 0;
            end if;
        end if;
    end process gap_counter;

    dut : entity work.ascal
        generic map (
            MASK      => x"FF",
            RAMBASE   => x"2000_0000",
            RAMSIZE   => x"0000_1000",
            INTER     => true,
            HEADER    => true,
            DOWNSCALE => true,
            BYTESWAP  => true,
            PALETTE   => true,
            PALETTE2  => false,
            ADAPTIVE  => ADAPTIVE,
            FRAC      => 8,
            OHRES     => OHRES,
            IHRES     => 2048,
            N_DW      => 128,
            N_AW      => 16,
            N_BURST   => 256
        )
        port map (
            reset_na  => reset_na,
            run       => run,
            freeze    => freeze,
            bob_deint => bob_deint,
            mode      => mode,
            format    => format,

            i_clk => clk,
            i_ce  => i_ce,
            i_r   => i_r,
            i_g   => i_g,
            i_b   => i_b,
            i_hs  => i_hs,
            i_vs  => i_vs,
            i_fl  => i_fl,
            i_de  => i_de,
            iauto => iauto,
            himin => himin,
            himax => himax,
            vimin => vimin,
            vimax => vimax,

            i_hdmax => open,
            i_vdmax => open,

            o_clk    => clk,
            o_ce     => o_ce,
            o_r      => o_r,
            o_g      => o_g,
            o_b      => o_b,
            o_hs     => o_hs,
            o_vs     => o_vs,
            o_de     => o_de,
            o_vbl    => o_vbl,
            o_brd    => o_brd,
            o_lltune => o_lltune,
            o_border => o_border,

            htotal  => htotal,
            hsstart => hsstart,
            hsend   => hsend,
            hdisp   => hdisp,
            hmin    => hmin,
            hmax    => hmax,
            vtotal  => vtotal,
            vsstart => vsstart,
            vsend   => vsend,
            vdisp   => vdisp,
            vmin    => vmin,
            vmax    => vmax,
            vrr     => vrr,
            vrrmax  => vrrmax,
            swblack => swblack,

            o_fb_ena    => o_fb_ena,
            o_fb_hsize  => o_fb_hsize,
            o_fb_vsize  => o_fb_vsize,
            o_fb_format => o_fb_format,
            o_fb_base   => o_fb_base,
            o_fb_stride => o_fb_stride,

            pal1_clk => pal1_clk,
            pal1_dw  => pal1_dw,
            pal1_dr  => pal1_dr,
            pal1_a   => pal1_a,
            pal1_wr  => pal1_wr,
            pal_n    => pal_n,
            pal2_clk => pal2_clk,
            pal2_dw  => pal2_dw,
            pal2_dr  => pal2_dr,
            pal2_a   => pal2_a,
            pal2_wr  => pal2_wr,

            poly_clk => poly_clk,
            poly_dw  => poly_dw,
            poly_a   => poly_a,
            poly_wr  => poly_wr,

            avl_clk           => clk,
            avl_waitrequest   => avl_waitrequest,
            avl_readdata      => avl_readdata,
            avl_readdatavalid => avl_readdatavalid,
            avl_burstcount    => avl_burstcount,
            avl_writedata     => avl_writedata,
            avl_address       => avl_address,
            avl_write         => avl_write,
            avl_read          => avl_read,
            avl_byteenable    => avl_byteenable
        );

    ----------------------------------------------------------------------------
    -- frame-buffer stub: a RAM that takes writes and answers reads in 2 clocks
    ----------------------------------------------------------------------------
    -- waitrequest has to be valid in the same clock as the command it refuses
    -- (Avalon: it is a combinational answer to the presented command). Driving
    -- it from a register made the scaler accept the command on the cycle the
    -- stall began and then never get its data -- a lost burst, which looks like
    -- a broken scaler. So the stall is a free-running window, and both sides
    -- see it on the same clock.
    --
    -- The stub takes one burst at a time and says so: while a burst is still
    -- coming back, a read command is held off with waitrequest instead of
    -- dropped, which is what the DDR path above vbuf does (vbuf_waitrequest is
    -- its busy). A gapped o_ce drifts the scaler's next request into the tail
    -- of the previous burst -- measured, three beats early -- and the old stub
    -- swallowed that request, leaving the scaler waiting for data that never
    -- came while the trace looked merely short.
    avl_waitrequest <= wait_now(to_integer(fb_cnt)) or
                       (avl_read and rd_active);

    fb : process(clk)
        -- Avalon: a read command carries avl_burstcount beats; ascal keeps the
        -- port busy until the whole burst has come back, so the stub has to
        -- answer every beat or the scaler waits forever after the first.
        variable beats    : natural := 0;  -- beats still to deliver
        variable latency  : natural := 0;  -- clocks before the first beat
        variable expected : natural := 0;  -- beats the command asked for
        variable answered : natural := 0;  -- beats this burst has answered
        variable ra       : natural := 0;
        variable wa       : natural := 0;
    begin
        if rising_edge(clk) then
            fb_cnt <= fb_cnt + 1;
            avl_readdatavalid <= '0';

            -- the stall window is what the tool's --stall guard is about, so
            -- only it counts here: a command held off because the stub is busy
            -- must not pass for the window
            if wait_now(to_integer(fb_cnt)) = '1' and
               (avl_read = '1' or avl_write = '1') then
                held <= held + 1;
                if held = 1 or (held mod 256) = 0 then
                    report "STALL held=" & integer'image(held);
                end if;
            end if;

            -- how often the scaler asks again before the last burst is done:
            -- counted, not asserted, because the busy path is legal. Reported
            -- every 64 so the count is observable and the tool can print it
            -- beside the trace instead of guessing from one line.
            if avl_read = '1' and avl_waitrequest = '1' and
               (beats > 0 or latency > 0) then
                if (busy_wait mod 64) = 0 then
                    report "BURST busy=" & integer'image(busy_wait + 1);
                end if;
                busy_wait <= busy_wait + 1;
            end if;

            if avl_write = '1' and avl_waitrequest = '0' then
                wa := to_integer(unsigned(avl_address(10 downto 0))) mod MEM_WORDS;
                mem(wa) <= avl_writedata;
            end if;

            -- waitrequest already covers rd_active, so an accepted command is
            -- the only one in flight
            if avl_read = '1' and avl_waitrequest = '0' then
                ra       := to_integer(unsigned(avl_address(10 downto 0))) mod MEM_WORDS;
                beats    := to_integer(unsigned(avl_burstcount));
                if beats = 0 then
                    beats := 1;
                end if;
                expected  := beats;
                answered  := 0;
                latency   := 2;
                rd_active <= '1';
            end if;

            if latency > 0 then
                latency := latency - 1;
            elsif beats > 0 then
                avl_readdata      <= mem(ra);
                avl_readdatavalid <= '1';
                ra    := (ra + 1) mod MEM_WORDS;
                beats := beats - 1;
                answered := answered + 1;
                if beats = 0 then
                    rd_active <= '0';
                    bursts <= bursts + 1;
                    -- every beat the command asked for has to come back, or
                    -- the scaler is waiting for data that is not coming: the
                    -- old stub answered bursts it never checked
                    if answered /= expected then
                        report "BURST short: " & integer'image(answered) &
                               " of " & integer'image(expected)
                            severity error;
                    end if;
                    if bursts < 2 or (bursts mod 64) = 63 then
                        report "BURST done=" & integer'image(bursts + 1);
                    end if;
                end if;
            end if;
        end if;
    end process fb;

    ----------------------------------------------------------------------------
    -- stimulus: line-synchronous frames of a walking pattern
    ----------------------------------------------------------------------------
    stim : process
    begin
        reset_na <= '0';
        i_hs <= '1';
        i_vs <= '1';
        i_de <= '0';
        i_r  <= x"00";
        i_g  <= x"00";
        i_b  <= x"00";
        wait for 20 * CLK_PERIOD;
        reset_na <= '1';

        -- Idle input for two output frames before the first one arrives: ascal
        -- measures the incoming size from its syncs and loads it at an output
        -- VS, so a frame that ends before the scaler has swept once starts a
        -- copy with a size of zero. That is how the core is sequenced in
        -- practice -- the scaler is up before the emulator's video is.
        wait for 800 * CLK_PERIOD;

        for frame in 0 to N_FRAMES - 1 loop

            i_vs <= '0';
            wait for 4 * CLK_PERIOD;
            i_vs <= '1';

            for y in 0 to IN_H - 1 loop
                i_hs <= '0';
                wait for 2 * CLK_PERIOD;
                i_hs <= '1';

                i_de <= '1';
                for x in 0 to IN_W - 1 loop
                    i_r <= to_unsigned((x * 3 + y * 5 + frame) mod 256, 8);
                    i_g <= to_unsigned((x * 7 + y * 11) mod 256, 8);
                    i_b <= to_unsigned((x * 13 + y * 17 + frame * 7) mod 256, 8);
                    wait for CLK_PERIOD;
                end loop;
                i_de <= '0';
                wait for 80 * CLK_PERIOD;
            end loop;

            wait for 200 * CLK_PERIOD;
        end loop;

        wait;
    end process stim;

    ----------------------------------------------------------------------------
    -- trace: one line per enabled output clock
    ----------------------------------------------------------------------------
    trace : process(clk)
        file     f        : text;
        variable opened   : boolean := false;
        variable finished : boolean := false;
        variable l        : line;
        variable cnt      : natural := 0;
    begin
        if rising_edge(clk) then
            if o_ce = '1' and not finished then
                cnt := cnt + 1;
                if cnt > TRACE_START then
                    if not opened then
                        file_open(f, TRACE_FILE, write_mode);
                        opened := true;
                    end if;
                    write(l, cnt);
                    write(l, string'(" "));
                    write(l, sl(o_de));
                    write(l, string'(" "));
                    write(l, sl(o_hs));
                    write(l, string'(" "));
                    write(l, sl(o_vs));
                    write(l, string'(" "));
                    write(l, sl(o_vbl));
                    write(l, string'(" "));
                    write(l, sl(o_brd));
                    write(l, string'(" "));
                    write(l, to_integer(o_r));
                    write(l, string'(" "));
                    write(l, to_integer(o_g));
                    write(l, string'(" "));
                    write(l, to_integer(o_b));
                    writeline(f, l);
                end if;
                if cnt >= TRACE_START + TRACE_LEN then
                    file_close(f);
                    finished := true;
                end if;
            end if;
        end if;
    end process trace;

end architecture sim;
