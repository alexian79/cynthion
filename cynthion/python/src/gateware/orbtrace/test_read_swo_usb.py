import usb.backend.libusb1


SERIAL = 0
VENDOR_ID = 0x16d0
PRODUCT_ID = 0xf3b
INTERFACE = 0
IN_EP = (1|0x80)
OUT_EP = 1
SWO_IN_EP = (2|0x80)

INTERFACE = 3
SWO_IN_EP = (5|0x80)


"""
def write_to_usb(dev, msg_str):

    print(">>>",end="")
    for p in msg_str:
        print(f' 0x{p:02x}', end="")

    try:
        num_bytes_written = dev.write(OUT_EP, msg_str)

    except usb.core.USBError as e:
        print (e.args)

    print(f" [{num_bytes_written}]")
    return num_bytes_written
"""
def read_from_usb(dev, ep, rxlen, timeout):
    try:
	# try to read a maximum of 2^16-1 bytes from 0x81 (IN endpoint)
        data = dev.read(ep, rxlen, timeout)
    except usb.core.USBError as e:
        print ("Error reading response: {}".format(e.args))
        return b""
        #exit(-1)

    if len(data) == 0:
        print ("Zero length response")
        #exit(-1)

    return data


if __name__ == "__main__":
    device = usb.core.find(idVendor=VENDOR_ID, idProduct=PRODUCT_ID)
    u = usb.util.claim_interface(device, INTERFACE)

    if device is None:
        raise ValueError('Device not found. Please ensure it is connected')
        sys.exit(1)

    print("Interface claimed")
    
    #write_to_usb(device,bytes(inseq))
    with open('r:/swo_stream.bin', 'wb') as of:
        while True:
            r = read_from_usb(device, SWO_IN_EP, 1024, 1000)
            if r:
                #print(r)
                of.write(r)
            else:
                of.flush()
                
