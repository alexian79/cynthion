from amaranth import *
from amaranth.build import *

class DebugInterface(Elaboratable):
    def __init__(self, CLK_FREQ=100_000_000, DEFAULT_SWCLK=1_000_000, DEFAULT_RST_TIMEOUT_USEC=10_000):
        # Parameters
        self.CLK_FREQ = CLK_FREQ
        self.DEFAULT_SWCLK = DEFAULT_SWCLK
        self.DEFAULT_RST_TIMEOUT_USEC = DEFAULT_RST_TIMEOUT_USEC

        # Define signals based on Verilog ports
        # Downwards interface to the pins
        self.rst = Signal()
        self.clk = Signal()
        self.swdi = Signal()
        self.tms_swdo = Signal()
        self.swwr = Signal()
        self.tck_swclk = Signal()
        self.tdi = Signal()
        self.tdo_swo = Signal()
        self.tgt_reset_state = Signal()
        self.tgt_reset_pin = Signal()

        # Interface to command controller
        self.addr32 = Signal(2)
        self.rnw = Signal()
        self.apndp = Signal()
        self.ack = Signal(3)
        self.dev = Signal(3)
        self.dwrite = Signal(32)
        self.dread = Signal(32)
        self.pinsin = Signal(16)
        self.pinsout = Signal(8)

        # Event triggers and responses
        self.command = Signal(5)
        self.go = Signal()
        self.done = Signal()
        self.perr = Signal()

        # ?
        self.is_jtag = Signal()

    def elaborate(self, platform):
        m = Module()

        # Instance of the Verilog blackbox module
        m.submodules.debug_if = Instance("dbgIF",
            # Parameters
            p_CLK_FREQ=self.CLK_FREQ,
            p_DEFAULT_SWCLK=self.DEFAULT_SWCLK,
            p_DEFAULT_RST_TIMEOUT_USEC=self.DEFAULT_RST_TIMEOUT_USEC,

            # Port mappings
            i_rst=self.rst,
            i_clk=self.clk,
            i_swdi=self.swdi,
            o_tms_swdo=self.tms_swdo,
            o_swwr=self.swwr,
            o_tck_swclk=self.tck_swclk,
            o_tdi=self.tdi,
            i_tdo_swo=self.tdo_swo,
            i_tgt_reset_state=self.tgt_reset_state,
            o_tgt_reset_pin=self.tgt_reset_pin,
            i_addr32=self.addr32,
            i_rnw=self.rnw,
            i_apndp=self.apndp,
            o_ack=self.ack,
            i_dev=self.dev,
            i_dwrite=self.dwrite,
            o_dread=self.dread,
            i_pinsin=self.pinsin,
            o_pinsout=self.pinsout,
            i_command=self.command,
            i_go=self.go,
            o_done=self.done,
            o_perr=self.perr,
        )

        return m
