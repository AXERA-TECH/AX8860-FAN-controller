#!/usr/bin/env python3
import argparse
import fcntl
import ipaddress
import os
from pathlib import Path
import socket
import struct
import termios
import time


UART = "/dev/ttyS2"
SYNC = b"\xA5\x5A"
THERMAL_CLASS = Path("/sys/class/thermal")
NPU_TYPES = {f"thermal_npu{index}" for index in range(4)}


def find_sensors(thermal_class):
    sensors = {}
    for zone in thermal_class.glob("thermal_zone*"):
        name = (zone / "type").read_text().strip()
        if name in NPU_TYPES:
            if name in sensors:
                raise RuntimeError(f"Duplicate thermal zone: {name}")
            sensors[name] = zone / "temp"
    missing = NPU_TYPES - sensors.keys()
    if missing:
        raise RuntimeError(f"Missing NPU thermal zones: {', '.join(sorted(missing))}")
    return list(sensors.values())


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc << 1) ^ (0x07 if crc & 0x80 else 0)
            crc &= 0xFF
    return crc


def make_frame(temperature_mc):
    # Round millidegrees to centidegrees, with ties away from zero.
    centidegrees = (abs(temperature_mc) + 5) // 10
    if temperature_mc < 0:
        centidegrees = -centidegrees
    data = SYNC + struct.pack("<h", centidegrees) + get_local_ipv4_bytes()
    return data + bytes((crc8(data),))


def get_local_ipv4_bytes():
    # A connected UDP socket reports the local address selected by the routing
    # table without sending any traffic. Treat loopback and unspecified
    # addresses as unavailable so the peer receives all zeros.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            address = ipaddress.ip_address(probe.getsockname()[0])
        if (address.version == 4 and not address.is_loopback
                and not address.is_unspecified):
            return address.packed
    except (OSError, ValueError):
        pass
    return b"\x00\x00\x00\x00"


def configure_uart(fd):
    fcntl.ioctl(fd, termios.TIOCEXCL)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CLOCAL | termios.CREAD
    attrs[3] = 0
    attrs[4] = termios.B115200
    attrs[5] = termios.B115200
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    os.set_blocking(fd, True)


def send_frame(fd, frame):
    pending = memoryview(frame)
    while pending:
        written = os.write(fd, pending)
        if written == 0:
            raise OSError("UART write returned zero bytes")
        pending = pending[written:]
    termios.tcdrain(fd)


def notify_ready():
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        if address.startswith("@"):
            address = "\0" + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as notifier:
            notifier.sendto(b"READY=1", address)


def main(rate):
    interval = 1.0 / rate
    sensors = find_sensors(THERMAL_CLASS)
    fd = os.open(UART, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        configure_uart(fd)
        deadline = time.monotonic()
        first_frame = True
        while True:
            time.sleep(max(0.0, deadline - time.monotonic()))
            temperature_mc = max(int(sensor.read_text()) for sensor in sensors)
            frame = make_frame(temperature_mc)
            send_frame(fd, frame)
            if first_frame:
                print(f"{UART} 115200 8N1, {rate} frames/s; first frame {frame.hex(' ').upper()}",
                      flush=True)
                notify_ready()
                first_frame = False
            deadline += interval
            now = time.monotonic()
            if deadline <= now:
                deadline = now + interval
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Publish the maximum of four NPU temperatures and the local IPv4 address")
    parser.add_argument("--rate", type=int, default=10, metavar="FPS",
                        help="integer frame rate from 1 to 100 (default: 10)")
    args = parser.parse_args()
    if not 1 <= args.rate <= 100:
        parser.error("--rate must be between 1 and 100 frames/s")
    main(args.rate)
