from amaranth.back import verilog

from amaranth import *
from luna.gateware.stream import StreamInterface
from .cmsis_dap import CMSIS_DAP
from .DebugInterface import DebugInterface as DBGIF

from luna.gateware.architecture.car      import LunaECP5DomainGenerator

from usb_protocol.emitters   import DeviceDescriptorCollection
from luna.usb2               import USBDevice, USBStreamOutEndpoint, USBStreamInEndpoint
from luna.gateware.usb.request.windows   import MicrosoftOS10DescriptorCollection, MicrosoftOS10RequestHandler
from luna.gateware.usb.devices.acm import ACMRequestHandlers
from usb_protocol.emitters.descriptors.standard import get_string_descriptor
from usb_protocol.types.descriptors.microsoft10 import RegistryTypes
from luna.gateware.usb.usb2.request                    import USBRequestHandler, StallOnlyRequestHandler
from usb_protocol.types                import USBRequestType
from usb_protocol.types.descriptor     import DescriptorNumber
from usb_protocol.types.descriptor     import DescriptorField, DescriptorFormat
#from usb_protocol.emitters.descriptors.uac2 import InterfaceAssociationDescriptorEmitter

from luna_soc.gateware.vendor.amaranth_stdio.serial    import AsyncSerial
from usb_protocol.emitters.descriptors import cdc, ComplexDescriptorEmitter, emitter_for_format

from luna.gateware.usb.devices.ila import USBIntegratedLogicAnalyzer
from luna.gateware.usb.devices.ila import USBIntegratedLogicAnalyzerFrontend

from .swo import *
from amaranth.lib.io import DDRBuffer, SingleEndedPort
from amaranth.hdl import IOPort
from ..analyzer.fifo import StreamFIFO
from amaranth.lib.fifo import AsyncFIFO, AsyncFIFOBuffered

import os

#this pid vid import is optional
#import cynthion
#USB_VENDOR_ID        = cynthion.shared.usb.bVendorId.cynthion
#USB_PRODUCT_ID       = cynthion.shared.usb.bProductId.cynthion

current_directory = os.path.dirname(os.path.abspath(__file__))


from usb_protocol.emitters.descriptors.standard import StandardDescriptorNumbers
import construct

from .serialLastFifo import SerialLastFIFO

InterfaceAssociationDescriptor = DescriptorFormat(
    "bLength"             / construct.Const(8, construct.Int8ul),
    "bDescriptorType"     / DescriptorNumber(StandardDescriptorNumbers.INTERFACE_ASSOCIATION),
    "bFirstInterface"     / DescriptorField(description="Interface number of the first interface that is associated with this function.", default=0),
    "bInterfaceCount"     / DescriptorField(description="Number of contiguous interfaces that are associated with this function"),
    "bFunctionClass"      / DescriptorField(description="Function class code"),
    "bFunctionSubclass"   / DescriptorField(description="Function subclass code"),
    "bFunctionProtocol"   / DescriptorField(description="Function protocol code"),
    "iFunction"           / DescriptorField(description="Index of a string descriptor that describes this interface", default=0),
)


InterfaceAssociationDescriptorEmitter          = emitter_for_format(InterfaceAssociationDescriptor)

class SWO_Pipeline(Elaboratable):
    def __init__(self):
        self.input_from_ddr = Signal(2)
        self.source = StreamInterface()

    def elaborate(self, platform):
        m = Module()

        m.submodules.plc = plc = PulseLengthCapture(16)
        m.submodules.md = md = ManchesterDecoder(16)
        m.submodules.b2b = b2b = BitsToBytes()
        m.d.comb += plc.input_signal.eq(self.input_from_ddr)
        m.d.comb += md.sink.stream_eq(plc.source)
        m.d.comb += b2b.sink.stream_eq(md.source)
        m.d.comb += self.source.stream_eq(b2b.source)
                
        return m

class Orbtrace(Elaboratable):
    def __init__(self, CLK_FREQ=100_000_000, DEFAULT_SWCLK=1_000_000, DEFAULT_RST_TIMEOUT_USEC=10_000, withJtag=False, streams2ports=False,
                 withSwo=False):
        self.swdclk = Signal()
        self.swdio_o = Signal()
        self.swdio_i = Signal()
        self.swdio_t = Signal()
        self.stream_in = StreamInterface()
        self.stream_out = StreamInterface()
        self.CLK_FREQ=CLK_FREQ
        self.DEFAULT_SWCLK=DEFAULT_SWCLK
        self.DEFAULT_RST_TIMEOUT_USEC=DEFAULT_RST_TIMEOUT_USEC
        self.streams2ports = streams2ports
        if streams2ports:
            self.stream_out_valid = Signal()
            self.stream_out_ready = Signal()
            self.stream_out_payload = Signal(8)
            self.stream_out_first = Signal(1)
            self.stream_out_last = Signal(1)
            self.stream_in_valid = Signal(1)
            self.stream_in_ready = Signal(1)
            self.stream_in_payload = Signal(8)
            self.stream_in_first = Signal(1)
            self.stream_in_last = Signal(1)
        self.withJtag = withJtag
        if withJtag:
            self.tdo_swo = Signal()
            self.tdi = Signal()
        self.withSwo = withSwo
        if withSwo:
            self.stream_swo = StreamInterface()
        
        self.nreset_sense = Signal()
        self.reseten = Signal()

    def ports(self):
        ports = [
            self.swdclk,
            self.swdio_o,
            self.swdio_i,
            self.swdio_t,
            self.nreset_sense,
            self.reseten,
        ]
        
        if self.streams2ports:
            ports += [
                self.stream_out_valid,
                self.stream_out_ready,
                self.stream_out_payload,
                self.stream_out_first,
                self.stream_out_last,
                self.stream_in_valid,
                self.stream_in_ready,
                self.stream_in_payload,
                self.stream_in_first,
                self.stream_in_last,
            ]
        
        if self.withJtag:
            ports += [
                self.tdo_swo,
                self.tdi,
            ]
        
        return ports
            
    def elaborate(self, platform):
        m = Module()

        isV2 = Signal()

        m.submodules.dbgif = dbgif = DBGIF(
            CLK_FREQ=self.CLK_FREQ,
            DEFAULT_SWCLK=self.DEFAULT_SWCLK,
            DEFAULT_RST_TIMEOUT_USEC=self.DEFAULT_RST_TIMEOUT_USEC
            )
        
        m.submodules.cmsis_dap = cmsis_dap = CMSIS_DAP(
            streamIn=self.stream_in, 
            streamOut=self.stream_out,
            dbgif=dbgif,
            v2Indication=isV2
        )

        m.d.comb += [
            dbgif.swdi.eq(self.swdio_i),
            self.swdio_t.eq(~dbgif.swwr),
            self.swdio_o.eq(dbgif.tms_swdo),
            self.swdclk.eq(dbgif.tck_swclk),
            dbgif.clk.eq(ClockSignal("sync")),
            dbgif.rst.eq(ResetSignal("sync")),
            self.reseten.eq(dbgif.tgt_reset_pin),
            dbgif.tgt_reset_state.eq(self.nreset_sense),
            isV2.eq(1),
        ]
        
        if self.streams2ports:
            m.d.comb += [
                self.stream_in_valid.eq(self.stream_in.valid),
                self.stream_in_payload.eq(self.stream_in.payload),
                self.stream_in_first.eq(self.stream_in.first),
                self.stream_in_last.eq(self.stream_in.last),
                self.stream_in.ready.eq(self.stream_in_ready),
                self.stream_out.valid.eq(self.stream_out_valid),
                self.stream_out.payload.eq(self.stream_out_payload),
                self.stream_out.first.eq(self.stream_out_first),
                self.stream_out.last.eq(self.stream_out_last),
                self.stream_out_ready.eq(self.stream_out.ready),
            ]
        
        if self.withJtag:
            m.d.comb += [
                self.tdi.eq(dbgif.tdi),
                self.tdo_swo.eq(dbgif.tdo_swo),
            ]

        if self.withSwo:
            m.submodules.swo = ddrin = DDRBuffer('i', platform.request("swo", dir="-"), i_domain="fast")
            m.submodules.swo_pipeline = swo_pipeline = DomainRenamer({"sync": "fast"})(SWO_Pipeline())
            m.submodules.clk_conv = clk_conv = StreamFIFO(
                    AsyncFIFOBuffered(width=8, depth=8192, r_domain="sync", w_domain="fast")
                )
            m.submodules.swo_last_fifo = swo_last_fifo = SerialLastFIFO()
            clock_frequency = self.CLK_FREQ
            timeout_s = 0.5
            timeout_in_clk = int(timeout_s/(1/clock_frequency))

            m.d.comb += swo_pipeline.input_from_ddr.eq(ddrin.i)
            m.d.comb += clk_conv.input.stream_eq(swo_pipeline.source)
            m.d.comb += [
                swo_last_fifo.timeout.eq(timeout_in_clk),
                swo_last_fifo.input.stream_eq(clk_conv.output),
            ]
            m.d.comb += self.stream_swo.stream_eq(swo_last_fifo.output)
        return m
    
class StreamSerial(Elaboratable):
    def __init__(self, uart_pins,
                uart_baud_rate=12_000_000,
                uart_clock_domain_name="fast",
                uart_clock_domain_frequency=120_000_000,
                stream_clock_domain_name="usb",
                timeout_in_uart_symbols=3,
            ):
        self.uart_pins = uart_pins
        self.uart_clock_domain_name = uart_clock_domain_name
        self.uart_clock_domain_frequency = uart_clock_domain_frequency
        self.uart_baud_rate = uart_baud_rate
        self.timeout_in_uart_symbols = timeout_in_uart_symbols
        self.stream_clock_domain_name = stream_clock_domain_name
        self.data_bits = 8
        self.input  = StreamInterface(payload_width=8)
        self.output = StreamInterface(payload_width=8)

    def elaborate(self, platform):
        m = Module()
        clock_frequency = self.uart_clock_domain_frequency
        divisor = int(clock_frequency // self.uart_baud_rate)
        
        m.submodules.uart = uart = DomainRenamer({"sync": self.uart_clock_domain_name})(
            AsyncSerial(
                data_bits = self.data_bits,
                divisor   = divisor,
                pins      = self.uart_pins,
            )
        )
        
        timeout = int(self.timeout_in_uart_symbols*((1+self.data_bits+1)/self.uart_baud_rate)/(1/clock_frequency))

        m.submodules.serialLastFifo = serialLastFifo = DomainRenamer({"sync": self.stream_clock_domain_name})(SerialLastFIFO())
        m.submodules.clk_conv_rx = clk_conv_rx = StreamFIFO(
                AsyncFIFOBuffered(width=self.data_bits, depth=8192, r_domain=self.stream_clock_domain_name, w_domain=self.uart_clock_domain_name)
            )
        m.submodules.clk_conv_tx = clk_conv_tx = StreamFIFO(
                AsyncFIFO(width=self.data_bits, depth=8, r_domain=self.uart_clock_domain_name, w_domain=self.stream_clock_domain_name)
            )
        # wire rx
        m.d.comb += [
            serialLastFifo.timeout.eq(timeout),
            
            clk_conv_rx.input.payload.eq(uart.rx.data),
            clk_conv_rx.input.valid.eq(uart.rx.rdy),
            uart.rx.ack.eq(clk_conv_rx.input.ready),
            
            self.output.stream_eq(serialLastFifo.output),
            serialLastFifo.input.stream_eq(clk_conv_rx.output),
        ]
        # wire tx
        m.d.comb += [
            clk_conv_tx.input.stream_eq(self.input),
            uart.tx.data.eq(clk_conv_tx.output.payload),
            uart.tx.ack.eq(clk_conv_tx.output.valid),
            clk_conv_tx.output.ready.eq(uart.tx.rdy),
        ]
        return m

class OrbtraceUsbDevice(Elaboratable):

    _ORBTRACE_ENDPOINT_NUMBER = 1
    _SWO_ENDPOINT_NUMBER = 2
    _STATUS_ENDPOINT_NUMBER = 3
    _DATA_ENDPOINT_NUMBER   = 4
    _SWO_ENDPOINT_DEBUG = 5

    def __init__(self):
        self.ulpi = Record([
            ("dir", [
                ("i", 1),
            ]),
            ("nxt", [
                ("i", 1),
            ]),
            ("stp", [
                ("o", 1),
            ]),
            ("rst", [
                ("o", 1),
            ]),
            ("data", [
                ("o", 8),
                ("i", 8),
                ("oe", 1),
            ]),
            ("clk", [
                ("o", 1),
            ]),
        ])

        self.DIR = Signal(1)
        self.STOP = Signal(1)
        self.NXT = Signal(1)
        self.DATA_O = Signal(8)    
        self.DATA_I = Signal(8)
        self.DATA_T = Signal(8)
        self.nRST = Signal(1)
        self.connect = Signal(1) # my understanding is allow to connect on next bus connect

        self._ports = [
            #self.ulpi.dir.i,
            self.DIR,
            #self.ulpi.stp.o,
            self.STOP,
            #self.ulpi.nxt.i,
            self.NXT,
            #self.ulpi.data.o,
            self.DATA_O,
            #self.ulpi.data.i,
            self.DATA_I,
            #self.ulpi.data.oe,
            self.DATA_T,
            #self.ulpi.rst.o,
            self.nRST,
            #self.in_rst,
            #self.CLK,
            self.connect,
        ]

        """
        self.valid = Signal(1)
        self.payload = Signal(8)
        self.ready = Signal(1)
        self.last = Signal(1)
        self.first = Signal(1)
        self.rx_i = Signal(1)
        self.tx_o = Signal(1)
        
        ila = USBIntegratedLogicAnalyzer(
            signals=[
                self.valid,
                self.payload,
                self.ready,
                self.last,
                self.first,
                self.rx_i,
                self.tx_o,
            ],
            sample_depth=1024,  # Adjust the depth as needed
            domain="usb",      # Ensure it matches the clock domain
            bus="target_phy",
            )
        self.ila = ila
        """

    def ports(self):
        return self._ports
    
    def interactive_display(self):
        frontend = USBIntegratedLogicAnalyzerFrontend(ila=self.ila)
        frontend.interactive_display()

    def create_descriptors(self):
        """ Create the descriptors we want to use for our device. """

        descriptors = DeviceDescriptorCollection()

        #
        # We'll add the major components of the descriptors we we want.
        # The collection we build here will be necessary to create a standard endpoint.
        #

        # We'll need a device descriptor...
        with descriptors.DeviceDescriptor() as d:
            d.idVendor           = 0x16d0
            d.idProduct          = 0xf3b
            d.bcdUSB             = 2.0

            d.iManufacturer      = "LUNA"
            d.iProduct           = "Orbtrace"
            d.iSerialNumber      = "0"

            d.bNumConfigurations = 1


        # ... and a description of the USB configuration we'll provide.
        with descriptors.ConfigurationDescriptor() as c:
            with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber   = 0
                i.bInterfaceClass    = 0xff
                i.bInterfaceSubclass = 0
                i.bInterfaceProtocol = 0

                i.iInterface = 'CMSIS-DAP v2'

                # CMSIS-DAPv2 endpoints need to be in a specific order...
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = self._ORBTRACE_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self._ORBTRACE_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self._SWO_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

            with c.InterfaceAssociationDescriptor() as i:
                i.bFirstInterface = 1
                i.bInterfaceCount = 2
                i.bFunctionClass = 2 # CDC
                i.bFunctionSubClass = 2
                i.bFunctionProtocol = 0
            
            with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber   = 1

                i.bInterfaceClass    = 0x02 # CDC
                i.bInterfaceSubclass = 0x02 # ACM
                i.bInterfaceProtocol = 0x01 # AT commands / UART

                # Provide the default CDC version.
                i.add_subordinate_descriptor(cdc.HeaderDescriptorEmitter())

                # ... specify our interface associations ...
                union = cdc.UnionFunctionalDescriptorEmitter()
                union.bControlInterface      = 1
                union.bSubordinateInterface0 = 2
                i.add_subordinate_descriptor(union)

                # ... and specify the interface that'll carry our data...
                call_management = cdc.CallManagementFunctionalDescriptorEmitter()
                call_management.bDataInterface = 2
                i.add_subordinate_descriptor(call_management)

                # CDC communications endpoint
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self._STATUS_ENDPOINT_NUMBER
                    e.bmAttributes     = 0x03
                    e.wMaxPacketSize   = 512
                    e.bInterval        = 11

            # Finally, we'll describe the communications interface, which just has the
            # endpoints for our data in and out.
            with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber   = 2
                i.bInterfaceClass    = 0x0a # CDC data
                i.bInterfaceSubclass = 0x00
                i.bInterfaceProtocol = 0x00

                # Data IN to host (rx, from our side)
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self._DATA_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

                # Data OUT from host (tx, from our side)
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = self._DATA_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

            with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber   = 3
                i.bInterfaceClass    = 0xff
                i.bInterfaceSubclass = 0
                i.bInterfaceProtocol = 0

                i.iInterface = 'SWO'

                # Data IN to host
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self._SWO_ENDPOINT_DEBUG
                    e.wMaxPacketSize   = 512

        # Add Microsoft OS 1.0 descriptors for Windows compatibility.
        descriptors.add_descriptor(get_string_descriptor("MSFT100\xee"), index=0xee)
        
        msft_descriptors = MicrosoftOS10DescriptorCollection()
        
        with msft_descriptors.ExtendedCompatIDDescriptor() as c:
            with c.Function() as f:
                f.bFirstInterfaceNumber = 0
                f.compatibleID          = 'WINUSB'
            with c.Function() as f:
                f.bFirstInterfaceNumber = 3
                f.compatibleID          = 'WINUSB'

        with msft_descriptors.ExtendedPropertiesDescriptor() as d:
            with d.Property() as p:
                p.dwPropertyDataType = RegistryTypes.REG_SZ
                p.PropertyName       = "DeviceInterfaceGUID"
                p.PropertyData       = "{CDB3B5AD-293B-4663-AA36-1AAE46463776}"
        
        return descriptors, msft_descriptors
    
    def usb_add_ACM_endpoints(self, usb, control_endpoint):
        # Attach our class request handlers.
        control_endpoint.add_request_handler(ACMRequestHandlers())

        # Attach class-request handlers that stall any vendor or reserved requests,
        # as we don't have or need any.
        stall_condition = lambda setup : \
            (setup.type == USBRequestType.VENDOR) | \
            (setup.type == USBRequestType.RESERVED)
        control_endpoint.add_request_handler(StallOnlyRequestHandler(stall_condition))

        # Create our status/communications endpoint; but don't ever drive its stream.
        # This should be optimized down to an endpoint that always NAKs.
        serial_status_ep = USBStreamInEndpoint(
            endpoint_number=self._STATUS_ENDPOINT_NUMBER,
            max_packet_size=512,
        )
        usb.add_endpoint(serial_status_ep)

        # ... and one for serial rx.
        serial_rx_endpoint = USBStreamInEndpoint(
            endpoint_number=self._DATA_ENDPOINT_NUMBER,
            max_packet_size=512,
        )
        usb.add_endpoint(serial_rx_endpoint)

        # Create an endpoint for serial tx...
        serial_tx_endpoint = USBStreamOutEndpoint(
            endpoint_number=self._DATA_ENDPOINT_NUMBER,
            max_packet_size=512,
        )
        usb.add_endpoint(serial_tx_endpoint)

        return serial_status_ep, serial_rx_endpoint, serial_tx_endpoint
    
    def usb_add_cmsis2_endpoints(self, usb):
        in_ep_v2 = USBStreamInEndpoint(
            endpoint_number = self._ORBTRACE_ENDPOINT_NUMBER,
            max_packet_size = 512,
        )
        usb.add_endpoint(in_ep_v2)

        out_ep_v2 = USBStreamOutEndpoint(
            endpoint_number = self._ORBTRACE_ENDPOINT_NUMBER,
            max_packet_size = 512,
        )
        usb.add_endpoint(out_ep_v2)

        in_swo_ep = USBStreamInEndpoint(
            #endpoint_number = self._SWO_ENDPOINT_NUMBER,
            endpoint_number = self._SWO_ENDPOINT_DEBUG,
            max_packet_size = 512,
        )
        usb.add_endpoint(in_swo_ep)

        return in_ep_v2, out_ep_v2, in_swo_ep

    def elaborate(self, platform):
        m = Module()

        CLOCK_FREQUENCIES_MHZ = {
            "fast": 120,
            "sync": 60,
            "usb":  60
        }

        clocking = LunaECP5DomainGenerator(clock_frequencies=CLOCK_FREQUENCIES_MHZ)
        m.submodules.clocking = clocking

        # Create our USB device interface...
        if platform:
            platform.add_file('dbgIF.v', open(os.path.join(current_directory, "dbgIF.v"), "r").read())
            platform.add_file('swdIF.v', open(os.path.join(current_directory, "swdIF.v"), "r").read())
            platform.add_file('jtagIF.v', open(os.path.join(current_directory, "jtagIF.v"), "r").read())
            ulpi = platform.request(platform.default_usb_connection)
        else:
            ulpi = self.ulpi
        m.submodules.usb = usb = USBDevice(bus=ulpi)

        # Add our standard control endpoint to the device.
        descriptors, msft_descriptors = self.create_descriptors()
        
        # Add our standard control endpoint to the device.
        control_endpoint = usb.add_standard_control_endpoint(descriptors, avoid_blockram=True)

        # Add handler for Microsoft descriptors.
        msft_handler = MicrosoftOS10RequestHandler(msft_descriptors, request_code=0xee)
        control_endpoint.add_request_handler(msft_handler)

        in_ep_v2, out_ep_v2, in_swo_ep = self.usb_add_cmsis2_endpoints(usb)

        # Connect our endpoints together.
        stream_in = in_ep_v2.stream
        stream_out = out_ep_v2.stream

        m.submodules.orbtrace = orbtrace = Orbtrace(CLK_FREQ=60_000_000, withSwo=True)
        self._ports += orbtrace.ports()

        m.d.comb += [
            usb.connect.eq(self.connect),
            stream_in.stream_eq(orbtrace.stream_in),
            orbtrace.stream_out.stream_eq(stream_out),
            in_swo_ep.stream.stream_eq(orbtrace.stream_swo),
        ]    

        if platform:
            swd_pads = platform.request("swd", 0)
            m.d.comb += [
                swd_pads.swdclk.o.eq(orbtrace.swdclk),

                swd_pads.swdio.o.eq(orbtrace.swdio_o),
                orbtrace.swdio_i.eq(swd_pads.swdio.i),
                swd_pads.swdio.oe.eq(~orbtrace.swdio_t),
                self.connect.eq(1),
            ]
            if hasattr(swd_pads, 'nrst'):
                m.d.comb += [
                    swd_pads.nrst.o.eq(0),
                    swd_pads.nrst.oe.eq(orbtrace.reseten),
                    orbtrace.nreset_sense.eq(swd_pads.nrst.i)
                ]
        else:
            m.d.comb += [
                self.DATA_T.eq(Cat(*[~ulpi.data.oe for i in range(8)])),
                self.ulpi.dir.i.eq(self.DIR),
                self.STOP.eq(self.ulpi.stp.o),
                self.ulpi.nxt.i.eq(self.NXT),
                self.DATA_O.eq(self.ulpi.data.o),
                self.ulpi.data.i.eq(self.DATA_I),
                self.nRST.eq(~self.ulpi.rst.o),
            ]

        serial_status_ep, serial_rx_endpoint, serial_tx_endpoint = self.usb_add_ACM_endpoints(usb, control_endpoint)

        if platform:
            uart_pmoda_pins = platform.request("uart_pmoda", 0)
            uart_clock_domain_name = "fast"
            clock_frequency = CLOCK_FREQUENCIES_MHZ[uart_clock_domain_name] * 1_000_000 # to HZ
            uart_baud_rate = 12_000_000
            timeout_in_uart_symbols = 3
            m.submodules.uart_pmoda = uart_pmoda = StreamSerial(
                uart_pmoda_pins, uart_baud_rate, 
                uart_clock_domain_name, clock_frequency, "usb", timeout_in_uart_symbols
            )
           
            # wire rx
            m.d.comb += [
                serial_rx_endpoint.stream.stream_eq(uart_pmoda.output),
            ]
            # wire tx
            m.d.comb += [
                uart_pmoda.input.stream_eq(serial_tx_endpoint.stream),
            ]

            """
            ila = self.ila
            m.d.comb += [
                self.valid.eq(serial_tx_endpoint.stream.valid),
                self.first.eq(serial_tx_endpoint.stream.first),
                self.last.eq(serial_tx_endpoint.stream.last),
                self.payload.eq(serial_tx_endpoint.stream.payload),
                self.ready.eq(uart_pmoda.tx.rdy),
                self.tx_o.eq(uart_pmoda.tx.o),
                self.rx_i.eq(uart_pmoda.rx.i),
            ]
            m.d.comb += ila.trigger.eq(serial_tx_endpoint.stream.valid)

            m.submodules.ila = self.ila
            """
            
        return m


if __name__ == "__main__":
    from luna   import top_level_cli
    d = top_level_cli(OrbtraceUsbDevice)
    #d.interactive_display()
    """
    m = OrbtraceUsbDevice()
    name = "OrbtraceUsbDevice"
    verilog_code = verilog.convert(m, name=name, ports=m.ports())
    with open(name + ".v", "w") as f:
        f.write(verilog_code)

    m = Orbtrace(60000000, 1000000, 10, streams2ports=True, withJtag=True)
    name = "Orbtrace"
    verilog_code = verilog.convert(m, name=name, ports=m.ports())
    with open(name + ".v", "w") as f:
        f.write(verilog_code)
        """