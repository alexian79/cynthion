import serial
import threading
from time import sleep

serial_port = serial.Serial()

def read():
    while True:
        data = serial_port.read(7)
        if len(data) > 0:
            print ('Got:', data)


def main():
    serial_port.baudrate = 12_000_000
    serial_port.port = 'COM4'
    serial_port.timeout = 0
    if serial_port.isOpen(): serial_port.close()
    serial_port.open()
    t1 = threading.Thread(target=read, args=())
    t1.start()
    while True:
        serial_port.write(bytes([0,0xff,0xaa,0xff,0,1,0]))
        sleep(0.5)
        print("sent")
        
    serial_port.close()

if __name__ == '__main__':
    main()