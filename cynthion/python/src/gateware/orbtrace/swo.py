from amaranth import *
from luna.gateware.stream import StreamInterface

class PulseLengthCapture(Elaboratable):
    def __init__(self, n_bits):
        self.n_bits = n_bits
        self.input_signal = Signal(2)
        self.source = StreamInterface(extra_fields=[
            ("count", n_bits),
            ("level", 1),
        ])
    
    def elaborate(self, platform):
        m = Module()
        source = self.source

        state = Signal(3)
        m.d.sync += state.eq(Cat(self.input_signal[1], self.input_signal[0], state[0]))

        add_2 = Signal()
        output_0 = Signal()
        output_1 = Signal()

        with m.Switch(state):
            with m.Case(0b000):
                m.d.comb += add_2.eq(1)
            with m.Case(0b111):
                m.d.comb += add_2.eq(1)

            with m.Case(0b011):
                m.d.comb += output_0.eq(1)
            with m.Case(0b100):
                m.d.comb += output_0.eq(1)

            with m.Case(0b001):
                m.d.comb += output_1.eq(1)
            with m.Case(0b110):
                m.d.comb += output_1.eq(1)

            with m.Case(0b010):
                m.d.comb += add_2.eq(1)
            with m.Case(0b101):
                m.d.comb += add_2.eq(1)


        count = Signal(self.n_bits)

        m.d.sync += [
            source.level.eq(state[2]),
            source.valid.eq(0),
        ]

        with m.If(count[-1]):
            m.d.sync += [
                source.count.eq(count),
                source.valid.eq(1),
                count.eq(0),
            ]

        with m.If(add_2 & ~count[-1]):
            m.d.sync += count.eq(count + 2)

        with m.If(output_0):
            m.d.sync += [
                source.count.eq(count),
                source.valid.eq(1),
                count.eq(2),
            ]

        with m.If(output_1):
            m.d.sync += [
                source.count.eq(count + 1),
                source.valid.eq(1),
                count.eq(1),
            ]
        return m

class ManchesterDecoder(Elaboratable):
    def __init__(self, n_bits):
        self.sink = StreamInterface(extra_fields=[('count', n_bits), ('level', 1)])
        self.source = StreamInterface(payload_width=1)

        self.short_threshold = Signal(n_bits)
        self.long_threshold  = Signal(n_bits)
        self.edge_counter    = Signal(8)

        self.short      = Signal()
        self.long       = Signal()
        self.extra_long = Signal()
        self.frame_reset= Signal()
        self.capture    = Signal()

    def elaborate(self, platform):
        m = Module()

        # Default logic
        with m.If(self.source.ready & self.source.valid):
            m.d.sync += [
                self.source.first.eq(0),
                self.edge_counter.eq(self.edge_counter + 1)
            ]

        with m.FSM():
            with m.State("IDLE"):
                m.d.comb += self.sink.ready.eq(1)
                with m.If(self.sink.valid & self.sink.level & (self.sink.count[-2:] == 0)):
                    m.d.sync += [
                        self.source.first.eq(1),
                        self.edge_counter.eq(0),
                    ]
                    with m.If(self.sink.count > 6):
                        m.d.sync += [
                            self.short_threshold.eq(self.sink.count + (self.sink.count >> 1)),
                            self.long_threshold.eq((self.sink.count << 1) + (self.sink.count >> 1)),
                        ]
                    with m.Else():
                        m.d.sync += [
                            self.short_threshold.eq(8),
                            self.long_threshold.eq(14),
                        ]
                    m.next = "CENTER"

            with m.State("CENTER"):
                m.d.comb += self.sink.ready.eq(1)

                with m.If(self.sink.valid & (self.sink.count <= self.short_threshold)):
                    # short
                    m.d.comb += self.capture.eq(0)
                    m.next = "EDGE"
                with m.Elif(self.sink.valid & (self.sink.count > self.long_threshold)):
                    # extra_long
                    m.next = "IDLE"
                with m.Elif(self.sink.valid):
                    # long
                    m.d.comb += self.capture.eq(1)

                with m.If(self.edge_counter[-1]):
                    m.next = "IDLE"

            with m.State("EDGE"):
                m.d.comb += self.sink.ready.eq(1)

                with m.If(self.sink.valid & (self.sink.count <= self.short_threshold)):
                    # short
                    m.d.comb += self.capture.eq(1)
                    m.next = "CENTER"
                with m.Elif(self.sink.valid & (self.sink.count > self.short_threshold)):
                    # long or extra_long
                    m.next = "IDLE"

                with m.If(self.edge_counter[-1]):
                    m.next = "IDLE"

        # Combinational signals
        m.d.comb += [
            self.short.eq(self.sink.count <= self.short_threshold),
            self.extra_long.eq(self.sink.count > self.long_threshold),
            self.long.eq(~self.short & ~self.extra_long),
            self.frame_reset.eq(self.edge_counter[-1]),
        ]

        with m.If(self.capture):
            m.d.comb += [
                self.source.data.eq(self.sink.level),
                self.source.valid.eq(1),
            ]

        return m


class BitsToBytes(Elaboratable):
    def __init__(self):
        self.sink = StreamInterface(payload_width=1)
        self.source = StreamInterface(payload_width=8)
        self.sr = Signal(9)

    def elaborate(self, platform):
        m = Module()

        m.d.comb += [
            self.source.valid.eq(self.sr[0]),
            self.source.data.eq(self.sr[1:]),
            self.sink.ready.eq(~self.source.valid),
        ]

        with m.If(self.sink.valid & self.sink.ready):
            m.d.sync += self.sr.eq(Cat(self.sr[1:], self.sink.data))
            with m.If(self.sink.first):
                m.d.sync += self.sr.eq(Cat(C(0x80, 8), self.sink.data))

        with m.If(self.source.valid & self.source.ready):
            m.d.sync += self.sr.eq(0x100)

        return m


class NRZDecoder(Elaboratable):
    def __init__(self, n_bits):
        self.sink = StreamInterface(payload_layout=[('count', n_bits), ('level', 1)])
        self.source = StreamInterface(payload_layout=[('data', 1)])
        self.bitlen = Signal(16, reset=8000)

        self.acc = Signal(n_bits + 8)
        self.cnt = Signal(4)

    def elaborate(self, platform):
        m = Module()

        m.d.comb += [
            self.source.valid.eq((self.acc >= self.bitlen) & (self.cnt < 12)),
            self.sink.ready.eq(~self.source.valid),
        ]

        with m.If(self.sink.ready & self.sink.valid):
            m.d.sync += [
                self.acc.eq((self.sink.count << 4) + (self.bitlen >> 1)),
                self.source.data.eq(self.sink.level),
                self.cnt.eq(0),
            ]
        with m.Elif(self.source.valid & self.source.ready):
            m.d.sync += [
                self.acc.eq(self.acc - self.bitlen),
                self.cnt.eq(self.cnt + 1),
            ]

        return m


class UARTDecoder(Elaboratable):
    def __init__(self):
        self.sink = StreamInterface(payload_layout=[('data', 1)])
        self.source = StreamInterface(payload_layout=[('data', 8)])
        self.sr = Signal(10)

    def elaborate(self, platform):
        m = Module()

        fsm = m.FSM(reset_state="WAITSTART")
        m.submodules.fsm = fsm

        m.d.comb += [
            self.source.valid.eq(self.sr[0] & self.sr[9]),
            self.source.data.eq(self.sr[1:]),
            self.sink.ready.eq(~self.source.valid),
        ]

        with fsm:
            with fsm.State("WAITSTART"):
                with m.If(self.sink.valid & self.sink.ready & (self.sink.data == 0)):
                    m.d.sync += self.sr.eq(0x200)
                    fsm.next = "GETBITS"

            with fsm.State("GETBITS"):
                with m.If(self.sink.valid & self.sink.ready):
                    m.d.sync += self.sr.eq(Cat(self.sr[1:], self.sink.data))
                with m.If(self.sr[0]):
                    fsm.next = "WAITSTART"

        with m.If(self.source.valid & self.source.ready):
            m.d.sync += self.sr.eq(0x200)

        return m

class DDRIn(Elaboratable):
    def __init__(self):
        self.data_in = Signal()
        self.data_out = Signal(2)
    
    def elaborate(self, platform):
        m = Module()

        m.d.sync2x += self.data_out.eq( Cat(self.data_in, self.data_out[0]))
        return m


class ManchesterEncoder(Elaboratable):
    def __init__(self):
        # Inputs
        self.data_in    = Signal()  # The input data bit to encode
        # Outputs
        self.data_out   = Signal()  # Manchester-encoded output
       
    def elaborate(self, platform):
        m = Module()

        # Internal register to hold the current bit being encoded
        current_bit = Signal()
        # Half-bit clock signal toggles every half bit period
        mid_bit_clock = Signal(reset=0)

        m.d.enc += current_bit.eq(self.data_in)

        # Toggle mid_bit_clock every half bit. This logic assumes
        # you are running at twice the bit frequency and that each
        # clock cycle corresponds to a half-bit period.
        # For a given clock, you might need an external counter to
        # create this half-bit timing. For simplicity, let's say
        # each clock tick is a half-bit.
        m.d.enc2x += mid_bit_clock.eq(~mid_bit_clock)

        # Manchester encoding: data_out = current_bit XOR mid_bit_clock
        # When current_bit=0: output toggles from low-to-high at half bit,
        # When current_bit=1: output toggles from high-to-low at half bit.
        m.d.comb += self.data_out.eq(current_bit ^ mid_bit_clock)

        return m


def test_swo(): 
    from amaranth.sim import Simulator   
    import itertools
    class DUT(Elaboratable):
        def __init__(self):
            self.input_signal = Signal(1)

        
        def elaborate(self, platform):
            m = Module()
            m.submodules.ddrin = ddrin = DDRIn()
            m.submodules.plc = plc = PulseLengthCapture(16)
            m.submodules.md = md = ManchesterDecoder(16)
            m.submodules.b2b = b2b = BitsToBytes()
            #m.d.comb += plc.input_signal.eq(self.input_signal)
            m.d.comb += md.sink.stream_eq(plc.source)
            m.d.comb += b2b.sink.stream_eq(md.source)
            m.d.comb += b2b.source.ready.eq(1)
            m.d.comb += ddrin.data_in.eq(self.input_signal)
            m.d.comb += plc.input_signal.eq(ddrin.data_out)
            cnt = Signal()
            m.d.enc += cnt.eq(cnt+1)
            return m  
    m = Module()
    m.submodules.dut = dut = DUT()
    
    async def testbench(ctx):
        input_signal_seqence = ss = [0,0,1,0,0,1,1,0,1,0,0,1,0,1,1,0,0,1,1,0,0,0] # should read 1 start bit + 0x65
        #from https://developer.arm.com/documentation/ddi0314/h/Serial-Wire-Output/SWO-trace-port/Physical-pin-protocol
        ctx.set(dut.input_signal, 0)
        await ctx.tick()
        #print(dir(ctx))
        for i in range(5):
            await ctx.tick("enc")
        for i, in itertools.batched(ss, n=1):
            ctx.set(dut.input_signal, i)
            await ctx.tick("enc")
    
    sim = Simulator(m)
    sim.add_clock(1/60e6)
    sim.add_clock(1/120e6, domain='sync2x')
    sim.add_clock(1/6e6, domain='enc')
    #sim.add_clock(1/2e6 ,domain='enc2x', phase=1/2e6)
    sim.add_testbench(testbench)
    with sim.write_vcd(vcd_file="test_swo.vcd"):
        sim.run_until(40e-6)

if __name__ == "__main__":
    test_swo()

