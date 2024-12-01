from amaranth import *
from ..analyzer.fifo import StreamFIFO
from amaranth.sim import *
from amaranth.lib.fifo import AsyncFIFO, SyncFIFO
from luna.gateware.stream           import StreamInterface

class StreamTap(Elaboratable):
    def __init__(self):
        self.stream = StreamInterface()
        self.payload = Signal(8)
        self.valid = Signal()
        self.last = Signal()
        self.first = Signal()
        self.ready = Signal()
    
    def elaborate(self, platform):
        m = Module()
        m.d.comb += self.payload.eq(self.stream.payload)
        m.d.comb += self.ready.eq(self.stream.ready)
        m.d.comb += self.first.eq(self.stream.first)
        m.d.comb += self.last.eq(self.stream.last)
        m.d.comb += self.valid.eq(self.stream.valid)
        return m
    
class SerialLastFIFO(Elaboratable):
    def __init__(self, payload_width=8):
        self.timeout = Signal(32)
        self.input  = StreamInterface(payload_width=payload_width)
        self.output = StreamInterface(payload_width=payload_width)

    def elaborate(self, platform):
        m = Module()
        #m.submodules.fifo = dut = StreamFIFO(AsyncFIFO(width=8, depth=4, r_domain="sync", w_domain="sync"))
        m.submodules.fifo = fifo = StreamFIFO(SyncFIFO(width=8, depth=8))
        timeoutCounter = Signal.like(self.timeout)
        items_in_fifo = Signal.like(fifo.level)
        ready_2_fifo = Signal()
        valid_outside = Signal()
        m.d.comb += [
            fifo.input.payload.eq(self.input.payload),
            fifo.input.valid.eq(self.input.valid),
            self.input.ready(fifo.input.ready),

            self.output.payload.eq(fifo.output.payload),
            self.output.valid.eq(valid_outside),
            fifo.output.ready.eq(ready_2_fifo),
                                 
            items_in_fifo.eq(fifo.level),
        ]
        m.d.sync += [
            ready_2_fifo.eq(Mux((items_in_fifo <= 2) & (timeoutCounter > 0), 0, self.output.ready)),
            valid_outside.eq(Mux((items_in_fifo <= 2) & (timeoutCounter > 0), 0, fifo.output.valid)),
            timeoutCounter.eq(Mux((items_in_fifo > 0) & (items_in_fifo <= 2), Mux(timeoutCounter, timeoutCounter - 1, self.timeout), self.timeout)),
        ]
        return m

def test_fifo():
    m = Module()
    #m.submodules.fifo = dut = StreamFIFO(AsyncFIFO(width=8, depth=4, r_domain="sync", w_domain="sync"))
    m.submodules.fifo = dut = StreamFIFO(SyncFIFO(width=8, depth=8))
    items_in_fifo = Signal.like(dut.fifo.level)
    ready = Signal()
    valid_outside = Signal()
    timeout = 10 # clocks
    timeoutCounter = Signal(16, reset=timeout)
    ready_2_fifo = Signal()
    m.submodules.input = input = StreamTap() 
    m.submodules.output = output = StreamTap()
    m.d.comb += [
        input.stream.tap(dut.input, tap_ready=True),
        output.stream.tap(dut.output, tap_ready=True),
        items_in_fifo.eq(dut.fifo.level),
        #ready_2_fifo.eq(Mux((items_in_fifo <= 2) & timeoutCounter, 0, ready)),
        dut.output.ready.eq(ready_2_fifo),
    ]
    m.d.sync += [
        ready_2_fifo.eq(Mux((items_in_fifo <= 2) & (timeoutCounter > 0), 0, ready)),
        valid_outside.eq(Mux((items_in_fifo <= 2) & (timeoutCounter > 0), 0, output.valid)),
        timeoutCounter.eq(Mux((items_in_fifo > 0) & (items_in_fifo <= 2), Mux(timeoutCounter, timeoutCounter - 1, timeout), timeout)),
    ]

    async def send(ctx, stream, data):
        for i in data:
            ctx.set(stream.valid, 1)
            ctx.set(stream.payload, i)
            await ctx.tick().until(stream.ready)
        ctx.set(dut.input.valid, 0)

    async def receive(ctx, stream, count):
        +ctx.set(stream.ready, 1)
        payload, = await ctx.tick().sample(stream.payload).until(stream.valid)
        ctx.set(stream.ready, 0)
        return payload

    async def wait(ctx, clk_count):
        for i in range(clk_count):
            await ctx.tick()

    async def testbench(ctx):
        print(dir(ctx))
        ctx.set(dut.input.payload, 0)
        ctx.set(dut.input.first, 0)
        ctx.set(dut.input.last, 0)
        ctx.set(dut.input.valid, 0)
        ctx.set(ready, 1)
        await wait(ctx, 10)
        await send(ctx, dut.input, range (10))
        await wait(ctx, 20)
        await send(ctx, dut.input, [0xa])
    
    sim = Simulator(m)
    sim.add_clock(1/60e6)
    sim.add_testbench(testbench)
    with sim.write_vcd(vcd_file="test.vcd"):
        sim.run_until(10e-6)

if __name__ == '__main__':
    test_fifo()