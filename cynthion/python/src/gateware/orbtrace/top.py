from amaranth.back import verilog

from amaranth import *
from luna.gateware.stream import StreamInterface
from .cmsis_dap import CMSIS_DAP
from .DebugInterface import DebugInterface as DBGIF

from luna.gateware.architecture.car      import LunaECP5DomainGenerator

from usb_protocol.emitters   import DeviceDescriptorCollection
from luna.usb2               import USBDevice, USBStreamOutEndpoint, USBStreamInEndpoint
from luna.gateware.usb.request.windows   import MicrosoftOS10DescriptorCollection, MicrosoftOS10RequestHandler
from usb_protocol.emitters.descriptors.standard import get_string_descriptor
from usb_protocol.types.descriptors.microsoft10 import RegistryTypes

import os

#this pid vid import is optional
#import cynthion
#USB_VENDOR_ID        = cynthion.shared.usb.bVendorId.cynthion
#USB_PRODUCT_ID       = cynthion.shared.usb.bProductId.cynthion

current_directory = os.path.dirname(os.path.abspath(__file__))


class Orbtrace(Elaboratable):
    def __init__(self, CLK_FREQ=100_000_000, DEFAULT_SWCLK=1_000_000, DEFAULT_RST_TIMEOUT_USEC=10_000, withJtag=False, streams2ports=False):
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

    def ports(self):
        ports = [
            self.swdclk,
            self.swdio_o,
            self.swdio_i,
            self.swdio_t,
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
        return m

class OrbtraceUsbDevice(Elaboratable):

    HID_ENDPOINT_NUMBER = 1
    BULK_ENDPOINT_NUMBER = 2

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

    def ports(self):
        return self._ports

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

            """with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber = 0
                i.bInterfaceClass    = 0x03
                i.bInterfaceSubclass = 0x00
                i.bInterfaceProtocol = 0x00

                i.iInterface = 'CMSIS-DAP v1'

                # This is the HID descriptor
                i.add_subordinate_descriptor(b"\x09\x21\x11\x01\x00\x01\x22\x21\x00")
                
                descriptors.add_descriptor(b"\x06\x00\xFF\x09\x01\xA1\x01\x15\x00\x26\xFF\x00\x75\x08\x95\x40\x09\x01\x81"
                                           b"\x02\x95\x40\x09\x01\x91\x02\x95\x01\x09\x01\xB1\x02\xC0", descriptor_type=0x22)


                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = self.HID_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 64
                    e.bmAttributes     = USBTransferType.INTERRUPT
                    e.bInterval        = 1

                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self.HID_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 64
                    e.bmAttributes     = USBTransferType.INTERRUPT
                    e.bInterval        = 1
            """
            with c.InterfaceDescriptor() as i:
                i.bInterfaceNumber   = 0
                i.bInterfaceClass    = 0xff
                i.bInterfaceSubclass = 0
                i.bInterfaceProtocol = 0

                i.iInterface = 'CMSIS-DAP v2'

                # CMSIS-DAPv2 endpoints need to be in a specific order...
                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = self.BULK_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512

                with i.EndpointDescriptor() as e:
                    e.bEndpointAddress = 0x80 | self.BULK_ENDPOINT_NUMBER
                    e.wMaxPacketSize   = 512


        return descriptors


    def elaborate(self, platform):
        m = Module()

        CLOCK_FREQUENCIES_MHZ = {
            "fast": 240,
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
        descriptors = self.create_descriptors()
        # Add Microsoft OS 1.0 descriptors for Windows compatibility.
        descriptors.add_descriptor(get_string_descriptor("MSFT100\xee"), index=0xee)
        
        msft_descriptors = MicrosoftOS10DescriptorCollection()
        
        with msft_descriptors.ExtendedCompatIDDescriptor() as c:
            with c.Function() as f:
                f.bFirstInterfaceNumber = 0
                f.compatibleID          = 'WINUSB'

        with msft_descriptors.ExtendedPropertiesDescriptor() as d:
            with d.Property() as p:
                p.dwPropertyDataType = RegistryTypes.REG_SZ
                p.PropertyName       = "DeviceInterfaceGUID"
                #p.PropertyData       = "{88bae032-5a81-49f0-bc3d-a4ff138216d6}"
                p.PropertyData       = "{CDB3B5AD-293B-4663-AA36-1AAE46463776}"

        # Add our standard control endpoint to the device.
        control_endpoint = usb.add_standard_control_endpoint(descriptors, avoid_blockram=True)

        # Add handler for Microsoft descriptors.
        msft_handler = MicrosoftOS10RequestHandler(msft_descriptors, request_code=0xee)
        control_endpoint.add_request_handler(msft_handler)


        # Endpoint handlers.
        """in_ep_v1 = USBStreamInEndpoint(
            endpoint_number = self.HID_ENDPOINT_NUMBER,
            max_packet_size = 64,
        )
        usb.add_endpoint(in_ep_v1)

        out_ep_v1 = USBStreamOutEndpoint(
            endpoint_number = self.HID_ENDPOINT_NUMBER,
            max_packet_size = 65, # Workaround for interrupt. TODO: Revert to 64 after this has been fixed in LUNA.
        )
        usb.add_endpoint(out_ep_v1)
        """
        in_ep_v2 = USBStreamInEndpoint(
            endpoint_number = self.BULK_ENDPOINT_NUMBER,
            max_packet_size = 512,
        )
        usb.add_endpoint(in_ep_v2)

        out_ep_v2 = USBStreamOutEndpoint(
            endpoint_number = self.BULK_ENDPOINT_NUMBER,
            max_packet_size = 512,
        )
        usb.add_endpoint(out_ep_v2)


        # Connect our endpoints together.
        stream_in = in_ep_v2.stream
        stream_out = out_ep_v2.stream

        m.submodules.orbtrace = orbtrace = Orbtrace(CLK_FREQ=60_000_000)
        self._ports += orbtrace.ports()

        m.d.comb += [

            usb.connect.eq(self.connect),
            stream_in.stream_eq(orbtrace.stream_in),
            orbtrace.stream_out.stream_eq(stream_out),
        ]    


        if platform:
            swd = platform.request("swd", 0)
            m.d.comb += [
                swd.swdclk.eq(orbtrace.swdclk),

                swd.swdio.o.eq(orbtrace.swdio_o),
                orbtrace.swdio_i.eq(swd.swdio.i),
                swd.swdio.oe.eq(~orbtrace.swdio_t),
                self.connect.eq(1),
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

        return m


if __name__ == "__main__":
    from luna   import top_level_cli
    top_level_cli(OrbtraceUsbDevice)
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